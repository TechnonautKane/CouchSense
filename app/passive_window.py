from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from ctypes import wintypes


def passive_window(root: tk.Tk) -> tk.Toplevel:
    window = tk.Toplevel(root)
    window.withdraw()
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    return window


def show_passive(window: tk.Toplevel) -> None:
    if sys.platform == "win32":
        user32 = ctypes.windll.user32
        user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_long)
        window.update_idletasks()
        hwnd = user32.GetAncestor(window.winfo_id(), 2)  # GA_ROOT
        extended_style = -20  # GWL_EXSTYLE
        style = user32.GetWindowLongW(hwnd, extended_style)
        user32.SetWindowLongW(hwnd, extended_style, style | 0x08000080)  # NOACTIVATE | TOOLWINDOW
    window.deiconify()
