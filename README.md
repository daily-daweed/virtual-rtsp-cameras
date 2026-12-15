<div align="center">

# 📡 Virtual RTSP Multi-Camera Streamer

**NVDEC-Friendly Multi-Stream RTSP Simulator Powered by MediaMTX & FFmpeg (`h264_nvenc` / `libx264`)**

[![Language: English](https://img.shields.io/badge/Docs-English-blue.svg)](README.md)
[![Language: Persian](https://img.shields.io/badge/Docs-%D9%81%D8%A7%D8%B1%D8%B3%DB%8C-green.svg)](README.fa.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Stack: MediaMTX + FFmpeg](https://img.shields.io/badge/RTSP-MediaMTX%20%2B%20FFmpeg-blue.svg)](#system-flow)
[![Target: DeepStream Pipeline](https://img.shields.io/badge/Target-DeepStream%20Pipeline-76B900.svg)](https://github.com/daily-daweed/jetson-deepstream-face-pipeline)

</div>

---

## Table of Contents
- [Overview](#overview)
- [System Flow](#system-flow)
- [Key Features](#key-features)
- [Quick Start](#quick-start)
- [CLI Options](#cli-options)
- [Interactive RTSP Viewer](#interactive-rtsp-viewer)
- [Modular Ecosystem](#modular-ecosystem)
- [Contributions, Issues & Feedback](#-contributions-issues--feedback)
- [License](#license)

---

## Overview

**`virtual-rtsp-cameras`** is a lightweight multi-camera **RTSP virtual streaming harness** built to feed deterministic, hardware-compatible video streams into [**`jetson-deepstream-face-pipeline`**](https://github.com/daily-daweed/jetson-deepstream-face-pipeline) (or any GStreamer / OpenCV / DeepStream application) without needing physical IP cameras on your desk.

Standard naïve `ffmpeg -c:v copy -stream_loop -1` commands often stall NVIDIA Jetson's hardware decoder (**NVDEC**) on timestamp wraparounds or missing IDR keyframes. This tool solves that by producing continuous monotonic PTS timestamps, constant `25 fps`, 1-second IDR keyframes (`-g 25`), `yuv420p` pixel alignment, optional GPU `h264_nvenc` encoding, and live USB webcam (`/dev/video0`) probing.

---

## System Flow

```mermaid
flowchart LR
    VID["Sample Videos (videos/*.mp4, .mkv, ...)"] -->|"FFmpeg Loop + 25fps + IDR=25 + genpts"| MTX["MediaMTX RTSP Server (:8554)"]
    CAM["Optional Laptop/USB Webcam (/dev/video0 MJPEG Probe)"] -->|"FFmpeg v4l2 -> H.264"| MTX
    MTX -->|"rtsp://<LAN_IP>:8554/camera1..4"| DS["DeepStream Pipeline / rtsp_viewer.py"]
```

---

## Key Features

* **NVDEC-Safe Continuous Looping:** Uses `-fflags +genpts -avoid_negative_ts make_zero`, constant `25 fps`, `-g 25 -keyint_min 25`, and `yuv420p` so Jetson hardware decoders never freeze across video loop boundaries.
* **Auto GPU / CPU Encoder Detection (`--encoder auto`):** Automatically selects `h264_nvenc` (`p5` / `hq`) when an NVIDIA GPU encoder is available, falling back smoothly to `libx264` (`faster` / `zerolatency`).
* **Smart Webcam Probing (`--webcam` / `--no-webcam`):** Queries `v4l2` formats on `/dev/video0`, prioritizing high-FPS `mjpeg` (`1280×720@30fps`) over blurry low-FPS raw `yuyv422`, and attaches it cleanly as the last RTSP mount (`camera4`).
* **Custom Resolution & Camera Selection:** Override stream resolution (`--width 1280 --height 720` for 720p DeepStream profiles), pick exact video indices (`--video-indices`), and cleanly shut down FFmpeg publishers before stopping MediaMTX on `Ctrl+C`.
* **Low-Latency RTSP Viewer (`rtsp_viewer.py`):** OpenCV threaded reader (`queue.Queue(maxsize=1)` to prevent frame lag) for quick visual inspection across `camera1..camera8`.

---

## Quick Start

### 1. Prerequisites
* `ffmpeg` installed (`sudo apt install ffmpeg`)
* Python 3.9+ (install `opencv-python` only if using `rtsp_viewer.py`: `pip install -r requirements.txt`)

### 2. Clone & Install MediaMTX Binary
```bash
git clone https://github.com/daily-daweed/virtual-rtsp-cameras.git
cd virtual-rtsp-cameras
chmod +x setup_mediamtx.sh
./setup_mediamtx.sh
```

### 3. Add Sample Videos & Start Streaming
Place any `.mp4`, `.mkv`, `.avi`, `.mov`, `.ts`, or `.m4v` files inside `./videos/`, then run:

* **720p 4-Camera Profile (Pure Virtual Videos, Matching DeepStream 720p Config):**
```bash
python3 virtual_cameras.py --no-webcam --max-cameras 4 --width 1280 --height 720
```

* **3 Virtual Videos + Real Laptop Webcam (`/dev/video0`) at 720p:**
```bash
python3 virtual_cameras.py --width 1280 --height 720
```

The script automatically detects your LAN IP and prints the ready-to-paste DeepStream launch URLs (`rtsp://<LAN_IP>:8554/camera1 ...`).

---

## CLI Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--ip` | Auto LAN IP | Host IP printed in client RTSP URLs |
| `--port` | `8554` | RTSP server port |
| `--videos-dir` | `./videos` | Directory containing video clips |
| `--encoder` | `auto` | `auto`, `nvenc`, `x264`, or `copy` |
| `--max-cameras` | `3` | Max virtual video streams (use `4` with `--no-webcam`) |
| `--video-indices` | `None` | Specific sorted video indices (e.g., `--video-indices 0 1 2 3`) |
| `--webcam` / `--no-webcam` | Auto-detect | Force enable/disable `/dev/video0` as extra camera |
| `--webcam-device` | `/dev/video0` | Path to V4L2 camera device |
| `--width` / `--height` | `1920` / `1080` | Target stream resolution (use `1280` × `720` for 720p tests) |

---

## Interactive RTSP Viewer

Preview active RTSP mounts quickly without launching DeepStream:
```bash
# Optional: override host/port
RTSP_HOST=127.0.0.1 RTSP_PORT=8554 python3 rtsp_viewer.py
```
Enter camera ID `1–8` in the terminal to switch live streams, or `q` to quit.

---

## Modular Ecosystem

This repository provides the RTSP stream simulation layer for the complete edge face analytics suite:

| Repository | Role | Link |
| :--- | :--- | :--- |
| **Virtual RTSP Cameras** *(this repo)* | MediaMTX + FFmpeg multi-camera RTSP & webcam simulator | Active |
| **DeepStream Face Pipeline** | Edge C++17 / DeepStream / CUDA / TensorRT / FAISS / Gateway | [daily-daweed/jetson-deepstream-face-pipeline](https://github.com/daily-daweed/jetson-deepstream-face-pipeline) |
| **RL Golden-Shot Selector** | Masked-PPO optimal-stopping & 2-shot fusion (`~3 µs/face` C++17 export) | [daily-daweed/deepstream-rl-frame-selector](https://github.com/daily-daweed/deepstream-rl-frame-selector) |
| **Jetson Face LCC Server** | FastAPI central dashboard, WebSockets, TCP ingest & FAISS clustering | [daily-daweed/jetson-face-lcc-server](https://github.com/daily-daweed/jetson-face-lcc-server) |
| **All-in-One Docker Suite** | Unified Docker Compose + Git Submodules stack with live demo GIF | [daily-daweed/jetson-face-surveillance-suite](https://github.com/daily-daweed/jetson-face-surveillance-suite) |

---

## 🤝 Contributions, Issues & Feedback

If you encounter any issues, FFmpeg/NVENC compatibility quirks, or have suggestions to make streaming and testing even smoother, **I would really appreciate your feedback and contributions—let's make this better together!**

* Open an [Issue](https://github.com/daily-daweed/virtual-rtsp-cameras/issues) with your OS/FFmpeg details, or submit a **Pull Request** anytime.

---

## License

Released under the [MIT License](LICENSE).
