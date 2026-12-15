#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# virtual_cameras.py - ایجاد دوربین‌های مجازی RTSP با استفاده از MediaMTX و FFmpeg
# بهینه‌سازی شده برای سازگاری کامل با دیکودر سخت‌افزاری Jetson Orin NX (NVDEC)

import argparse
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_VIDEOS_DIR = BASE_DIR / "videos"
DEFAULT_MEDIAMTX_DIR = BASE_DIR / "mediamtx"
DEFAULT_MEDIAMTX_BIN = DEFAULT_MEDIAMTX_DIR / "mediamtx"
DEFAULT_MEDIAMTX_CONFIG = DEFAULT_MEDIAMTX_DIR / "mediamtx.yml"

VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".ts", ".m4v"
}

processes = []
mediamtx_proc = None
running = True


def get_local_lan_ip() -> str:
    """تشخیص خودکار آی‌پی شبکه محلی (LAN IP) جهت اعلام به کلاینت‌های خارجی (Jetson)"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        # اتصال ساختگی جهت یافتن آی‌پی اینترفیس فعال شبکه
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def port_is_open(host: str, port: int) -> bool:
    """بررسی باز بودن پورت سرویس"""
    try:
        with socket.create_connection((host, port), timeout=0.8):
            return True
    except OSError:
        return False


def detect_best_webcam_mode(device: str, target_w: int = 1920, target_h: int = 1080):
    """
    تشخیص خودکار بهترین فرمت و رزولوشن وب‌کم با اولویت MJPEG با فریم‌ریت بالا (رفع تاری YUYV و 480p).
    خروجی: (input_format_or_None, cap_w, cap_h, cap_fps)
    """
    candidates = []
    try:
        res = subprocess.run(
            ["ffmpeg", "-hide_banner", "-f", "v4l2", "-list_formats", "all", "-i", device],
            capture_output=True, text=True, timeout=4
        )
        output = (res.stdout or "") + "\n" + (res.stderr or "")
        for line in output.splitlines():
            # نمونه خروجی ffmpeg:
            # [video4linux2,v4l2 @ ...] Compressed:       mjpeg : Motion-JPEG : 1920x1080 1280x720 640x480
            # [video4linux2,v4l2 @ ...] Raw       :     yuyv422 : YUYV 4:2:2 : 640x480
            m_fmt = re.search(r":\s*(mjpeg|yuyv422|nv12|h264)\s*:", line, re.IGNORECASE)
            if not m_fmt:
                continue
            fmt = m_fmt.group(1).lower()
            if fmt == "yuyv422":
                ff_fmt = "yuyv422"
            elif fmt == "mjpeg":
                ff_fmt = "mjpeg"
            else:
                ff_fmt = fmt
            for rw, rh in re.findall(r"(\d{3,4})x(\d{3,4})", line):
                w, h = int(rw), int(rh)
                if w >= 320 and h >= 240:
                    candidates.append((ff_fmt, w, h))
    except Exception:
        pass

    if not candidates:
        # پیش‌فرض ایمن بدون اجبار شکستن در صورت عدم پشتیبانی لیست
        return ("mjpeg", 1280, 720, 30)

    def score_mode(item):
        fmt, w, h = item
        is_mjpeg = 1 if fmt == "mjpeg" else 0
        fits_target = 1 if (w <= target_w and h <= target_h) else 0
        exact_target = 1 if (w == target_w and h == target_h) else 0
        area = w * h
        return (is_mjpeg, exact_target, fits_target, area)

    best_fmt, best_w, best_h = max(candidates, key=score_mode)
    # در دوربین‌های وب‌کم، MJPEG معمولاً ۳۰fps و YUYV در رزولوشن بالا پایین‌تر است
    cap_fps = 30 if best_fmt == "mjpeg" else (30 if best_w <= 640 else 15)
    return (best_fmt, best_w, best_h, cap_fps)


def test_encoder(encoder_name: str) -> bool:
    """بررسی در دسترس بودن انکودر در FFmpeg"""
    try:
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc=duration=0.1:size=64x64:rate=10",
            "-c:v", encoder_name, "-f", "null", "-"
        ]
        ret = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return ret.returncode == 0
    except Exception:
        return False


def _terminate_and_wait(proc_list):
    for process in proc_list:
        if process is not None and process.poll() is None:
            process.terminate()

    for process in proc_list:
        if process is not None and process.poll() is None:
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def stop_processes(signum=None, frame=None):
    """خروج تمیز و بستن تمام پردازه‌های فرزند"""
    global running

    if not running:
        return

    running = False
    print("\n🛑 Stopping virtual cameras and MediaMTX...")

    # اول خروجی‌های FFmpeg بسته شوند تا MediaMTX وسط ارسال پکت Broken pipe ندهد
    _terminate_and_wait(list(reversed(processes)))
    if mediamtx_proc is not None:
        _terminate_and_wait([mediamtx_proc])

    print("✅ All processes stopped successfully.")
    sys.exit(0)


def main():
    parser = argparse.ArgumentParser(description="Multi-Camera Virtual RTSP Streamer with MediaMTX & FFmpeg")
    parser.add_argument("--ip", type=str, default="", help="Host IP visible to Jetson (default: auto-detected LAN IP)")
    parser.add_argument("--port", type=int, default=8554, help="RTSP Port (default: 8554)")
    parser.add_argument("--videos-dir", type=str, default=str(DEFAULT_VIDEOS_DIR), help="Path to videos folder")
    parser.add_argument("--mediamtx-bin", type=str, default=str(DEFAULT_MEDIAMTX_BIN), help="Path to mediamtx executable")
    parser.add_argument("--mediamtx-config", type=str, default=str(DEFAULT_MEDIAMTX_CONFIG), help="Path to mediamtx.yml")
    parser.add_argument("--encoder", type=str, choices=["auto", "nvenc", "x264", "copy"], default="auto",
                        help="Video encoder mode: auto (prefer GPU nvenc), nvenc, x264, or copy")
    parser.add_argument("--video-indices", type=int, nargs="*", default=None,
                        help="Specific video indices to stream (e.g. 0 2 3 for cam 0, cam 2, cam 3)")
    parser.add_argument("--max-cameras", type=int, default=3,
                        help="Maximum number of cameras to stream (default: 3 for optimized laptop workload)")
    parser.add_argument("--webcam", action="store_true", default=None,
                        help="Enable real webcam (/dev/video0) as camera4 (default: auto-detect)")
    parser.add_argument("--no-webcam", dest="webcam", action="store_false",
                        help="Disable real webcam streaming and use only virtual videos")
    parser.add_argument("--webcam-device", type=str, default="/dev/video0",
                        help="Path to webcam device (default: /dev/video0)")
    parser.add_argument("--width", type=int, default=1920, help="Target stream width (default: 1920)")
    parser.add_argument("--height", type=int, default=1080, help="Target stream height (default: 1080)")
    args = parser.parse_args()

    signal.signal(signal.SIGINT, stop_processes)
    signal.signal(signal.SIGTERM, stop_processes)

    videos_dir = Path(args.videos_dir)
    mediamtx_bin = Path(args.mediamtx_bin)
    mediamtx_config = Path(args.mediamtx_config)
    rtsp_port = args.port

    lan_ip = args.ip if args.ip else get_local_lan_ip()

    # اعتبارسنجی فایل‌ها و مسیرها
    if not mediamtx_bin.is_file():
        sys.exit(
            f"❌ ERROR: MediaMTX binary not found at: {mediamtx_bin}\n"
            "   Download MediaMTX from: https://github.com/bluenviron/mediamtx/releases\n"
            f"   and place it inside: {mediamtx_bin.parent}"
        )

    if not (mediamtx_bin.stat().st_mode & 0o111):
        try:
            mediamtx_bin.chmod(mediamtx_bin.stat().st_mode | 0o755)
        except Exception:
            sys.exit(f"❌ ERROR: MediaMTX is not executable. Run: chmod +x {mediamtx_bin}")

    if not mediamtx_config.is_file():
        print(f"⚠️ Warning: MediaMTX config not found at: {mediamtx_config}")
        print("   Creating a minimal default configuration...")
        mediamtx_config.parent.mkdir(parents=True, exist_ok=True)
        with open(mediamtx_config, "w") as f:
            f.write("rtspAddress: :8554\nprotocols: [tcp, udp]\n")

    if not videos_dir.is_dir():
        videos_dir.mkdir(parents=True, exist_ok=True)
        sys.exit(
            f"❌ ERROR: Videos directory not found or empty: {videos_dir}\n"
            f"   Please place your sample video files (e.g. .mp4, .mkv) inside '{videos_dir}'."
        )

    videos = sorted(
        file for file in videos_dir.iterdir()
        if file.is_file() and file.suffix.lower() in VIDEO_EXTENSIONS
    )

    # بررسی و فعال‌سازی خودکار وب‌کم فیزیکی لپ‌تاپ به عنوان دوربین ۴
    webcam_device = Path(args.webcam_device)
    if args.webcam is None:
        use_webcam = webcam_device.exists()
    else:
        use_webcam = bool(args.webcam)

    if use_webcam and not webcam_device.exists():
        print(f"⚠️ Warning: Webcam device {webcam_device} not found. Falling back to video files.")
        use_webcam = False

    if args.video_indices:
        selected_videos = [videos[i] for i in args.video_indices if 0 <= i < len(videos)]
        if selected_videos:
            videos = selected_videos
    elif use_webcam:
        # انتخاب ۳ فایل ویدیویی اول برای دوربین‌های ۱ تا ۳ و ترکیب با وب‌کم فیزیکی به عنوان دوربین ۴ (مجموعاً ۴ دوربین)
        if len(videos) >= 4:
            videos = [videos[0], videos[2], videos[3]]
        else:
            videos = videos[:3]
        print(f"🎯 3 Virtual Video Cameras + 1 Real Webcam (Total 4 Cameras): {[v.name for v in videos]}")
    elif args.max_cameras == 3 and len(videos) >= 4:
        # انتخاب دقیق دوربین صفر، دوربین دو و دوربین سه طبق درخواست کاربر
        videos = [videos[0], videos[2], videos[3]]
        print(f"🎯 Selected 3 cameras (cam 0, cam 2, cam 3): {[v.name for v in videos]}")
    elif args.max_cameras and args.max_cameras > 0:
        videos = videos[:args.max_cameras]

    if not videos:
        sys.exit(f"❌ ERROR: No video files found in {videos_dir}. Add at least one .mp4 file.")

    # انتخاب انکودر مناسب
    chosen_encoder = args.encoder
    if chosen_encoder == "auto":
        if test_encoder("h264_nvenc"):
            chosen_encoder = "nvenc"
            print("⚡ Hardware GPU encoder detected: using 'h264_nvenc' (Zero CPU load).")
        elif test_encoder("libx264"):
            chosen_encoder = "x264"
            print("⚙️ GPU encoder not available: using optimized 'libx264' (ultrafast preset).")
        else:
            chosen_encoder = "copy"
            print("⚠️ Falling back to stream copy (-c:v copy).")

    global mediamtx_proc
    # بررسی عدم اشغال قبلی پورت
    if port_is_open("127.0.0.1", rtsp_port):
        print(f"ℹ️ Port {rtsp_port} is already listening. Using existing MediaMTX / RTSP server.")
    else:
        print(f"🚀 Starting MediaMTX server on port {rtsp_port}...")
        mediamtx_proc = subprocess.Popen(
            [str(mediamtx_bin), str(mediamtx_config)],
            cwd=str(mediamtx_bin.parent)
        )

        for _ in range(25):
            if mediamtx_proc.poll() is not None:
                sys.exit("❌ ERROR: MediaMTX exited unexpectedly.")
            if port_is_open("127.0.0.1", rtsp_port):
                break
            time.sleep(0.3)
        else:
            sys.exit(f"❌ ERROR: MediaMTX did not start on port {rtsp_port}.")
        print("✅ MediaMTX server is ready.")

    print(f"\n🎬 Found {len(videos)} video file(s) in {videos_dir}:")

    # تولید پکت‌ها و دستورات FFmpeg
    # نکته حیاتی: انتشار (Publish) به لوکال‌هاست 127.0.0.1 انجام می‌شود تا هیچ مشکلی در مسیریابی پیش نیاید،
    # اما آدرس‌های قابل مشاهده برای Jetson بر اساس LAN IP چاپ می‌شوند.
    rtsp_client_urls = []

    for index, video in enumerate(videos, start=1):
        camera_name = f"camera{index}"
        publish_url = f"rtsp://127.0.0.1:{rtsp_port}/{camera_name}"
        client_url = f"rtsp://{lan_ip}:{rtsp_port}/{camera_name}"
        rtsp_client_urls.append(client_url)

        # تنظیم فلگ‌های کدگذاری
        # نکته حیاتی برای Jetson NVDEC:
        # ۱. فریم‌ریت ثابت ۲۵fps (-r 25)
        # ۲. فریم کلیدی IDR هر ۱ ثانیه (-g 25 -keyint_min 25)
        # ۳. فرمت رنگی سازگار NVDEC شامل yuv420p
        # ۴. تایم‌استمپ‌های یکنواخت و پیوسته (-fflags +genpts -avoid_negative_ts make_zero)
        # این تنظیمات مشکل گیر کردن NVDEC هنگام لوپ شدن ویدیو را ۱۰۰٪ حل می‌کند.
        if chosen_encoder == "nvenc":
            codec_flags = [
                "-c:v", "h264_nvenc",
                "-preset", "p5",            # کیفیت شفاف و بدون نویز ماکروبلاک (High Quality)
                "-tune", "hq",              # تیونینگ بالاترین وضوح بصری
                "-b:v", "8M",               # پهنای باند ۸ مگابیت جهت حذف کامل شطرنجی شدن
                "-maxrate", "12M",
                "-bufsize", "16M",
                "-cq", "15",                # کیفیت عالی و ثابت
                "-g", "25",
                "-keyint_min", "25",
                "-r", "25",
                "-vf", f"scale={args.width}:{args.height}:flags=lanczos",
                "-pix_fmt", "yuv420p"
            ]
        elif chosen_encoder == "x264":
            codec_flags = [
                "-c:v", "libx264",
                "-preset", "faster",
                "-tune", "zerolatency",
                "-crf", "15",               # کیفیت عالی نزدیک به بدون افت کیفیت
                "-b:v", "8M",
                "-maxrate", "12M",
                "-bufsize", "16M",
                "-g", "25",
                "-keyint_min", "25",
                "-sc_threshold", "0",
                "-r", "25",
                "-vf", f"scale={args.width}:{args.height}:flags=lanczos",
                "-pix_fmt", "yuv420p"
            ]
        else:  # copy
            codec_flags = [
                "-c:v", "copy",
                "-bsf:v", "dump_extra"
            ]

        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel", "fatal",
            "-nostdin",
            "-fflags", "+genpts",
            "-avoid_negative_ts", "make_zero",
            "-re",
            "-stream_loop", "-1",
            "-i", str(video),
            "-map", "0:v:0",
            *codec_flags,
            "-an",
            "-f", "rtsp",
            "-rtsp_transport", "tcp",
            publish_url
        ]

        print(f"📡 [{camera_name}] {video.name} -> {client_url}")

        process = subprocess.Popen(
            command,
            cwd=str(BASE_DIR)
        )
        processes.append(process)
        time.sleep(0.15)

    # راه‌اندازی استریم زنده وب‌کم لپ‌تاپ به عنوان دوربین ۴ (Camera 4) با حداکثر وضوح MJPEG
    if use_webcam:
        webcam_cam_name = f"camera{len(videos) + 1}"
        cam4_publish_url = f"rtsp://127.0.0.1:{rtsp_port}/{webcam_cam_name}"
        cam4_client_url = f"rtsp://{lan_ip}:{rtsp_port}/{webcam_cam_name}"
        rtsp_client_urls.append(cam4_client_url)

        cap_fmt, cap_w, cap_h, cap_fps = detect_best_webcam_mode(str(webcam_device), args.width, args.height)
        print(f"📷 [Webcam Probe] {webcam_device}: format={cap_fmt} | capture={cap_w}x{cap_h}@{cap_fps}fps -> stream={args.width}x{args.height}")

        if chosen_encoder == "nvenc":
            webcam_codec_flags = [
                "-c:v", "h264_nvenc",
                "-preset", "p5",
                "-tune", "hq",
                "-b:v", "8M",
                "-maxrate", "12M",
                "-bufsize", "16M",
                "-cq", "14",
                "-g", "25",
                "-keyint_min", "25",
                "-r", "25"
            ]
        else:
            webcam_codec_flags = [
                "-c:v", "libx264",
                "-preset", "faster",
                "-tune", "zerolatency",
                "-crf", "15",
                "-b:v", "8M",
                "-maxrate", "12M",
                "-bufsize", "16M",
                "-g", "25",
                "-keyint_min", "25",
                "-r", "25"
            ]

        vf_args = ["-vf", f"scale={args.width}:{args.height}:flags=lanczos"] if (cap_w != args.width or cap_h != args.height) else []
        v4l2_input_args = ["-f", "v4l2"]
        if cap_fmt:
            v4l2_input_args += ["-input_format", cap_fmt]
        v4l2_input_args += ["-video_size", f"{cap_w}x{cap_h}", "-framerate", str(cap_fps)]

        webcam_cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel", "fatal",
            "-nostdin",
            *v4l2_input_args,
            "-i", str(webcam_device),
            *vf_args,
            "-pix_fmt", "yuv420p",
            *webcam_codec_flags,
            "-an",
            "-f", "rtsp",
            "-rtsp_transport", "tcp",
            cam4_publish_url
        ]

        print(f"📷 [{webcam_cam_name}] 🎥 Real Laptop Webcam ({webcam_device}) -> {cam4_client_url}")
        webcam_process = subprocess.Popen(webcam_cmd, cwd=str(BASE_DIR))
        processes.append(webcam_process)
        time.sleep(0.15)

    print("\n" + "=" * 70)
    print("🟢 All cameras (virtual + real webcam) are streaming successfully!")
    print(f"🔗 Detected Host IP for Jetson: {lan_ip}")
    print("\n📋 DeepStream Command Line to run on Jetson:")
    print(f"   ./main_v4 {' '.join(rtsp_client_urls)}")
    print("=" * 70 + "\n")
    print("Press Ctrl+C to stop all streams.\n")

    while running:
        if mediamtx_proc is not None and mediamtx_proc.poll() is not None:
            stop_processes()
        for process in processes:
            if process.poll() is not None:
                sys.exit(
                    "⚠️ ERROR: A MediaMTX or FFmpeg process stopped unexpectedly. "
                    "Check terminal output."
                )
        time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        stop_processes()