import ctypes
from ctypes import wintypes
import queue
import time
import threading

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

ULONG_PTR = ctypes.POINTER(wintypes.ULONG)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("ki", KEYBDINPUT),
        ("mi", MOUSEINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


# Hardware Scan Codes (Set 1) for Windows SendInput - works reliably in DirectX/Unreal/Unity games
SCAN_CODES = {
    "esc": 0x01,
    "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06,
    "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A, "0": 0x0B,
    "-": 0x0C, "=": 0x0D, "backspace": 0x0E, "tab": 0x0F,
    "q": 0x10, "w": 0x11, "e": 0x12, "r": 0x13, "t": 0x14,
    "y": 0x15, "u": 0x16, "i": 0x17, "o": 0x18, "p": 0x19,
    "[": 0x1A, "]": 0x1B, "enter": 0x1C, "ctrl": 0x1D,
    "a": 0x1E, "s": 0x1F, "d": 0x20, "f": 0x21, "g": 0x22,
    "h": 0x23, "j": 0x24, "k": 0x25, "l": 0x26, ";": 0x27,
    "'": 0x28, "`": 0x29, "shift": 0x2A, "\\": 0x2B,
    "z": 0x2C, "x": 0x2D, "c": 0x2E, "v": 0x2F, "b": 0x30,
    "n": 0x31, "m": 0x32, ",": 0x33, ".": 0x34, "/": 0x35,
    "rshift": 0x36, "alt": 0x38, "space": 0x39,
    "f1": 0x3B, "f2": 0x3C, "f3": 0x3D, "f4": 0x3E,
    "f5": 0x3F, "f6": 0x40, "f7": 0x41, "f8": 0x42,
    "f9": 0x43, "f10": 0x44, "f11": 0x57, "f12": 0x58,
    "num0": 0x52, "num1": 0x4F, "num2": 0x50, "num3": 0x51,
    "num4": 0x4B, "num5": 0x4C, "num6": 0x4D, "num7": 0x47,
    "num8": 0x48, "num9": 0x49,
}

VK_CODES = {
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
}

# Virtual-Key map gửi kèm ScanCode để game nhận chuẩn cả DirectInput lẫn WM_KEYDOWN
VK_MAP = {
    "shift": 0xA0, "rshift": 0xA1, "ctrl": 0xA2, "alt": 0xA4,
    "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "backspace": 0x08,
    "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, ";": 0xBA, "'": 0xDE,
    "`": 0xC0, "\\": 0xDC, ",": 0xBC, ".": 0xBE, "/": 0xBF,
}
for _c in "0123456789":
    VK_MAP[_c] = ord(_c)
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK_MAP[_c] = ord(_c.upper())
for _n in range(10):
    VK_MAP[f"num{_n}"] = 0x60 + _n

MODIFIER_KEYS = {"shift", "ctrl", "alt", "rshift"}


def is_admin() -> bool:
    """Kiểm tra app có đang chạy với quyền Administrator không."""
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def _send_scan(scan_code: int, key_up: bool = False, vk: int = 0):
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if key_up else 0)
    inp = INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=vk,
                wScan=scan_code,
                dwFlags=flags,
                time=0,
                dwExtraInfo=None,
            )
        ),
    )
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def parse_key_combo(combo: str):
    """Tách chuỗi phím như 'shift+q' hoặc 'a' thành (modifiers, main_key)."""
    if not combo:
        return [], None
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    mods = [p for p in parts[:-1] if p in MODIFIER_KEYS]
    main_key = parts[-1] if parts else None
    if main_key in MODIFIER_KEYS and len(parts) == 1:
        return [], main_key
    return mods, main_key


# Hàng đợi tuần tự duy nhất để không bao giờ xảy ra xung đột nhả/giữ Shift giữa các nốt liên tiếp
_input_queue: queue.Queue = queue.Queue()


def _input_worker():
    while True:
        combos, hold_ms, strum_ms = _input_queue.get()
        try:
            _execute_chord_sync(combos, hold_ms, strum_ms)
        except Exception:
            pass
        finally:
            _input_queue.task_done()


_worker_thread = threading.Thread(target=_input_worker, daemon=True)
_worker_thread.start()


def _send_batch(events: list[tuple[int, int, bool]]):
    """Gửi nhiều phím cùng lúc trong 1 lần gọi Win32 SendInput (độ trễ < 0.1ms)."""
    if not events:
        return
    arr = (INPUT * len(events))()
    for i, (scan_code, _vk, key_up) in enumerate(events):
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if key_up else 0)
        arr[i] = INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=KEYBDINPUT(
                    wVk=0,
                    wScan=scan_code,
                    dwFlags=flags,
                    time=0,
                    dwExtraInfo=None,
                )
            ),
        )
    user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


