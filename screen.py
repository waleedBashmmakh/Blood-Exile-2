"""The only contact with Windows: find the game window and copy its picture from the screen.

No handle to the game process is opened, no memory is read and nothing is injected. One thing is ever sent, and only
when the player presses Alt+C or clicks on an item the adviser works on: the game's own Ctrl+C, so that it copies the item under the mouse.
"""
import ctypes
import time
from ctypes import wintypes as W
from pathlib import Path

import numpy as np

user = ctypes.WinDLL("user32", use_last_error=True)
gdi = ctypes.WinDLL("gdi32", use_last_error=True)
dwm, kernel = ctypes.WinDLL("dwmapi"), ctypes.WinDLL("kernel32")
P = ctypes.c_void_p
for f, res, args in (
    (user.GetForegroundWindow, W.HWND, []), (user.SetForegroundWindow, W.BOOL, [W.HWND]),
    (user.GetWindowTextW, ctypes.c_int, [W.HWND, W.LPWSTR, ctypes.c_int]),
    (user.GetClassNameW, ctypes.c_int, [W.HWND, W.LPWSTR, ctypes.c_int]),
    (user.FindWindowW, W.HWND, [W.LPCWSTR, W.LPCWSTR]), (user.GetTopWindow, W.HWND, [W.HWND]), (user.GetWindow, W.HWND, [W.HWND, W.UINT]),
    (user.IsWindowVisible, W.BOOL, [W.HWND]), (user.IsIconic, W.BOOL, [W.HWND]), (user.GetWindowRect, W.BOOL, [W.HWND, ctypes.POINTER(W.RECT)]),
    (user.GetWindowLongW, W.LONG, [W.HWND, ctypes.c_int]), (user.GetWindowThreadProcessId, W.DWORD, [W.HWND, ctypes.POINTER(W.DWORD)]),
    (dwm.DwmGetWindowAttribute, W.LONG, [W.HWND, W.DWORD, P, W.DWORD]),
    (user.GetClientRect, W.BOOL, [W.HWND, ctypes.POINTER(W.RECT)]),
    (user.ClientToScreen, W.BOOL, [W.HWND, ctypes.POINTER(W.POINT)]),
    (user.GetCursorPos, W.BOOL, [ctypes.POINTER(W.POINT)]),
    (user.FindWindowW, W.HWND, [W.LPCWSTR, W.LPCWSTR]), (user.MessageBoxW, ctypes.c_int, [W.HWND, W.LPCWSTR, W.LPCWSTR, W.UINT]),
    (user.GetDC, P, [W.HWND]), (user.ReleaseDC, ctypes.c_int, [W.HWND, P]),
    (user.PrintWindow, W.BOOL, [W.HWND, P, W.UINT]),
    (user.SetWindowDisplayAffinity, W.BOOL, [W.HWND, W.DWORD]),
    (user.RegisterHotKey, W.BOOL, [W.HWND, ctypes.c_int, W.UINT, W.UINT]),
    (user.UnregisterHotKey, W.BOOL, [W.HWND, ctypes.c_int]),
    (user.GetAsyncKeyState, ctypes.c_short, [ctypes.c_int]),
    (gdi.CreateCompatibleDC, P, [P]), (gdi.DeleteDC, W.BOOL, [P]),
    (gdi.CreateDIBSection, P, [P, P, W.UINT, ctypes.POINTER(P), P, W.DWORD]),
    (gdi.SelectObject, P, [P, P]), (gdi.DeleteObject, W.BOOL, [P]),
    (gdi.BitBlt, W.BOOL, [P, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, P, ctypes.c_int, ctypes.c_int, W.DWORD]),
):
    f.restype, f.argtypes = res, args

GAME = ("Path of Exile 2", "POEWindowClass")
COVERS = .3         # a window over so much of the game hides it; a price window of another overlay is smaller


