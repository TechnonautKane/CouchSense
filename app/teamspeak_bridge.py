"""Run an isolated DualSense Zen instance to expose its Bluetooth microphone.

DSZ is a separate MIT-licensed executable; see THIRD_PARTY_NOTICES.md. The USBip
driver is separately installed by the user and is not bundled with CouchSense.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
from ctypes import wintypes

VERSION = "0.4.28"
DSZ_SHA256 = "78f39ac93226317295bd9056625dc169ffbb1283a73a69c9dd799ddbe7808908"
USBIP_SHA256 = "38cad6d4432b52d5bb9409d9ad03b72fdffc4ada4cd3a48fbeca1a2752a8518a"
FOLDER = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "CouchSense" / "DualSenseZen"
EXECUTABLE = FOLDER / "dsz.exe"
INSTALLER = FOLDER / "USBip-0.9.8.1-x64.exe"


def _verify(path: Path, expected: str) -> None:
    if not path.is_file():
        raise RuntimeError(f"Required file is missing: {path}")
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise RuntimeError(f"File checksum does not match the verified release: {path}")


def driver_installed() -> bool:
    return (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "USBip" / "usbip.exe").is_file()


class TeamSpeakBridge:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def install_driver(self) -> None:
        _verify(INSTALLER, USBIP_SHA256)
        os.startfile(str(INSTALLER))  # The installer presents its own Windows elevation prompt.

    def start(self) -> None:
        if self.running():
            return
        _verify(EXECUTABLE, DSZ_SHA256)
        if not driver_installed():
            raise RuntimeError("USBip driver is not installed. Use Install USBip driver first.")
        # A private profile avoids modifying the user's own DSZ configuration.
        data = FOLDER / "dsz-data"
        profiles = data / "profiles"
        profiles.mkdir(parents=True, exist_ok=True)
        (data / "settings.json").write_text(json.dumps({
            "default_profile": "CouchSense mic", "close_to_tray": False,
            "auto_profiles": False, "auto_dualsense": False, "hidhide_control": False,
            "persistent_virtual": False, "keep_xbox_pad": False, "check_updates": False,
            "udp_enabled": False, "idle_off_minutes": 0, "quick_charge_v2": False,
        }, indent=2), encoding="utf-8")
        (profiles / "CouchSense mic.json").write_text(json.dumps({
            "name": "CouchSense mic", "microphone": {"enabled": True},
            "virtual": {"kind": "DualSense", "hide_physical": False},
        }, indent=2), encoding="utf-8")
        self.process = subprocess.Popen([str(EXECUTABLE), "--minimized"], cwd=str(FOLDER),
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def stop(self) -> None:
        if not self.running():
            self.process = None
            return
        # DSZ is configured to exit on WM_CLOSE, allowing it to detach its USB device.
        user32 = ctypes.windll.user32
        pid = self.process.pid
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user32.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
        def close_window(hwnd, _):
            window_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
            if window_pid.value == pid:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
            return True
        callback = callback_type(close_window)
        user32.EnumWindows(callback, 0)
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("The microphone bridge did not close. Quit DualSense Zen from its tray icon.") from exc
        self.process = None
