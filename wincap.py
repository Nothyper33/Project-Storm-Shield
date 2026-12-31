"""Capture the Fortnite window itself (Windows Graphics Capture), even when other windows cover it.
It cannot see a minimised window: Windows stops drawing those."""
import ctypes, threading, time
from ctypes import wintypes

from PIL import Image


GAME_EXE = "fortniteclient-win64-shipping"


def _exe_name(hwnd):
    """File name of the program that owns a window, lowercased. "" if Windows won't say."""
    kernel32, pid = ctypes.windll.kernel32, wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid.value)      # "query limited information" only
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
        ok = kernel32.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, buf, ctypes.byref(size))
        return buf.value.rsplit("\\", 1)[-1].lower() if ok else ""
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(handle))


def is_game(title, window_class, exe):
    """The game's own program, or (if its name can't be read) an Unreal window titled 'Fortnite...'.
    A browser tab or a Discord channel about Fortnite never matches."""
    if exe:
        return exe.startswith(GAME_EXE)
    return window_class == "UnrealWindow" and title.strip().lower().startswith("fortnite")


_last_found = None


def find_fortnite():
    """Handle of the game window (the biggest one, if there are several), or None."""
    global _last_found
    user32, found = ctypes.windll.user32, []
    if _last_found and user32.IsWindowVisible(_last_found) and _exe_name(_last_found).startswith(GAME_EXE):
        return _last_found              # still there: no need to search again (this runs ~10 times a second)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            title, cls = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title, 256)
            user32.GetClassNameW(hwnd, cls, 256)
            if is_game(title.value, cls.value, _exe_name(hwnd)):
                rect = wintypes.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(rect))
                found.append((rect.right * rect.bottom, hwnd))
        return True

    user32.EnumWindows(each, 0)
    _last_found = max(found)[1] if found else None
    return _last_found


def is_in_front(hwnd):
    return bool(hwnd) and ctypes.windll.user32.GetForegroundWindow() == hwnd


def is_minimised(hwnd):
    return bool(ctypes.windll.user32.IsIconic(hwnd))


STALE_SECONDS = 15      # no new picture for this long: the capture is restarted


class GameWindow:
    def __init__(self):
        from windows_capture import WindowsCapture      # Windows only; raises if it isn't there
        self._capture_class = WindowsCapture
        self.lock = threading.Lock()                    # the tracker and the clip recorder both ask for frames
        self.hwnd, self.control, self.frame, self.copied = None, None, None, 0.0
        self.started, self.problem = 0.0, ""            # problem: why the last grab() gave nothing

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

    def grab(self, hwnd):
        """The game window's current picture, or None (self.problem then says why)."""
        if not hwnd:
            self.problem = "the Fortnite window wasn't found"
            return None
        if is_minimised(hwnd):
            self.problem = "Fortnite is minimised (use windowed borderless, and Alt+Tab instead of minimising)"
            return None
        with self.lock:
            now = time.time()
            stale = self.control and now - max(self.copied, self.started) > STALE_SECONDS
            if hwnd != self.hwnd or stale or (self.control and self.control.is_finished()):
                self.stop()
                try:
                    self._start(hwnd)
                except Exception as e:
                    self.problem = f"window capture failed to start: {e}"
                    return None
                self.started = time.time()
                deadline = self.started + 2
                while self.frame is None and time.time() < deadline:
                    time.sleep(0.05)
            frame = self.frame
        if frame is None:
            self.problem = "window capture is not delivering pictures"
            return None
        self.problem = ""
        return Image.frombuffer("RGB", (frame.shape[1], frame.shape[0]), frame.tobytes(), "raw", "BGRX", 0, 1)

    def stop(self):
        control, self.control, self.hwnd, self.frame = self.control, None, None, None
        if control:
            try:
                control.stop()
            except Exception:
                pass
