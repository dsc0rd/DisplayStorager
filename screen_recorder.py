import os
import json
import subprocess
import time
import threading
from pathlib import Path
from datetime import datetime
from pystray import Icon, MenuItem, Menu
from PIL import Image, ImageDraw
from pynput import keyboard, mouse
import logging

DEFAULT_CONFIG = {
    "recording_dir": "recordings",
    "segment_duration": 600,  # in seconds
    "max_segments": 12,
    "framerate": 30,
    "ffmpeg_path": "ffmpeg",
    "use_datetime_filenames": True,
    "inactivity_threshold": 300,
    "debounce_interval": 1,
    "capture_method": "ddagrab",  # 'ddagrab' or 'gdigrab'
}

try:
    with open("config.json", "r") as f:
        user_config = json.load(f)
except (FileNotFoundError, json.JSONDecodeError):
    user_config = {}

config = {**DEFAULT_CONFIG, **user_config}

RECORDING_DIR = Path(config["recording_dir"])
SEGMENT_DURATION = config["segment_duration"]
MAX_SEGMENTS = config["max_segments"]
FRAMERATE = config["framerate"]
FFMPEG_PATH = config["ffmpeg_path"]
USE_DATETIME_FILENAMES = config["use_datetime_filenames"]
INACTIVITY_THRESHOLD = config["inactivity_threshold"]
DEBOUNCE_INTERVAL = config["debounce_interval"]
CAPTURE_METHOD = config["capture_method"]

RECORDING_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=RECORDING_DIR / "screen_recorder.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

running = True
last_input_time = time.time()
last_event_time = 0
input_detected = threading.Event()
status_lock = threading.Lock()
recording_status = "Recording"


def update_input_time():
    global last_input_time, last_event_time
    current_time = time.time()
    if current_time - last_event_time >= DEBOUNCE_INTERVAL:
        last_input_time = current_time
        last_event_time = current_time
        input_detected.set()


def on_key_press(key):
    update_input_time()


def on_mouse_move(x, y):
    update_input_time()


def on_mouse_click(x, y, button, pressed):
    update_input_time()


keyboard_listener = keyboard.Listener(on_press=on_key_press)
mouse_listener = mouse.Listener(on_move=on_mouse_move, on_click=on_mouse_click)
keyboard_listener.start()
mouse_listener.start()


def create_icon_image():
    img = Image.new("RGB", (64, 64), "black")
    d = ImageDraw.Draw(img)
    d.rectangle([16, 16, 48, 48], fill="red")
    return img


def on_exit(icon, item):
    global running
    running = False
    keyboard_listener.stop()
    mouse_listener.stop()
    icon.stop()
    logging.info("Application exited")


def get_status(item=None):
    with status_lock:
        return f"Status: {recording_status} ({SEGMENT_DURATION * MAX_SEGMENTS / 60} min, {SEGMENT_DURATION}s/segment, {MAX_SEGMENTS} segments)"


def do_nothing():
    pass


menu = Menu(MenuItem(get_status, do_nothing), MenuItem("Quit", on_exit))
icon = Icon("ScreenRecorder", icon=create_icon_image(), menu=menu)


def record_loop():
    logging.info("Record loop started")
    try:
        while running:
            logging.info("Entering loop iteration")
            input_detected.clear()

            with status_lock:
                recording_status = "Recording"
            logging.info(f"Starting recording segment: {SEGMENT_DURATION}s")

            if USE_DATETIME_FILENAMES:
                timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            else:
                timestamp = str(int(time.time()))

            filename = RECORDING_DIR / f"rec_{timestamp}.mp4"
            if CAPTURE_METHOD == "gdigrab":
                ffmpeg_cmd = [
                    FFMPEG_PATH,
                    "-y",
                    "-f",
                    "gdigrab",
                    "-framerate",
                    str(FRAMERATE),
                    "-show_region",
                    "0",
                    "-draw_mouse",
                    "0",
                    "-i",
                    "desktop",
                    "-t",
                    str(SEGMENT_DURATION),
                    "-b:v",
                    "30M",
                    "-c:v",
                    "h264_nvenc",
                    "-preset",
                    "fast",
                    str(filename),
                ]
            else:
                ffmpeg_cmd = [
                    FFMPEG_PATH,
                    "-y",
                    "-init_hw_device",
                    "d3d11va",
                    "-filter_complex",
                    (
                        f"ddagrab=output_idx=0:framerate={FRAMERATE}:draw_mouse=0,"
                        "hwdownload,format=bgra,format=yuv420p[dd0];"
                        f"ddagrab=output_idx=1:framerate={FRAMERATE}:draw_mouse=0,"
                        "hwdownload,format=bgra,format=yuv420p[dd1];"
                        "[dd0][dd1]hstack=inputs=2,format=yuv420p,hwupload_cuda[v]"
                    ),
                    "-map",
                    "[v]",
                    "-t",
                    str(SEGMENT_DURATION),
                    "-b:v",
                    "30M",
                    "-c:v",
                    "h264_nvenc",
                    "-preset",
                    "fast",
                    str(filename),
                ]

            try:
                result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
                if result.returncode != 0:
                    logging.error(f"FFmpeg failed: {result.stderr}")
                    raise RuntimeError(f"FFmpeg error: {result.stderr}")
                elif not filename.exists() or filename.stat().st_size == 0:
                    logging.error(f"Recording failed: {filename} is missing or empty")
                    raise RuntimeError(f"File {filename} missing or empty")
                else:
                    logging.info(f"Saved segment: {filename}")
            except Exception as e:
                logging.error(f"FFmpeg execution error: {e}")
                continue

            current_time = time.time()
            if current_time - last_input_time >= INACTIVITY_THRESHOLD:
                with status_lock:
                    recording_status = "Paused (Waiting for Input)"
                logging.info(
                    f"No input for {INACTIVITY_THRESHOLD}s; pausing until new input"
                )
                all_files = sorted(RECORDING_DIR.glob("rec_*.mp4"))
                if len(all_files) > MAX_SEGMENTS:
                    for f in all_files[: len(all_files) - MAX_SEGMENTS]:
                        try:
                            f.unlink()
                            logging.info(f"Pruned old segment: {f}")
                        except Exception as e:
                            logging.error(f"Failed to prune {f}: {e}")
                input_detected.wait()
            else:
                logging.info("Input detected during segment; continuing recording")
                all_files = sorted(RECORDING_DIR.glob("rec_*.mp4"))
                if len(all_files) > MAX_SEGMENTS:
                    for f in all_files[: len(all_files) - MAX_SEGMENTS]:
                        try:
                            f.unlink()
                            logging.info(f"Pruned old segment: {f}")
                        except Exception as e:
                            logging.error(f"Failed to prune {f}: {e}")
    except Exception as e:
        logging.error(f"Record loop exception: {e}")


def run():
    threading.Thread(target=record_loop, daemon=True).start()
    icon.run()


if __name__ == "__main__":
    run()