class _Header(ctypes.Structure):
    _fields_ = [("size", W.DWORD), ("w", W.LONG), ("h", W.LONG), ("planes", W.WORD), ("bits", W.WORD),
                ("comp", W.DWORD), ("image", W.DWORD), ("xp", W.LONG), ("yp", W.LONG), ("used", W.DWORD), ("imp", W.DWORD)]


def game_rect():
    """(x, y, w, h) of the game picture while the game is the active window, else None."""
    h = user.GetForegroundWindow()
    if not h:
        return None
    title, cls = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(80)
    user.GetWindowTextW(h, title, 80)
    user.GetClassNameW(h, cls, 80)
    if title.value != GAME[0] or cls.value != GAME[1]:
        return None
    r, p = W.RECT(), W.POINT(0, 0)
    if not user.GetClientRect(h, ctypes.byref(r)) or not user.ClientToScreen(h, ctypes.byref(p)):
        return None
    return (p.x, p.y, r.right, r.bottom) if r.bottom >= 600 else None


def game_open():
    """Whether the game runs, in front or not."""
    return bool(user.FindWindowW(GAME[1], GAME[0]))


class _Name(ctypes.Structure):
    _fields_ = [("pid", ctypes.c_size_t), ("length", W.USHORT), ("room", W.USHORT), ("text", ctypes.c_void_p)]


def game_folder():
    """The folder the running game was started from, or None. Windows is asked for the name that belongs to the window's
    process number; the process itself is not opened for that."""
    h, pid = user.FindWindowW(GAME[1], GAME[0]), W.DWORD()
    if not h or not user.GetWindowThreadProcessId(h, ctypes.byref(pid)):
        return None
    text = ctypes.create_unicode_buffer(2000)
    name = _Name(pid.value, 0, ctypes.sizeof(text) - 2, ctypes.addressof(text))
    if ctypes.WinDLL("ntdll").NtQuerySystemInformation(88, ctypes.byref(name), ctypes.sizeof(name), None):
        return None
    drive = ctypes.create_unicode_buffer(500)
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZAB":             # it says \Device\HarddiskVolume3 where the player says C:
        if kernel.QueryDosDeviceW(f"{letter}:", drive, 500) and text.value.lower().startswith(drive.value.lower() + "\\"):
            return Path(f"{letter}:{text.value[len(drive.value):]}").parent
    return None


def say(text):
    """A plain message of Windows, for when there is no window of ours that could say it."""
    user.MessageBoxW(None, text, "Blood Exile 2", 0x40 | 0x10000)


def ours_in_front():
    """Whether one of our own windows has the keyboard: the player types there."""
    pid = W.DWORD()
    h = user.GetForegroundWindow()
    if h:
        user.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return bool(h) and pid.value == kernel.GetCurrentProcessId()


def to_game():
    """Gives the keyboard back to the game when one of our windows has it. True: it did, and the game needs a moment."""
    game = user.FindWindowW(GAME[1], GAME[0]) if ours_in_front() else None
    return bool(game and user.SetForegroundWindow(game))


def game_seen():
    """Whether the game can still be seen although something else has the keyboard: another overlay, such as PoE Overlay II,
    or a program on the other screen. Only a window that really covers it counts, not the small ones that lie on it."""
    game = user.FindWindowW(GAME[1], GAME[0])
    if not game or not user.IsWindowVisible(game) or user.IsIconic(game):
        return False
    r, ours = W.RECT(), kernel.GetCurrentProcessId()
    user.GetWindowRect(game, ctypes.byref(r))
    room = max(1, (r.right - r.left) * (r.bottom - r.top))
    h, o, pid, cloaked = user.GetTopWindow(None), W.RECT(), W.DWORD(), W.DWORD()
    for _ in range(2000):                   # from the front to the back
        if not h or h == game:
            return bool(h)
        if user.IsWindowVisible(h) and not user.IsIconic(h) and not user.GetWindowLongW(h, -20) & 0x28:      # those that always lie on top or let clicks through are overlays
            user.GetWindowThreadProcessId(h, ctypes.byref(pid))
            dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
            user.GetWindowRect(h, ctypes.byref(o))
            wide, tall = min(r.right, o.right) - max(r.left, o.left), min(r.bottom, o.bottom) - max(r.top, o.top)
            if pid.value != ours and not cloaked.value and wide > 0 and tall > 0 and wide * tall > COVERS * room:
                return False
        h = user.GetWindow(h, 2)
    return False


