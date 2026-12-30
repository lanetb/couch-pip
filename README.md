# Couch Air 0.1.5 • SteamOS test build

Mirror your iPhone in a resizable window over SteamOS games using Control Center. Couch Air is a Decky Loader plugin with automatic rotation, audio playback, YouTube controls and Jellyfin support. No iOS app is needed.

**[Download the Decky installer](./Couch-Air-0.1.5.zip)** · [First use](#first-use) · [Troubleshooting](#troubleshooting)

Use the installer linked above for Decky. GitHub's **Code → Download ZIP** packages the entire development repository.

Based on [Couch PiP 0.9.4 by CaraJean206](https://github.com/CaraJean206/couch-pip/tree/cc54e31bcc56d8db6e70cbc1438c120a86833d9f), which derives from Ross Squires' Picture in Picture. Couch Air uses separate settings and disables upstream updates. Disable other PiP plugins while testing.

## Mirror volume in 0.1.5

During mirroring, open Decky → Couch Air → Mirror volume. Adjust in 5% steps from mute to 100%. The setting is remembered separately from web playback. The default SteamOS route scales only the mirrored PCM. Direct audio uses pactl to target the current receiver stream and may take a moment to apply after reconnecting. If direct volume is unavailable, stop the receiver and disable Direct audio. No receiver rebuild is required.

## YouTube controls in 0.1.4

Close the picture or stop the receiver before installing the ZIP through Decky. No receiver rebuild is needed. Open the built-in YouTube source, then open Couch Air in Quick Access. Under playback controls choose Skip ad or enable Auto-skip YouTube ads. The toggle defaults to off and is saved locally. It keeps working with Quick Access closed. Safe mode pauses automatic skipping.

Both controls press an available YouTube Skip button. They leave countdowns and unskippable ads alone. They cannot control YouTube on a mirrored iPhone. YouTube layout changes may affect detection. The included test_skip.py exercises the page helper using simulated buttons in Chromium. Live YouTube and SteamOS have not been verified.

## Mirror sizing

Stop the receiver, install this ZIP in Decky and restart mirroring. No setup script or receiver rebuild is needed. The window follows the mirrored image as you rotate in apps that support landscape. Turn off iPhone Portrait Orientation Lock if needed. Size sets the longer edge relative to screen width. Expand fits the image inside the available area. Web pictures retain the original layout.

Trim black bars is enabled by default. It scans a low-resolution sample in memory every 180 ms and checks for centered black borders. It leaves the last size in place during fades. If a dark app gets cropped, switch off Trim black bars in the active panel. The window will still track actual changes in the transmitted frame dimensions. A fixed-size stream with baked-in bars needs trimming enabled to follow the active image.

The test_fit.py check uses Pillow, Playwright, Chromium and the project build tools. It sends simulated portrait and landscape images in one MJPEG session with and without embedded bars.

## Audio settings

Stop the receiver and install the new ZIP in Decky. Keep your existing receiver image. Leave Play iPhone audio on and Direct audio off. Start mirroring and play an unmuted video in Photos. Check the audio status in the Decky panel.

- SteamOS • audio signal means nonzero samples reached the host player. Check SteamOS output selection and volume if silent.
- Waiting for iPhone audio means no recent samples. Check playback on the phone. Silent stream means the samples contain only zeros.
- Playback failed means the host player could not take the stream. Stop, enable Direct audio and start again to use the original receiver path.
- Direct receiver audio uses the previous PulseAudio socket route. This is also the fallback if neither pacat nor pw-cat is on the host PATH.

The new route sends 48 kHz stereo PCM over loopback to pacat or pw-cat. No receiver image changes are needed. The test_audio.py test uses GStreamer, an isolated PulseAudio server and a virtual output to check for nonzero audio. Physical hardware and the pw-cat fallback have not been tested.

## First use

1. In SteamOS Desktop Mode, save Couch-Air-0.1.5.zip in Downloads. Open Konsole and run the two lines below. Keep the ZIP for Decky.
2. Run as the same Steam user Decky uses, without sudo. The script downloads pinned UxPlay 1.74 source, checks its SHA-256 and uses rootless Podman to build a local Debian image with GStreamer. Allow several minutes and a few GB of free space for image layers. It does not change SteamOS's read-only system partition.
3. In Gaming Mode open Decky settings, enable Developer Mode, then choose Developer → Install Plugin from ZIP File and select the original ZIP.
4. Close any open web picture. Open Decky → Couch Air → Mirror iPhone. On iPhone open Control Center → Screen Mirroring → Couch Air. Enter the six digits shown on the TV if prompted. Start with Photos or the Home Screen. For a large image rotate the phone to landscape if the app supports it.
5. In Couch Air choose a position, size, opacity or Expand. Close Quick Access to play. Use **Stop receiver** when done, even if you already stopped mirroring on the phone. This ends discovery, removes the overlay and discards the password. A new password is generated on the next start.

```bash
cd ~/Downloads
unzip -p Couch-Air-0.1.5.zip couch-air/setup-receiver.sh > setup-receiver.sh && bash setup-receiver.sh
```

## Troubleshooting

- Use the same trusted LAN for both devices. Start with both on the main network, not a guest or isolated IoT network. Discovery needs multicast DNS (UDP 5353). AirPlay also negotiates local TCP and UDP connections. No internet port forwarding is required.
- If the receiver exits, try turning off iPhone audio before starting. The Podman route shares the host network and optionally mounts the user's PulseAudio socket for PipeWire audio. The video relay listens only on loopback. The receiver password is visible to viewers and may be visible to local processes. Avoid displaying sensitive notifications while mirroring.
- Missing Podman or incompatible user namespaces can prevent setup. An alternative on a Linux system you manage is a native UxPlay 1.74 on Decky's PATH with internal mDNS or working Avahi, plus GStreamer base, good, bad, libav, JPEG, TCP and PulseAudio plugins. A native executable takes priority over Podman. Avoid custom ~/.uxplayrc overrides. The setup script skips the build if it detects native UxPlay.
- Check the local build with `podman run --rm localhost/couch-air:1 -h`. If Decky crashes, check `podman ps` for a leftover couch-air container and stop it with `podman stop NAME` using its actual name. Uninstall through Decky after stopping the receiver. Remove the local image with `podman rmi localhost/couch-air:1`. Build caches may remain.
- Protected video may appear black or play only audio. This is screen mirroring, not an in-app streaming target for DRM services. A 1280×720, 30 fps stream is requested. Actual resolution, frame rate and latency depend on the phone, network and CPU. The software decoder and JPEG conversion add CPU overhead. Audio is handled separately and may drift. The last frame may remain until the receiver stops.
- If the picture only appears with Steam menus open, check the upstream composition diagnostics in web mode. Steam client changes may affect the overlay. If video stays blank even in Photos, record any error from the panel and the SteamOS and Decky versions.

## Implementation and verification

The plugin hosts an image in the Steam UI using Couch PiP's composition request and placement calculations. UxPlay sends JPEG frames through a local TCP connection. Python serves the latest frame as a token-protected multipart image. Only the receiver advertises on the LAN. No cloud relay or recording is used.

The ZIP includes frontend source, compiled frontend and Python backend. Inside the extracted couch-air folder use `npm ci`, `npm run check` and `npm run build` to rebuild. The optional Linux integration test uses Python Playwright, Chromium (or CHROMIUM environment variable) and GStreamer with videotestsrc, jpegenc and tcpclientsink. Run `python test_video.py`. It substitutes a timer for the receiver process and tests moving frames in Chromium, token rejection and cleanup. Real UxPlay initialized video and server sockets in a separate Linux check. This environment has only loopback so multicast discovery failed. Podman setup, actual iPhone pairing, audio and SteamOS Game Mode require hardware validation.

Original source https://github.com/CaraJean206/couch-pip • BSD-3-Clause, see LICENSE and THIRD_PARTY_NOTICES.md.
External receiver https://github.com/FDH2/UxPlay • GPL-3.0, built separately by the setup script. No receiver binary is included.

## Development

Use Node.js 22 or newer and Python 3.11 or newer. Build and package from the repository root.

```bash
npm ci
npm run check
npm run build
python3 package_plugin.py
```

Run `python3 test_startup.py` for receiver lifecycle tests. The optional Chromium tests in `test_skip.py`, `test_fit.py` and `test_video.py` use Python Playwright and a Chromium executable. The rotation test also uses Pillow. Video and audio tests require GStreamer. The audio test additionally uses PulseAudio and pacat. Each file is a standalone script.
