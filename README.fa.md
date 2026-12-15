<div dir="rtl" align="right">

<div align="center">

# 📡 شبیه‌ساز دوربین‌های مجازی RTSP (`virtual-rtsp-cameras`)

**استریم چنددوربینه سازگار با دیکودر سخت‌افزاری جتسون (NVDEC) با MediaMTX و FFmpeg (`h264_nvenc` / `libx264`)**

[![Language: English](https://img.shields.io/badge/Docs-English-blue.svg)](README.md)
[![Language: Persian](https://img.shields.io/badge/Docs-%D9%81%D8%A7%D8%B1%D8%B3%DB%8C-green.svg)](README.fa.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Stack: MediaMTX + FFmpeg](https://img.shields.io/badge/RTSP-MediaMTX%20%2B%20FFmpeg-blue.svg)](#معماری-جریان-استریم)
[![Target: DeepStream Pipeline](https://img.shields.io/badge/Target-DeepStream%20Pipeline-76B900.svg)](https://github.com/daily-daweed/jetson-deepstream-face-pipeline)

</div>

---

## فهرست مطالب
- [معرفی](#معرفی)
- [معماری جریان استریم](#معماری-جریان-استریم)
- [ویژگی‌های کلیدی](#ویژگی‌های-کلیدی)
- [نصب و اجرای سریع](#نصب-و-اجرای-سریع)
- [گزینه‌های خط فرمان (CLI)](#گزینه‌های-خط-فرمان-cli)
- [نمایشگر تعاملی RTSP](#نمایشگر-تعاملی-rtsp)
- [اکوسیستم ۴ریپویی پروژه](#اکوسیستم-۴ریپویی-پروژه)
- [گزارش مشکل، پیشنهاد و مشارکت](#-گزارش-مشکل-پیشنهاد-و-مشارکت)
- [لایسنس](#لایسنس)

---

## معرفی

ابزار **`virtual-rtsp-cameras`** یک شبیه‌ساز سبک برای تبدیل فایل‌های ویدیویی و وب‌کم به استریم‌های استاندارد **RTSP** است تا بدون نیاز به اتصال دوربین‌های فیزیکی مداربسته، بتوانید پایپ‌لاین [**`jetson-deepstream-face-pipeline`**](https://github.com/daily-daweed/jetson-deepstream-face-pipeline) (یا هر پایپ‌لاین DeepStream / OpenCV / GStreamer) را با ۴+ دوربین همزمان تست کنید.

استفاده ساده از `ffmpeg -c:v copy -stream_loop -1` معمولاً باعث قفل شدن دیکودر سخت‌افزاری جتسون (**NVDEC**) هنگام لوپ شدن ویدیو یا پرش تایم‌استمپ می‌شود؛ این ابزار با یکنواخت‌سازی تایم‌استمپ (`+genpts` / `make_zero`)، فریم‌ریت ثابت `25 fps`، کی‌فریم `IDR` هر ۱ ثانیه (`-g 25`) و فرمت `yuv420p` این مشکل را کاملاً برطرف می‌کند.

---

## معماری جریان استریم

```mermaid
flowchart LR
    VID["Sample Videos (videos/*.mp4, .mkv, ...)"] -->|"FFmpeg Loop + 25fps + IDR=25 + genpts"| MTX["MediaMTX RTSP Server (:8554)"]
    CAM["Optional Laptop/USB Webcam (/dev/video0 MJPEG Probe)"] -->|"FFmpeg v4l2 -> H.264"| MTX
    MTX -->|"rtsp://<LAN_IP>:8554/camera1..4"| DS["DeepStream Pipeline / rtsp_viewer.py"]
```

---

## ویژگی‌های کلیدی

* **لوپ پایدار و سازگار با Jetson NVDEC:** تولید پیوسته PTS، نرخ ثابت ۲۵ فریم، کی‌فریم ثانیه‌ای و `yuv420p` بدون گیر کردن در تکرار ویدیوها.
* **تشخیص خودکار انکودر GPU/CPU (`--encoder auto`):** در صورت وجود کارت گرافیک NVIDIA از `h264_nvenc` (بدون بار روی CPU) و در غیر این صورت از `libx264` بهینه‌شده استفاده می‌کند.
* **پروب هوشمند وب‌کم فیزیکی (`/dev/video0`):** فرمت‌های `v4l2` را بررسی کرده و `mjpeg` با فریم‌ریت ۳۰ را به جای `yuyv422` تار انتخاب می‌کند و به‌عنوان دوربین آخر استریم می‌گیرد.
* **کنترل دقیق رزولوشن و تعداد دوربین + خروج تمیز:** امکان تنظیم دقیق ابعاد (مثلاً `--width 1280 --height 720` برای پایپ‌لاین 720p) و بستن مرحله‌ای FFmpeg قبل از MediaMTX در زمان `Ctrl+C` برای جلوگیری از `Broken pipe`.
* **ابزار تست بصری سریع (`rtsp_viewer.py`):** با صف تک‌فریمی بدون تاخیر برای مشاهده و سوییچ بین دوربین‌های `1..8`.

---

## نصب و اجرای سریع

### ۱. پیش‌نیازها
* نصب بودن `ffmpeg` روی لینوکس (`sudo apt install ffmpeg`)
* پایتون ۳ (در صورت استفاده از `rtsp_viewer.py` دستور `pip install -r requirements.txt` را بزنید)

### ۲. کلون و دریافت باینری MediaMTX
```bash
git clone https://github.com/daily-daweed/virtual-rtsp-cameras.git
cd virtual-rtsp-cameras
chmod +x setup_mediamtx.sh
./setup_mediamtx.sh
```

### ۳. قرار دادن ویدیوها و شروع استریم
ویدیوهای تست (`.mp4`، `.mkv` و ...) را داخل پوشه `./videos/` بگذارید و اجرا کنید:

* **حالت ۴ دوربین مجازی روی رزولوشن `720p` (هماهنگ با پروفایل DeepStream):**
```bash
python3 virtual_cameras.py --no-webcam --max-cameras 4 --width 1280 --height 720
```

* **حالت ۳ ویدیوی مجازی + وب‌کم لپ‌تاپ به عنوان دوربین ۴ (با رزولوشن `720p`):**
```bash
python3 virtual_cameras.py --width 1280 --height 720
```

---

## گزینه‌های خط فرمان (CLI)

| آرگومان | پیش‌فرض | توضیح |
| :--- | :--- | :--- |
| `--ip` | آی‌پی LAN | آی‌پی نمایشی برای اتصال برد جتسون |
| `--port` | `8554` | پورت سرویس RTSP |
| `--videos-dir` | `./videos` | مسیر پوشه فایل‌های ویدیویی |
| `--encoder` | `auto` | انتخاب انکودر (`auto`, `nvenc`, `x264`, `copy`) |
| `--max-cameras` | `3` | حداکثر تعداد استریم ویدیویی (با `--no-webcam` برای ۴ دوربین `4` بگذارید) |
| `--video-indices` | `None` | انتخاب دقیق ایندکس ویدیوها (مثلاً `--video-indices 0 1 2 3`) |
| `--webcam` / `--no-webcam` | تشخیص خودکار | فعال یا غیرفعال کردن وب‌کم `/dev/video0` |
| `--width` / `--height` | `1920` / `1080` | رزولوشن خروجی استریم (برای 720p برابر `1280` و `720` بگذارید) |

---

## نمایشگر تعاملی RTSP

برای دیدن سریع استریم‌ها بدون بالا آوردن DeepStream:
```bash
RTSP_HOST=127.0.0.1 RTSP_PORT=8554 python3 rtsp_viewer.py
```
در ترمینال عدد `1` تا `8` را بزنید تا دوربین تغییر کند، یا `q` برای خروج.

---

## اکوسیستم ۴ریپویی پروژه

| ریپازیتوری | نقش در سیستم | لینک |
| :--- | :--- | :--- |
| **Virtual RTSP Cameras** *(همین ریپو)* | شبیه‌ساز استریم چنددوربینه MediaMTX + FFmpeg و وب‌کم | فعال |
| **DeepStream Face Pipeline** | هسته پردازش لبه C++17 / DeepStream / CUDA / TensorRT / FAISS / Gateway | [daily-daweed/jetson-deepstream-face-pipeline](https://github.com/daily-daweed/jetson-deepstream-face-pipeline) |
| **RL Golden-Shot Selector** | آموزش عامل Masked-PPO و اکسپورت هدر C++17 | [daily-daweed/deepstream-rl-frame-selector](https://github.com/daily-daweed/deepstream-rl-frame-selector) |
| **Jetson Face LCC Server** | وب‌داشبورد مرکزی FastAPI، WebSockets، سرور TCP و خوشه‌بندی FAISS | [daily-daweed/jetson-face-lcc-server](https://github.com/daily-daweed/jetson-face-lcc-server) |
| **پکیج جامع داکر (All-in-One Suite)** | اجرای یکجای کل ۴ ماژول با Docker Compose + ساب‌ماژول‌ها | [daily-daweed/jetson-face-surveillance-suite](https://github.com/daily-daweed/jetson-face-surveillance-suite) |

---

## 🤝 گزارش مشکل، پیشنهاد و مشارکت

اگر هنگام استفاده به مشکلی برخوردید، باگی پیدا کردید یا پیشنهاد و ایده‌ای برای بهتر شدن این ابزار دارید، **خیلی خوشحال و ممنون می‌شوم مشارکت کنید تا این پروژه را با هم بهتر و کامل‌تر کنیم!**

* می‌توانید یک [Issue](https://github.com/daily-daweed/virtual-rtsp-cameras/issues) باز کنید یا **Pull Request** بفرستید.

---

## لایسنس

منتشرشده تحت [لایسنس MIT](LICENSE).

</div>
