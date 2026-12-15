import os
import queue
import sys
import threading
import time
import cv2

RTSP_HOST = os.getenv("RTSP_HOST", "127.0.0.1")
RTSP_PORT = os.getenv("RTSP_PORT", "8554")

# RTSP cameras matching virtual_cameras.py default mount points
CAMERAS = {
    i: f"rtsp://{RTSP_HOST}:{RTSP_PORT}/camera{i}"
    for i in range(1, 9)
}

WINDOW_NAME = "RTSP Camera Viewer"
FRAME_TIMEOUT_SECONDS = 5
RECONNECT_DELAY_SECONDS = 1


class CameraReader:
    """Reads RTSP frames on a background thread so UI/input stays responsive."""

    def __init__(self, camera_id, url):
        self.camera_id = camera_id
        self.url = url
        self.frames = queue.Queue(maxsize=1)
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.error = None

    def start(self):
        self.thread.start()

    def _run(self):
        cap = None
        try:
            # OpenCV FFmpeg timeout parameters are in microseconds.
            # These are supported by recent OpenCV builds with FFmpeg.
            params = [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000,
            ]
            try:
                cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG, params)
            except (TypeError, cv2.error):
                # Compatibility fallback for OpenCV builds without open params.
                cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)

            if not cap.isOpened():
                self.error = "Connection failed or camera is unavailable."
                return

            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            while not self.stop_event.is_set():
                ok, frame = cap.read()
                if not ok:
                    self.error = "Stream ended or frame read failed."
                    break

                # Keep only the newest frame to avoid latency buildup.
                try:
                    self.frames.put_nowait(frame)
                except queue.Full:
                    try:
                        self.frames.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        self.frames.put_nowait(frame)
                    except queue.Full:
                        pass
        except Exception as exc:
            self.error = str(exc)
        finally:
            if cap is not None:
                cap.release()

    def get_frame(self):
        newest = None
        while True:
            try:
                newest = self.frames.get_nowait()
            except queue.Empty:
                return newest

    def stop(self, wait_seconds=1.0):
        self.stop_event.set()
        self.thread.join(timeout=wait_seconds)
        # If FFmpeg is still blocked, its daemon thread cannot block the app exit.
        return not self.thread.is_alive()


def run_viewer():
    print("=" * 55)
    print("              RTSP CAMERA VIEWER")
    print("=" * 55)
    print("Camera IDs:")
    for camera_id, url in CAMERAS.items():
        print(f"  {camera_id}: {url}")
    print()
    print("Controls:")
    print("  In terminal: enter 1-8 and press Enter to switch camera")
    print("  In terminal: q and Enter to quit")
    print("  In video window: q or ESC to return to camera selection")
    print()

    commands = queue.Queue()
    quit_event = threading.Event()

    def input_worker():
        while not quit_event.is_set():
            try:
                line = input("Camera ID (1-8, q to quit): ").strip()
            except (EOFError, KeyboardInterrupt):
                commands.put("quit")
                return
            commands.put(line)

    input_thread = threading.Thread(target=input_worker, daemon=True)
    input_thread.start()

    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
    reader = None
    current_camera = None
    last_status = 0.0

    try:
        while True:
            # Process terminal commands without blocking the display loop.
            requested = None
            while True:
                try:
                    requested = commands.get_nowait()
                except queue.Empty:
                    break

                if requested is None:
                    continue
                if requested.lower() == "q":
                    print("[INFO] Exiting.")
                    return
                if requested.isdigit() and int(requested) in CAMERAS:
                    requested = int(requested)
                    if requested != current_camera:
                        if reader is not None:
                            print("[INFO] Closing previous camera...")
                            reader.stop()
                            reader = None
                        current_camera = requested
                        print(f"[INFO] Connecting to camera {current_camera}...")
                        reader = CameraReader(current_camera, CAMERAS[current_camera])
                        reader.start()
                    else:
                        print(f"[INFO] Camera {current_camera} is already selected.")
                else:
                    print("[ERROR] Enter a camera number from 1 to 8, or q.")

            if reader is not None:
                frame = reader.get_frame()
                if frame is not None:
                    cv2.imshow(WINDOW_NAME, frame)
                elif reader.error and time.monotonic() - last_status > 2:
                    print(f"[WARNING] Camera {current_camera}: {reader.error}")
                    last_status = time.monotonic()

                if not reader.thread.is_alive() and reader.error:
                    # Leave the window responsive and allow another camera selection.
                    pass
            else:
                blank = cv2.getWindowImageRect(WINDOW_NAME)
                # Don't display a fake frame; the window remains available for key input.
                cv2.setWindowTitle(WINDOW_NAME, "RTSP Camera Viewer - choose camera in terminal")

            key = cv2.waitKey(15) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                if reader is not None:
                    print("[INFO] Returning to camera selection...")
                    reader.stop()
                    reader = None
                    current_camera = None
                else:
                    print("[INFO] No camera is open. Use the terminal or q + Enter to quit.")

    except KeyboardInterrupt:
        print("\n[INFO] Interrupted.")
    finally:
        quit_event.set()
        if reader is not None:
            reader.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_viewer()