def cursor():
    p = W.POINT()
    return (p.x, p.y) if user.GetCursorPos(ctypes.byref(p)) else (-1, -1)


def held(*keys):
    """Whether these keys are down right now."""
    return all(user.GetAsyncKeyState(k) & 0x8000 for k in keys)


shared = False      # our windows may be seen in a screen share
_last = (0.0, None, None)


def grab(x, y, w, h):
    """A copy of that part of the screen as an (h, w, 3) RGB array, or None."""
    global _last
    if not shared:
        return _copy(x, y, w, h)
    # our own windows are on the screen picture now, so ask Windows for the game window alone;
    # that is always the whole window, so one picture serves all looks of the same moment
    rect = game_rect()
    if not rect:
        return None
    when, where, picture = _last
    if where != rect or time.monotonic() - when > 0.15:
        picture = _copy(*rect, window=user.GetForegroundWindow())
        _last = (time.monotonic(), rect, picture)
    if picture is None:
        return None
    left, top = x - rect[0], y - rect[1]
    if left < 0 or top < 0 or left + w > rect[2] or top + h > rect[3]:
        return None
    return picture[top:top + h, left:left + w].copy()


class _Key(ctypes.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flags", W.DWORD), ("time", W.DWORD), ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    _fields_ = [("kind", W.DWORD), ("key", _Key), ("rest", ctypes.c_byte * 8)]       # as large as Windows' own INPUT


user.SendInput.restype, user.SendInput.argtypes = W.UINT, [W.UINT, ctypes.POINTER(_Input), ctypes.c_int]


def copy_item(names=False):
    """Presses Ctrl+C once, for the game in front. The keys the player holds stay as they are. names: with Alt as well, so
    that the game names every modifier."""
    presses = ((0x11, 0x1D, 0), (0x43, 0x2E, 0), (0x43, 0x2E, 2), (0x11, 0x1D, 2))        # Ctrl down, C down, C up, Ctrl up
    if names:
        presses = (presses[0], (0x12, 0x38, 0), *presses[1:3], (0x12, 0x38, 2), presses[3])
    keys = (_Input * len(presses))(*(_Input(1, _Key(vk, scan, flags, 0, 0)) for vk, scan, flags in presses))
    return user.SendInput(len(presses), keys, ctypes.sizeof(_Input)) == len(presses)


def peek(x, y, w, h):
    """That part of the screen just as the player sees it, for a quick look at a small place."""
    return _copy(round(x), round(y), round(w), round(h))


def _copy(x, y, w, h, window=None):
    dc = user.GetDC(None)
    mem = gdi.CreateCompatibleDC(dc)
    head = _Header(ctypes.sizeof(_Header), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = P()
    bmp = gdi.CreateDIBSection(mem, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
    try:
        if not bmp:
            return None
        old = gdi.SelectObject(mem, bmp)
        ok = user.PrintWindow(window, mem, 3) if window else gdi.BitBlt(mem, 0, 0, w, h, dc, x, y, 0x00CC0020)
        a = np.ctypeslib.as_array(ctypes.cast(bits, ctypes.POINTER(ctypes.c_ubyte)), (h, w, 4))[:, :, 2::-1].copy() if ok else None
        gdi.SelectObject(mem, old)
        return a
    finally:
        if bmp:
            gdi.DeleteObject(bmp)
        gdi.DeleteDC(mem)
        user.ReleaseDC(None, dc)


def hide_from_capture(hwnd):
    """Keeps our own windows out of the pictures we take, and out of every screen share,
    unless the player wants them to be seen there."""
    return bool(user.SetWindowDisplayAffinity(int(hwnd), 0 if shared else 0x11))