def _execute_chord_sync(combos: list[str], hold_ms: float, strum_ms: float):
    groups: dict[tuple[str, ...], list[tuple[int, int]]] = {}
    for c in combos:
        mods, main_key = parse_key_combo(c)
        if not main_key or main_key not in SCAN_CODES:
            continue
        key = tuple(mods)
        groups.setdefault(key, []).append((SCAN_CODES[main_key], VK_MAP.get(main_key, 0)))

    for mods, main_pairs in groups.items():
        mod_pairs = [(SCAN_CODES[m], VK_MAP.get(m, 0)) for m in mods if m in SCAN_CODES]
        if mod_pairs:
            _send_batch([(sc, vk, False) for sc, vk in mod_pairs])
            time.sleep(0.004)

        # Nhấn đồng thời tất cả các nốt trong nhóm trong 1 batch SendInput
        _send_batch([(sc, vk, False) for sc, vk in main_pairs])
        time.sleep(max(0.016, hold_ms / 1000.0))
        _send_batch([(sc, vk, True) for sc, vk in main_pairs])

        if mod_pairs:
            time.sleep(0.003)
            _send_batch([(sc, vk, True) for sc, vk in reversed(mod_pairs)])


def tap_key_combo(combo: str, hold_ms: float = 28.0):
    """Nhấn và nhả 1 phím hoặc tổ hợp phím (ví dụ 'q', 'shift+q')."""
    _input_queue.put(([combo], hold_ms, 0.0))
    return True


def tap_chord(combos: list[str], hold_ms: float = 28.0, strum_ms: float = 4.0):
    """Đưa hợp âm vào hàng đợi tuần tự để gửi chuẩn xác, không xung đột Shift."""
    if not combos:
        return
    _input_queue.put((list(combos), hold_ms, strum_ms))


def _find_own_window() -> int:
    """Tìm HWND cửa sổ chính của tiến trình hiện tại."""
    import os
    my_pid = os.getpid()
    found = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == my_pid:
            found.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return found[0] if found else 0


def set_window_rect_and_topmost(title: str, width: int, height: int, topmost: bool) -> bool:
    """Thay đổi kích thước và trạng thái ghim cửa sổ an toàn qua Win32 SetWindowPos."""
    hwnd = _find_own_window()
    if not hwnd:
        hwnd = user32.FindWindowW(None, title)
    if not hwnd:
        return False
    try:
        dpi = 96
        if hasattr(user32, "GetDpiForWindow"):
            d = user32.GetDpiForWindow(hwnd)
            if d > 0:
                dpi = d
        scale = dpi / 96.0
        phys_w = int(width * scale)
        phys_h = int(height * scale)
        hwnd_insert = wintypes.HWND(-1 if topmost else -2)
        SWP_NOMOVE = 0x0002
        SWP_NOACTIVATE = 0x0010
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            hwnd_insert,
            0,
            0,
            phys_w,
            phys_h,
            SWP_NOMOVE | SWP_NOACTIVATE,
        )
        return True
    except Exception:
        return False


def release_all_modifiers():
    """Nhả toàn bộ phím modifier để tránh bị kẹt Shift/Ctrl khi Stop giữa chừng."""
    for mod in ("shift", "rshift", "ctrl", "alt"):
        _send_scan(SCAN_CODES[mod], key_up=True)


def _get_process_name(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    hproc = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not hproc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return buf.value.lower()
        return ""
    finally:
        kernel32.CloseHandle(hproc)


def find_game_window():
    """Tìm đúng cửa sổ game Nghịch Thủy Hàn (nshm.exe), không nhận nhầm IDE."""
    found = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        proc = _get_process_name(hwnd)
        if proc.endswith("\\nshm.exe") or title.strip().lower() in ("nghịch thủy hàn", "nghich thuy han"):
            found.append((hwnd, title))
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return found[0] if found else (None, None)


def focus_game_window() -> bool:
    """Đưa cửa sổ game Nghịch Thủy Hàn lên foreground."""
    hwnd, _title = find_game_window()
    if not hwnd:
        return False
    try:
        # SW_RESTORE = 9 nếu đang bị minimize
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        fg_hwnd = user32.GetForegroundWindow()
        if fg_hwnd == hwnd:
            return True
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None)
        cur_tid = kernel32.GetCurrentThreadId()
        if fg_tid != cur_tid:
            user32.AttachThreadInput(cur_tid, fg_tid, True)
            user32.SetForegroundWindow(hwnd)
            user32.AttachThreadInput(cur_tid, fg_tid, False)
        else:
            user32.SetForegroundWindow(hwnd)
        time.sleep(0.12)
        return True
    except Exception:
        return False


class GlobalHotkeyListener:
    """Lắng nghe phím tắt toàn cục (F9, F10) bằng GetAsyncKeyState."""

    def __init__(self, on_toggle_play, on_stop):
        self.on_toggle_play = on_toggle_play
        self.on_stop = on_stop
        self._running = False
        self._thread = None
        self._prev_f9 = False
        self._prev_f10 = False

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def _loop(self):
        while self._running:
            f9_down = bool(user32.GetAsyncKeyState(VK_CODES["f9"]) & 0x8000)
            f10_down = bool(user32.GetAsyncKeyState(VK_CODES["f10"]) & 0x8000)

            if f9_down and not self._prev_f9:
                try:
                    self.on_toggle_play()
                except Exception:
                    pass
            if f10_down and not self._prev_f10:
                try:
                    self.on_stop()
                except Exception:
                    pass

            self._prev_f9 = f9_down
            self._prev_f10 = f10_down
            time.sleep(0.035)
