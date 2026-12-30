"""On-demand UxPlay process and loopback-only MJPEG relay."""
import asyncio
import json
from array import array
import os
import secrets
import time
import pwd
import re
import shutil
from pathlib import Path

IMAGE = "localhost/couch-air:1"
HOST = "127.0.0.1"


def sink(port):
    # UxPlay inserts name= after the first element and sync= after the last.
    return ("queue leaky=downstream max-size-buffers=2 ! videoconvert ! "
            "video/x-raw,format=I420 ! jpegenc quality=80 ! "
            f"tcpclientsink host={HOST} port={port}")


def launch_env():
    # Decky runs as a service and may inherit a different home and library path.
    user = pwd.getpwuid(os.geteuid())
    runtime = f"/run/user/{user.pw_uid}"
    env = dict(os.environ, HOME=user.pw_dir, USER=user.pw_name,
               LOGNAME=user.pw_name, XDG_RUNTIME_DIR=runtime)
    for key in ("LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        if env.get(key, "").startswith("/root/"):
            env.pop(key)
    if Path(runtime + "/bus").is_socket():
        env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + runtime + "/bus"
    return env


def failure(output, rc, container, code):
    tool = "Podman / UxPlay" if container else "UxPlay"
    message = re.sub(r"\x1b\[[0-9;]*m", "", output.decode(errors="replace"))
    message = message.replace(code, "[hidden]") if code else message
    lines = [line.strip() for line in message.splitlines() if line.strip()]
    msg = message.lower()
    hint = ""
    if container and any(x in msg for x in ("image not known", "no such image", "image not found",
                                            "unable to find image", "not known locally")):
        hint = "Receiver image missing. Run setup-receiver.sh as your Steam user."
    elif "dnssd_register" in msg or "mdnsresponder" in msg:
        hint = "AirPlay discovery failed. Check your LAN and multicast UDP 5353."
    elif "address already in use" in msg:
        hint = "Port in use. Stop any other AirPlay receiver."
    elif "pulse" in msg or "/run/audio" in msg:
        hint = "Turn off Play iPhone audio and retry."
    elif "gstreamer" in msg:
        hint = "GStreamer failed. Try without audio and check receiver setup."
    elif "subuid" in msg or "subgid" in msg or "newuidmap" in msg:
        hint = "Rootless Podman user mapping failed."
    elif "permission denied" in msg:
        hint = "Check that setup ran as your Steam user without sudo."
    errors = [x for x in lines if any(w in x.lower() for w in ("error", "failed", "fatal", "denied"))]
    detail = " ".join((errors or lines)[-2:]) or "No output from receiver."
    return f"{tool} exited ({rc}). {hint} {detail[-360:]}".strip()


def audio_sink(port):
    return ("audioconvert ! audioresample ! "
            "audio/x-raw,format=S16LE,rate=48000,channels=2,layout=interleaved ! "
            f"tcpclientsink host={HOST} port={port}")


def player_command():
    if shutil.which("pacat"):
        return ["pacat", "--playback", "--raw", "--format=s16le", "--rate=48000",
                "--channels=2", "--latency-msec=65", "--client-name=Couch Air",
                "--stream-name=iPhone"]
    if shutil.which("pw-cat"):
        return ["pw-cat", "--playback", "--raw", "--format=s16", "--rate=48000",
                "--channels=2", "-"]
    return None


def command(port, code, audio, ident):
    if os.geteuid() == 0:
        raise RuntimeError("Receiver requires Decky's unprivileged user mode.")
    runtime = f"/run/user/{os.getuid()}"
    pulse = runtime + "/pulse/native"
    args = ["-n", "Couch Air", "-nh", "-pw", code, "-s", "1280x720",
            "-fps", "30", "-avdec", "-vs", sink(port),
            "-as", audio_sink(audio) if type(audio) is int else (f"pulsesink client-name={ident}" if audio else "0")]
    native = shutil.which("uxplay")
    if native:
        return [native, *args]
    if not shutil.which("podman"):
        raise RuntimeError("No Podman or native UxPlay found. See README.md.")
    cmd = ["podman", "run", "--rm", "--pull=never", "--name", ident,
           "--network=host", "--cap-drop=all", "--security-opt=no-new-privileges",
           "--read-only", "--tmpfs=/tmp:rw,size=96m", "-e", "HOME=/tmp"]
    if audio is True:
        if not Path(pulse).is_socket():
            raise RuntimeError("Game audio socket unavailable. Turn off iPhone audio and retry.")
        cmd += ["-v", pulse + ":/run/audio", "-e", "PULSE_SERVER=unix:/run/audio"]
    return [*cmd, IMAGE, *args]


class Receiver:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.players = set()
        self.volume = 100
        self.direct_task = None
        self.volume_changed = asyncio.Event()
        self.sound = "Audio off"
        self.audio_time = 0
        self.signal_time = 0
        self.proc = None
        self.servers = []
        self.clients = set()
        self.tasks = set()
        self.error = ""
        self.code = self.url = ""
        self.frame = None
        self.changed = asyncio.Event()
        self.sender = None
        self.container = None

    def set_volume(self, level):
        self.volume = max(0, min(100, int(level)))
        self.volume_changed.set()
        return self.volume

    def _scale_pcm(self, data):
        # Stereo signed 16-bit little-endian PCM on SteamOS x86-64.
        if self.volume == 100:
            return data
        if not self.volume:
            return bytes(len(data))
        gain = self.volume / 100
        return array("h", (round(x * gain) for x in memoryview(data).cast("h"))).tobytes()

    async def _pactl(self, *args):
        child = await asyncio.create_subprocess_exec(
            "pactl", *args, env=launch_env(), stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        try:
            out, _ = await asyncio.wait_for(child.communicate(), 2)
            if child.returncode:
                raise OSError("pactl failed")
            return out
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()

    async def _direct_volume(self, ident):
        # UxPlay can replace its output on reconnect. Only touch this session.
        applied = {}
        while True:
            self.volume_changed.clear()
            try:
                rows = json.loads(await self._pactl("-f", "json", "list", "sink-inputs"))
                ids = {str(row["index"]) for row in rows
                       if row.get("properties", {}).get("application.name") == ident}
                level = self.volume
                for index in ids:
                    if applied.get(index) != level:
                        await self._pactl("set-sink-input-volume", index, f"{level}%")
                applied = {idx: level for idx in ids}
                self.sound = "Direct receiver audio"
            except (OSError, ValueError, asyncio.TimeoutError):
                self.sound = "Direct volume unavailable • switch off Direct audio"
            try:
                await asyncio.wait_for(self.volume_changed.wait(), 1.5)
            except asyncio.TimeoutError:
                pass

    def status(self):
        running = self.proc is not None and self.proc.returncode is None
        sound = self.sound
        if sound == "SteamOS audio":
            now = time.monotonic()
            sound = ("Waiting for iPhone audio" if now-self.audio_time > 2 else
                     "SteamOS • audio signal" if now-self.signal_time < 2 else
                     "Silent stream • check iPhone volume")
        return dict(sound=sound, running=running, code=self.code if running else "",
                    url=self.url if running else "", live=bool(running and self.frame),
                    error=self.error)

    async def start(self, audio, direct=False):
        async with self.lock:
            if self.status()["running"]:
                return self.status()
            await self._close()
            self.error = ""
            self.code = str(100000 + secrets.randbelow(900000))
            self.path = "/" + secrets.token_hex(24)
            ident = "couch-air-" + secrets.token_hex(6)
            try:
                for handler in (self._feed, self._view):
                    self.servers.append(await asyncio.start_server(handler, HOST, 0, limit=4096))
                source, web = [s.sockets[0].getsockname()[1] for s in self.servers]
                self.url = f"http://{HOST}:{web}{self.path}"
                self.audio_time = self.signal_time = 0
                self.sound = "Audio off"
                route = bool(audio)
                if audio and not direct and player_command():
                    server = await asyncio.start_server(self._audio, HOST, 0, limit=16384)
                    self.servers.append(server)
                    route = server.sockets[0].getsockname()[1]
                    self.sound = "SteamOS audio"
                elif audio:
                    self.sound = "Direct receiver audio"
                cmd = command(source, self.code, route, ident)
                env = launch_env()
                self.proc = await asyncio.create_subprocess_exec(
                    *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                    env=env, stdin=asyncio.subprocess.DEVNULL)
                if route is True:
                    if shutil.which("pactl"):
                        self.direct_task = asyncio.create_task(self._direct_volume(ident))
                    else:
                        self.sound = "Direct volume unavailable • switch off Direct audio"
                self.container = ident if cmd[0] == "podman" else None
                # The output reader never needs the lifecycle lock. Collect fast
                # failures here before returning a result to the panel.
                proc = self.proc
                task = asyncio.create_task(self._collect(proc))
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)
                await asyncio.wait({task}, timeout=1.2)
                if task.done() or proc.returncode is not None:
                    self.error = await task
                    await self._close()
                else:
                    watcher = asyncio.create_task(self._monitor(proc, task))
                    self.tasks.add(watcher)
                    watcher.add_done_callback(self.tasks.discard)
            except (RuntimeError, OSError) as exc:
                self.error = str(exc)
                await self._close()
            return self.status()

    async def _collect(self, proc):
        container, code = self.container, self.code
        tail = b""
        while chunk := await proc.stdout.read(4096):
            tail = (tail + chunk)[-4096:]
        await proc.wait()
        return failure(tail, proc.returncode, container, code)

    async def _monitor(self, proc, task):
        result = await task
        async with self.lock:
            if self.proc is proc:
                self.error = result
                await self._close()

    async def stop(self):
        async with self.lock:
            await self._close()
            self.error = ""
            return self.status()

    async def _close(self):
        if self.direct_task:
            self.direct_task.cancel()
            await asyncio.gather(self.direct_task, return_exceptions=True)
            self.direct_task = None
        proc, self.proc = self.proc, None
        for server in self.servers:
            server.close()
        self.servers.clear()
        for client in list(self.clients):
            client.close()
        for player in list(self.players):
            if player.returncode is None:
                try:
                    player.terminate()
                except ProcessLookupError:
                    pass
        self.frame = None
        self.changed.set()
        self.changed = asyncio.Event()
        if proc and proc.returncode is None:
            if self.container:
                try:
                    cleanup = await asyncio.create_subprocess_exec(
                        "podman", "rm", "-f", "--ignore", self.container,
                        env=launch_env(),
                        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                    await asyncio.wait_for(cleanup.wait(), 5)
                except (OSError, asyncio.TimeoutError):
                    pass
            if proc.returncode is None:
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), 3)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
                except ProcessLookupError:
                    pass
        self.container = None

    async def _audio(self, reader, writer):
        # UxPlay can open multiple codec sockets. Start playback on first data.
        self.clients.add(writer)
        player = None
        carry = b""
        try:
            while data := await reader.read(8192):
                if writer.is_closing():
                    break
                if player is None:
                    player = await asyncio.create_subprocess_exec(
                        *player_command(), stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                        env=launch_env())
                    self.players.add(player)
                    if writer.is_closing():
                        break
                if player.returncode is not None:
                    raise BrokenPipeError()
                self.audio_time = time.monotonic()
                if data.count(0) != len(data):
                    self.signal_time = self.audio_time
                # TCP chunks may split a sample or a stereo pair.
                data = carry + data
                split = len(data) - len(data) % 4
                carry = data[split:]
                if not split:
                    continue
                player.stdin.write(self._scale_pcm(data[:split]))
                await asyncio.wait_for(player.stdin.drain(), 2)
        except (OSError, asyncio.TimeoutError):
            if not writer.is_closing():
                self.sound = "Playback failed • restart with Direct audio"
                # Keep draining so a failed audio player cannot block the picture.
                try:
                    while not writer.is_closing() and await reader.read(16384):
                        pass
                except ConnectionError:
                    pass
        finally:
            writer.close()
            self.clients.discard(writer)
            if player:
                self.players.discard(player)
                player.stdin.close()
                try:
                    await asyncio.wait_for(player.wait(), 1)
                except asyncio.TimeoutError:
                    if player.returncode is None:
                        player.kill()
                    await player.wait()

    async def _feed(self, reader, writer):
        self.clients.add(writer)
        data = bytearray()
        try:
            while chunk := await reader.read(65536):
                if writer.is_closing():
                    break
                data.extend(chunk)
                while True:
                    end = data.find(b"\xff\xd9")
                    if end < 0:
                        break
                    start = data.find(b"\xff\xd8", 0, end)
                    if start >= 0:
                        self.frame = bytes(data[start:end+2])
                        self.sender = writer
                        self.changed.set()
                        self.changed = asyncio.Event()
                    del data[:end+2]
                if len(data) > 4*1024*1024:
                    break
        except ConnectionError:
            pass
        finally:
            if self.sender is writer:
                self.sender = self.frame = None
            self.clients.discard(writer)
            writer.close()

    async def _view(self, reader, writer):
        self.clients.add(writer)
        try:
            req = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 4)
            if req.split(b"\r\n")[0] != f"GET {self.path} HTTP/1.1".encode():
                writer.write(b"HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n")
                return
            writer.write(b"HTTP/1.1 200 OK\r\nCache-Control: no-store\r\n"
                         b"Access-Control-Allow-Origin: *\r\n"
                         b"Content-Type: multipart/x-mixed-replace; boundary=airframe\r\n\r\n")
            while not writer.is_closing() and not reader.at_eof():
                event = self.changed
                if self.frame:
                    writer.write(b"--airframe\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n"
                                 % len(self.frame) + self.frame + b"\r\n")
                    await asyncio.wait_for(writer.drain(), 4)
                try:
                    await asyncio.wait_for(event.wait(), 2)
                except asyncio.TimeoutError:
                    pass
        except (ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()
