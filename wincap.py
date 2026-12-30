"""Capture the Fortnite window itself (Windows Graphics Capture), even when other windows cover it.
It cannot see a minimised window: Windows stops drawing those."""
import ctypes, threading, time
from ctypes import wintypes

from PIL import Image


def find_fortnite():
    """Handle of the visible window titled exactly 'Fortnite' (so a browser tab never matches), or None."""
    user32, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value.strip().lower() == "fortnite":
                found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return found[0] if found else None


class GameWindow:
    def __init__(self):
        from windows_capture import WindowsCapture      # Windows only; raises if it isn't there
        self._capture_class = WindowsCapture
        self.lock = threading.Lock()                    # the tracker and the clip recorder both ask for frames
        self.hwnd, self.control, self.frame, self.copied = None, None, None, 0.0

    def _start(self, hwnd):
        error = None
        for border in (False, None):                    # older Windows can't hide the capture border
            try:
                cap = self._capture_class(cursor_capture=False, draw_border=border, window_hwnd=hwnd)

                @cap.event
                def on_frame_arrived(frame, control, hwnd=hwnd):
                    now = time.time()
                    if hwnd == self.hwnd and now - self.copied >= 0.08:
                        self.frame, self.copied = frame.frame_buffer.copy(), now

                @cap.event
                def on_closed(hwnd=hwnd):
                    if hwnd == self.hwnd:
                        self.hwnd, self.frame = None, None

                self.hwnd = hwnd
                self.control = cap.start_free_threaded()
                return
            except Exception as e:
                error, self.hwnd = e, None
        raise error

    def grab(self):
        """The game's current picture, or None if it is closed or minimised."""
        hwnd = find_fortnite()
        if not hwnd or ctypes.windll.user32.IsIconic(hwnd):
            return None
        with self.lock:
            if hwnd != self.hwnd or (self.control and self.control.is_finished()):
                self.stop()
                self._start(hwnd)
                deadline = time.time() + 1
                while self.frame is None and time.time() < deadline:
                    time.sleep(0.05)
        frame = self.frame
        if frame is None:
            return None
        return Image.frombuffer("RGB", (frame.shape[1], frame.shape[0]), frame.tobytes(), "raw", "BGRX", 0, 1)

    def stop(self):
        control, self.control, self.hwnd, self.frame = self.control, None, None, None
        if control:
            try:
                control.stop()
            except Exception:
                pass
