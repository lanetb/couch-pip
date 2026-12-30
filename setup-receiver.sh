#!/usr/bin/env bash
set -euo pipefail
if (( EUID == 0 )); then echo "Run as your Steam user without sudo."; exit 1; fi
if command -v uxplay >/dev/null; then
  uxplay -h | grep -E -- '-pw|-vs |-avdec' || true
  echo "Native UxPlay detected. Ensure GStreamer has libav, good, bad, base and PulseAudio plugins."
  exit 0
fi
command -v podman >/dev/null || { echo "Podman is unavailable. See README.md for native dependencies."; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
curl -fLsS --retry 3 https://codeload.github.com/FDH2/UxPlay/tar.gz/026f9ba0a59d41002958e32f594c50d4be12c687 -o ux.tar.gz
echo '5e9827a8b425b81725869f86c1b21612ea2a6cacdcaee3ed424a4b791ee4e93b  ux.tar.gz' | sha256sum -c -
cat >Containerfile <<'EOF'
FROM docker.io/library/debian:trixie-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake pkg-config libplist-dev libssl-dev libgstreamer-plugins-base1.0-dev libgstreamer1.0-dev
COPY ux.tar.gz /src/
WORKDIR /src
RUN tar xzf ux.tar.gz --strip-components=1 && cmake -S . -B build -DNO_X11_DEPS=ON -DUSE_MDNS=ON -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2
FROM docker.io/library/debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends libplist-2.0-4 libssl3t64 libdbus-1-3 gstreamer1.0-tools gstreamer1.0-libav gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-pulseaudio gstreamer1.0-x && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/build/uxplay /usr/local/bin/uxplay
RUN uxplay -h >/dev/null && gst-inspect-1.0 avdec_h264 && gst-inspect-1.0 pulsesink && gst-launch-1.0 -q videotestsrc num-buffers=2 ! videoconvert ! video/x-raw,format=I420 ! jpegenc ! fakesink && gst-inspect-1.0 tcpclientsink
ENTRYPOINT ["/usr/local/bin/uxplay"]
EOF
podman build -t localhost/couch-air:1 .
echo "Receiver built. Return to Gaming Mode and open Couch Air."
