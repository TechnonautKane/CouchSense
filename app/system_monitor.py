"""Low-frequency system-wide metrics for the compact Windows overlay."""
import ctypes
import subprocess
from ctypes import wintypes


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD),
                ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong),
                ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong),
                ("avail_extended", ctypes.c_ulonglong)]


class SystemMonitor:
    def __init__(self):
        self.previous = None

    def sample(self, options):
        result = {}
        if options.get("cpu"):
            idle, kernel, user = (wintypes.FILETIME() for _ in range(3))
            if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                value = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime
                now = (value(idle), value(kernel), value(user))
                if self.previous:
                    idle_delta = now[0] - self.previous[0]
                    total = (now[1] - self.previous[1]) + (now[2] - self.previous[2])
                    if total > 0:
                        result["cpu"] = f"CPU {max(0, min(100, round(100 * (1 - idle_delta / total))))}%"
                self.previous = now
            result.setdefault("cpu", "CPU --")
        if options.get("ram"):
            memory = MemoryStatus()
            memory.length = ctypes.sizeof(memory)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
                used = (memory.total_phys - memory.avail_phys) / (1024 ** 3)
                result["ram"] = f"RAM {used:.1f}G"
            else:
                result["ram"] = "RAM --"
        if options.get("gpu") or options.get("vram"):
            try:
                output = subprocess.run(
                    ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=3, check=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                ).stdout.splitlines()[0]
                gpu, used, total = (int(x.strip()) for x in output.split(",")[:3])
                result["gpu"] = f"GPU {gpu}%"
                result["vram"] = f"VRAM {used / 1024:.1f}/{total / 1024:.0f}G"
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                result["gpu"] = "GPU --"
                result["vram"] = "VRAM --"
        return result
