"""Window management for Chrome processes launched by this application."""
import ctypes
import math
from ctypes import wintypes


def chrome_windows(pids):
    handles = []
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (enum_proc, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)

    @enum_proc
    def inspect(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            class_name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, class_name, len(class_name))
            if class_name.value == "Chrome_WidgetWin_1":
                handles.append(hwnd)
        return True

    user32.EnumWindows(inspect, 0)
    return user32, handles


def close_windows(pid):
    user32, windows = chrome_windows({pid})
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    for window in windows:
        user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE


def tile_windows(pids, left, top, width, height):
    user32, windows = chrome_windows(pids)
    if not windows:
        return 0, 0
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.MoveWindow.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.BOOL)
    columns = math.ceil(math.sqrt(len(windows)))
    rows = math.ceil(len(windows) / columns)
    moved = 0
    for index, window in enumerate(windows):
        row, column = divmod(index, columns)
        x0, x1 = width * column // columns, width * (column + 1) // columns
        y0, y1 = height * row // rows, height * (row + 1) // rows
        user32.ShowWindow(window, 9)  # SW_RESTORE
        moved += bool(user32.MoveWindow(window, left+x0, top+y0, x1-x0, y1-y0, True))
    return moved, len(windows)
