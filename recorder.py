"""Rolling clip buffer: the last few seconds of the game, held in memory until a mission ends."""
import io, os, subprocess, threading, time
from collections import deque

import mss
from PIL import Image

MAX_BYTES = 9_500_000   # Discord webhooks reject files over about 10 MB


class Recorder:
    def __init__(self, cfg, source, log=print):
        """`source(sct)` returns the game's current picture, or None when nothing may be recorded."""
        self.cfg, self.source, self.log = cfg, source, log
        self.frames = deque()            # (time, JPEG bytes)
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.thread = None

    def start(self):
        self.stopping.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()
        if self.thread:
            self.thread.join(timeout=5)
        with self.lock:
            self.frames.clear()

    def add(self, img, now):
        w = self.cfg["clip_width"]
        if img.width > w:
            img = img.resize((w, int(img.height * w / img.width) // 2 * 2), Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=75)
        with self.lock:
            self.frames.append((now, buf.getvalue()))
            while self.frames and now - self.frames[0][0] > self.cfg["clip_seconds"]:
                self.frames.popleft()

    def snapshot(self):
        with self.lock:
            return list(self.frames)

    def _run(self):
        try:
            with (getattr(mss, "MSS", None) or mss.mss)() as sct:
                while not self.stopping.is_set():
                    began = time.time()
                    img = self.source(sct)
                    if img is not None:
                        self.add(img, began)
                    else:                                    # never keep anything from other windows
                        with self.lock:
                            self.frames.clear()
                    self.stopping.wait(max(0.01, 1 / self.cfg["clip_fps"] - (time.time() - began)))
        except Exception as e:
            self.log(f"Clip recording stopped: {e}")


def write_clip(frames, path):
    """Turn buffered frames into an MP4 small enough for Discord. Returns the path, or None."""
    if len(frames) < 2:
        return None
    import imageio_ffmpeg
    length = frames[-1][0] - frames[0][0]
    if length <= 0:
        return None
    fps = (len(frames) - 1) / length                        # the real capture rate, so playback speed is right
    kbps = min(3000, int(MAX_BYTES * 8 * 0.9 / (length + 1) / 1000))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg",
           "-framerate", f"{fps:.3f}", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
           "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{kbps}k", "-movflags", "+faststart", path]
    subprocess.run(cmd, input=b"".join(f for _, f in frames), check=True, timeout=180,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if os.path.getsize(path) > MAX_BYTES:
        os.remove(path)
        return None
    return path
