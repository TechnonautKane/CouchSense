"""Compact, non-focus-stealing controller voice panel for WoW."""
import ctypes
import tkinter as tk
from tkinter import font
from queue import Empty, SimpleQueue
from threading import Thread

from .passive_window import passive_window, show_passive
from .bindings import binding_label
from .system_monitor import SystemMonitor


def wow_foreground() -> bool:
    try:
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        hwnd = user32.GetForegroundWindow()
        text = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(ctypes.c_void_p(hwnd), text, len(text))
        return "world of warcraft" in text.value.lower()
    except (AttributeError, OSError):
        return False


class GameVoiceOverlay:
    def __init__(self, root, metrics):
        self.root = root
        self.metrics = metrics.copy()
        self.monitor = SystemMonitor()
        self.metric_results = SimpleQueue()
        self.metric_running = False
        self.metric_values = {}
        self.status = "Ready"
        self.output = "proofread"
        self.channel = "party"
        self.transcript = ""
        self.scroll_index = 0
        self.scroll_delay = 0
        self.window = passive_window(root)
        self.window.title("CouchSense game voice")
        self.window.attributes("-alpha", 0.90)
        self.window.configure(bg="#181b20")
        self.window.geometry("490x58+80+80")
        frame = tk.Frame(self.window, bg="#181b20", highlightbackground="#59616c", highlightthickness=1, padx=5, pady=3)
        frame.pack(fill="both", expand=True)
        self.title = tk.Label(frame, bg="#181b20", fg="#86edac", anchor="w", font=("Segoe UI", 9, "bold"))
        self.title.pack(fill="x")
        self.message = tk.Label(frame, bg="#181b20", fg="white", anchor="w", justify="left",
                                font=("Segoe UI", 9), height=1)
        self.message.pack(fill="x")
        self.origin = None
        self.record_hint = "Create"
        self.message_font = font.Font(root=root, font=self.message.cget("font"))
        for widget in (frame, self.title, self.message):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
        self.root.after(400, self._refresh)

    def _drag_start(self, event):
        self.origin = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())

    def _drag_move(self, event):
        if self.origin:
            self.window.geometry(f"+{max(0, event.x_root - self.origin[0])}+{max(0, event.y_root - self.origin[1])}")

    def update(self, output, channel, status, text=""):
        self.status = status
        self.output = output
        self.channel = channel
        if text != self.transcript:
            self.transcript = text
            self.scroll_index = 0
            self.scroll_delay = 3
        self._paint()

    def set_metrics(self, metrics):
        self.metrics = metrics.copy()
        self.metric_values = {}
        self._paint()

    def _paint(self):
        status = self.status
        if status.startswith("Recording"):
            status = "● Recording"
        elif status.startswith("Transcribing"):
            status = "Transcribing"
        elif status.startswith("Proofreading"):
            status = "Proofreading"
        elif status.startswith("Translating"):
            status = "Translating"
        elif status.startswith("Ready"):
            status = "Ready"
        values = [self.metric_values.get(key, key.upper() + " --") for key in ("cpu", "gpu", "ram", "vram") if self.metrics.get(key)]
        destination = f"{'DE' if self.output == 'german' else 'EN'}/{self.channel.title()}"
        self.title.configure(text=" · ".join([status, destination, *values]))
        available = max(50, self.window.winfo_width() - 18)
        text = self.transcript or "Transcript will appear here"
        if self.message_font.measure(text) > available:
            text = (text + "    •    " + text)[self.scroll_index:]
        self.message.configure(text=text)

    def _refresh(self):
        try:
            self.metric_values = self.metric_results.get_nowait()
            self.metric_running = False
        except Empty:
            pass
        if self.visible():
            if self.transcript and self.message_font.measure(self.transcript) > max(50, self.window.winfo_width() - 18):
                if self.scroll_delay:
                    self.scroll_delay -= 1
                else:
                    self.scroll_index = (self.scroll_index + 1) % (len(self.transcript) + 9)
            if any(self.metrics.values()) and not self.metric_running and getattr(self, "metric_ticks", 0) <= 0:
                self.metric_running = True
                options = self.metrics.copy()
                def sample():
                    try:
                        self.metric_results.put(self.monitor.sample(options))
                    except Exception:
                        self.metric_results.put({})
                Thread(target=sample, daemon=True).start()
                self.metric_ticks = 5
            self.metric_ticks = max(0, getattr(self, "metric_ticks", 0) - 1)
            self._paint()
        self.root.after(400, self._refresh)

    def set_bindings(self, bindings):
        self.record_hint = binding_label(bindings.get("game_record"))

    def show(self):
        show_passive(self.window)

    def hide(self):
        self.window.withdraw()

    def visible(self):
        return self.window.state() != "withdrawn"
