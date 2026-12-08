from __future__ import annotations

import time
import tkinter as tk
from queue import Empty, SimpleQueue
from pathlib import Path
from threading import Thread
from tkinter import ttk
from PIL import Image, ImageDraw, ImageTk

from .config import ConfigLoader
from .dictation import Dictation, microphone_choices, microphone_label
from .local_text import process
from .nllb import translate_with_status


class VoiceWidget:
    DOT_SIZE = 52
    BAR_WIDTH = 84
    TRANSPARENT = "#ff00ff"

    def __init__(self, config_path: Path, *, parent=None, show_menu=None, on_close=None,
                 controller_enabled=None, set_controller_enabled=None, save_microphone=None, can_record=None,
                 teamspeak_mute=None):
        self.config_path = config_path
        self.show_menu = show_menu
        self.on_close = on_close
        self.save_microphone = save_microphone
        self.can_record = can_record
        config, _ = ConfigLoader(config_path).load()
        self.voice_config = config["dictation"]
        self.dictation = Dictation(self.voice_config["hotwords"], self.voice_config["microphone"], self.voice_config["whisper_device"])
        self.dictation.teamspeak_mute = teamspeak_mute
        self.root = tk.Toplevel(parent) if parent is not None else tk.Tk()
        self.root.title("CouchSense Voice")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", self.TRANSPARENT)
        self.root.configure(bg=self.TRANSPARENT)
        self.root.geometry(f"{self.BAR_WIDTH}x{self.DOT_SIZE}+{max(0, self.root.winfo_screenwidth() - self.BAR_WIDTH - 30)}+80")
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.dot = tk.Canvas(self.root, width=self.BAR_WIDTH, height=self.DOT_SIZE,
                             bg=self.TRANSPARENT, highlightthickness=0, cursor="hand2")
        self.dot.pack(fill="both", expand=True)
        self.dot.bind("<ButtonPress-1>", self._dot_down)
        self.dot.bind("<B1-Motion>", self._dot_move)
        self.dot.bind("<ButtonRelease-1>", self._dot_up)
        self.dot.bind("<Button-3>", self._menu)

        self.menu = tk.Menu(self.root, tearoff=False)
        self.menu.add_command(label="Show transcript", command=self.show_transcript)
        if self.show_menu is not None:
            self.menu.add_command(label="Open DualSense menu", command=self.show_menu)
        if controller_enabled is not None:
            self.menu.add_checkbutton(label="Enable CouchSense controller controls", variable=controller_enabled,
                                      command=set_controller_enabled)
        self.mic_menu = tk.Menu(self.menu, tearoff=False)
        self.menu.add_cascade(label="Microphone", menu=self.mic_menu)
        self.menu.add_command(label="Close", command=self.close)

        self.panel = tk.Frame(self.root, bg="#1d2532", padx=12, pady=10)
        heading = tk.Frame(self.panel, bg="#1d2532")
        heading.pack(fill="x")
        self.title = tk.Label(heading, text="COUCHSENSE VOICE", bg="#1d2532", fg="#e4eaf2",
                              font=("Segoe UI", 9, "bold"), cursor="fleur")
        self.title.pack(side="left")
        tk.Button(heading, text="×", command=self.close, bg="#1d2532", fg="#e4eaf2",
                  relief="flat", borderwidth=0, font=("Segoe UI", 14), padx=4).pack(side="right")
        if self.show_menu is not None:
            tk.Button(heading, text="Menu", command=self.show_menu, bg="#1d2532", fg="#e4eaf2",
                      relief="flat", borderwidth=0, padx=8).pack(side="right")
        for widget in (heading, self.title):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)

        self.status = tk.StringVar(value="Click the dot to speak")
        tk.Label(self.panel, textvariable=self.status, bg="#1d2532", fg="#ffffff",
                 font=("Segoe UI", 10), anchor="w").pack(fill="x", pady=(4, 6))
        self.text = tk.Text(self.panel, height=5, width=30, wrap="word", font=("Segoe UI", 10),
                            bg="#f4f6f9", fg="#1d2532", relief="flat", padx=8, pady=7)
        self.text.pack(fill="both", expand=True)
        self.text.bind("<<Modified>>", self._text_changed)
        actions = tk.Frame(self.panel, bg="#1d2532")
        actions.pack(fill="x", pady=(8, 0))
        self.copy = ttk.Button(actions, text="Copy", command=self.copy_text, state="disabled")
        self.copy.pack(side="left")
        self.redo = ttk.Button(actions, text="Redo", command=self.toggle_recording)
        self.redo.pack(side="left", padx=6)
        self.add = ttk.Button(actions, text="Add speech", command=self.append_recording)
        self.add.pack(side="left")
        ttk.Button(actions, text="Collapse", command=self.collapse).pack(side="right")
        ai = tk.Frame(self.panel, bg="#1d2532")
        ai.pack(fill="x", pady=(6, 0))
        self.proofread = ttk.Button(ai, text="Proofread", command=lambda: self._process("proofread"))
        self.proofread.pack(side="left")
        self.german = ttk.Button(ai, text="German", command=lambda: self._process("German"))
        self.german.pack(side="left", padx=4)
        self.luxembourgish = ttk.Button(ai, text="Lëtzebuergesch", command=lambda: self._process("Luxembourgish"))
        self.luxembourgish.pack(side="left")
        self.original_button = ttk.Button(self.panel, text="Show original", command=self._restore_original)
        self.original_button.pack(anchor="w", pady=(4, 0))
        variants = tk.Frame(self.panel, bg="#1d2532")
        variants.pack(fill="x", pady=(4, 0))
        self.informal_button = ttk.Button(variants, text="Informal · du", command=lambda: self._show_variant("informal"))
        self.informal_button.pack(side="left")
        self.formal_button = ttk.Button(variants, text="Formal · Dir", command=lambda: self._show_variant("formal"))
        self.formal_button.pack(side="left", padx=6)
        self.mic_status = tk.StringVar(value="Microphone: " + microphone_label(self.voice_config["microphone"]))
        tk.Label(self.panel, textvariable=self.mic_status, bg="#1d2532", fg="#c4cedb",
                 font=("Segoe UI", 9), anchor="w", wraplength=380).pack(fill="x", pady=(6, 0))
        self.mic_selection = tk.StringVar(value=microphone_label(self.voice_config["microphone"]))
        self.mic_combo = ttk.Combobox(self.panel, textvariable=self.mic_selection, state="readonly",
                                      postcommand=self._refresh_microphones)
        self.mic_combo.pack(fill="x", pady=(3, 0))
        self.mic_combo.bind("<<ComboboxSelected>>", self._choose_microphone)
        self._refresh_microphones()

        self.transcript = ""
        self.original = ""
        self.variants = {}
        self.append_base: str | None = None
        self.changing_text = False
        self.ai_busy = False
        self.ai_results = SimpleQueue()
        self.expanded = False
        self.drag_origin = (0, 0)
        self.press_at = (0, 0)
        self.dragged = False
        self._draw_dot("idle")
        self._set_ai_state()
        self.root.after(100, self._poll)

    def _draw_dot(self, state: str) -> None:
        self.dot.delete("all")
        scale = 4
        image = Image.new("RGB", (self.DOT_SIZE * scale, self.DOT_SIZE * scale), self.TRANSPARENT)
        draw = ImageDraw.Draw(image)

        def box(*values):
            return tuple(round(value * scale) for value in values)

        colors = {"idle": "#db5359", "recording": "#bb2636", "working": "#b66d4c"}
        draw.ellipse(box(2, 2, 50, 50), fill="#581e2b")
        draw.ellipse(box(3.5, 3.5, 48.5, 48.5), fill=colors[state], outline="#ffbbc0", width=scale)
        draw.arc(box(6, 6, 46, 46), 205, 330, fill="#f79091", width=scale)
        if state == "recording":
            draw.rounded_rectangle(box(20, 20, 32, 32), radius=2 * scale, fill="#fff8f6")
        elif state == "working":
            for x in (18, 26, 34):
                draw.ellipse(box(x - 2, 24, x + 2, 28), fill="#fff8f6")
        else:
            draw.rounded_rectangle(box(22, 13, 30, 29), radius=4 * scale, fill="#fff8f6")
            draw.arc(box(17, 19, 35, 34), 0, 180, fill="#fff8f6", width=2 * scale)
            draw.line(box(26, 33, 26, 38), fill="#fff8f6", width=2 * scale)
            draw.line(box(21, 38, 31, 38), fill="#fff8f6", width=2 * scale)
        image = image.resize((self.DOT_SIZE, self.DOT_SIZE), Image.Resampling.LANCZOS)
        self.dot_image = ImageTk.PhotoImage(image, master=self.root)
        self.dot.create_image(0, 0, image=self.dot_image, anchor="nw")
        if self.show_menu is not None:
            self.dot.create_oval(56, 14, 81, 39, fill="#334358", outline="#b7c9da", width=2)
            self.dot.create_text(68.5, 26.5, text="☰", fill="white", font=("Segoe UI", 10, "bold"))

    def _dot_down(self, event) -> None:
        if self.show_menu is not None and event.x >= 54:
            self.menu_pressed = True
            return
        self.menu_pressed = False
        self._drag_start(event)
        self.press_at = (event.x_root, event.y_root)
        self.dragged = False

    def _dot_move(self, event) -> None:
        if self.menu_pressed:
            return
        if abs(event.x_root - self.press_at[0]) + abs(event.y_root - self.press_at[1]) > 4:
            self.dragged = True
        if self.dragged:
            self._drag_move(event)

    def _dot_up(self, event) -> None:
        if self.menu_pressed:
            self.menu_pressed = False
            if event.x >= 54:
                self.show_menu()
            return
        if not self.dragged:
            self.toggle_recording()

    def _drag_start(self, event) -> None:
        self.drag_origin = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event) -> None:
        x = max(0, min(event.x_root - self.drag_origin[0], self.root.winfo_screenwidth() - self.root.winfo_width()))
        y = max(0, min(event.y_root - self.drag_origin[1], self.root.winfo_screenheight() - self.root.winfo_height()))
        self.root.geometry(f"+{x}+{y}")

    def _menu(self, event) -> None:
        self.menu.entryconfigure(0, state="normal" if self.transcript else "disabled")
        self._refresh_microphones()
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def _refresh_microphones(self) -> None:
        config, _ = ConfigLoader(self.config_path).load()
        current = config["dictation"]["microphone"]
        self.mic_options = {microphone_label(value): value for value in microphone_choices()}
        self.mic_options.setdefault(microphone_label(current), current)
        self.mic_combo.configure(values=tuple(self.mic_options))
        self.mic_selection.set(microphone_label(current))
        self.mic_menu.delete(0, "end")
        active = ("Recording from: " + self.dictation.microphone_name if self.dictation.recording
                  else "Selected: " + microphone_label(current))
        self.mic_menu.add_command(label=active, state="disabled")
        self.mic_menu.add_separator()
        for label, value in self.mic_options.items():
            self.mic_menu.add_command(label=label, command=lambda choice=value: self._set_microphone(choice))
        if not self.dictation.recording:
            self.mic_status.set("Microphone: " + microphone_label(current))

    def _choose_microphone(self, _event=None) -> None:
        value = self.mic_options.get(self.mic_selection.get())
        if value is not None:
            self._set_microphone(value)

    def _set_microphone(self, value: str) -> None:
        if self.dictation.recording or self.dictation.working:
            self.status.set("Wait until recording and transcription finish before changing microphones.")
            self._refresh_microphones()
            return
        if self.save_microphone is not None:
            if not self.save_microphone(value):
                self.status.set("Could not save microphone selection.")
                self._refresh_microphones()
                return
        else:
            loader = ConfigLoader(self.config_path)
            config, _ = loader.load()
            config["dictation"]["microphone"] = value
            try:
                loader.save(config)
            except OSError as exc:
                self.status.set(f"Could not save microphone: {exc}")
                return
        self.voice_config["microphone"] = value
        self.dictation.microphone = value
        self._refresh_microphones()
        self.status.set("Microphone selected for the next recording")

    def toggle_recording(self) -> None:
        self._record(append=False)

    def append_recording(self) -> None:
        self._record(append=True)

    def _record(self, *, append: bool) -> None:
        if self.dictation.working or self.ai_busy:
            return
        if self.dictation.recording:
            self._stop()
            return
        if self.can_record is not None and not self.can_record():
            self.status.set("Wait for controller dictation to finish.")
            self._expand()
            return
        config, _ = ConfigLoader(self.config_path).load()
        self.voice_config = config["dictation"]
        self.dictation.microphone = self.voice_config["microphone"]
        device = self.voice_config["whisper_device"]
        if self.dictation.device != device:
            self.dictation.model = None
            self.dictation.backend = None
            self.dictation.device = device
        self.dictation.hotwords = self.voice_config["hotwords"]
        try:
            self.dictation.start()
        except Exception as exc:
            self.status.set(f"Microphone unavailable: {exc}")
            self._expand()
            return
        self.append_base = self._current_text() if append else None
        self.status.set("Recording · click the dot to stop")
        self.mic_status.set("Recording from: " + self.dictation.microphone_name)
        self.collapse()
        self._draw_dot("recording")

    def _stop(self) -> None:
        try:
            submitted = self.dictation.stop()
        except Exception as exc:
            self.status.set("Recording failed")
            if not self._current_text():
                self._show_text(str(exc))
            submitted = False
        else:
            self.status.set("Transcribing…" if submitted else "Recording too short")
            self.mic_status.set("Last recorded from: " + self.dictation.microphone_name)
            if not submitted and not self._current_text():
                self._show_text("Hold the recording for longer and try again.")
        if submitted:
            self._draw_dot("working")
        else:
            self._draw_dot("idle")
            self._expand()

    def _poll(self) -> None:
        if self.dictation.recording and time.monotonic() - self.dictation.started_at >= self.dictation.MAX_SECONDS:
            self._stop()
        result = self.dictation.poll()
        if result is not None:
            kind, text = result
            if kind == "text" and text:
                base = self.append_base or ""
                separator = " " if base and not base[-1].isspace() and not text[0].isspace() else ""
                self.transcript = base + separator + text
                self.original = self.transcript
                self.variants = {}
                self._show_text(self.transcript)
                self.status.set("Ready to edit or copy")
            else:
                self.status.set("No speech detected. Try again." if kind == "text" else f"Transcription failed: {text}")
            self.append_base = None
            self.copy.configure(state="normal" if self.transcript else "disabled")
            self._set_ai_state()
            self._draw_dot("idle")
            self._expand()
        try:
            kind, value, label = self.ai_results.get_nowait()
        except Empty:
            pass
        else:
            self.ai_busy = False
            self.text.configure(state="normal")
            if kind == "variants":
                self.variants = value
                self._set_ai_state()
                self._show_variant("informal")
            elif kind == "text":
                self.transcript = value
                self._show_text(value)
                self.status.set(label)
                self._set_ai_state()
            else:
                self._set_ai_state()
                self.status.set(f"AI error: {value}")
                self._show_text(self.transcript)
                self.copy.configure(state="normal" if self.transcript else "disabled")
        self.root.after(100, self._poll)

    def _process(self, action: str) -> None:
        source = self._current_text()
        if self.ai_busy or not source.strip():
            return
        self.voice_config = ConfigLoader(self.config_path).load()[0]["dictation"]
        self.ai_busy = True
        self.status.set("Translating both versions…" if action == "Luxembourgish" else "Processing locally with Qwen…")
        self._set_ai_state()
        self.text.configure(state="disabled")
        def work():
            try:
                if action == "Luxembourgish":
                    options = {}
                    for style in ("informal", "formal"):
                        german = process(source, "German " + style, self.voice_config)
                        options[style] = translate_with_status(german, source_language="deu_Latn", style=style)
                    self.ai_results.put(("variants", options, ""))
                else:
                    result = process(source, action, self.voice_config)
                    label = action.title() + " · ready to copy"
                    self.ai_results.put(("text", result, label))
            except Exception as exc:
                self.ai_results.put(("error", str(exc), action))
        Thread(target=work, daemon=True).start()

    def _set_ai_state(self) -> None:
        state = "disabled" if self.ai_busy or not self.transcript.strip() else "normal"
        for button in (self.proofread, self.german, self.luxembourgish):
            button.configure(state=state)
        self.original_button.configure(state="normal" if self.original and not self.ai_busy else "disabled")
        for button in (self.informal_button, self.formal_button):
            button.configure(state="normal" if self.variants and not self.ai_busy else "disabled")
        self.redo.configure(state="disabled" if self.ai_busy else "normal")
        self.add.configure(state="disabled" if self.ai_busy or not self.transcript.strip() else "normal")
        self.copy.configure(state="disabled" if self.ai_busy or not self.transcript else "normal")

    def _restore_original(self) -> None:
        self.transcript = self.original
        self._show_text(self.original)
        self._set_ai_state()
        self.status.set("Original transcript")

    def _show_variant(self, style: str) -> None:
        if style not in self.variants or self.ai_busy:
            return
        self.transcript, uncertain = self.variants[style]
        self._show_text(self.transcript)
        self._set_ai_state()
        self.status.set(f"{style.title()} · check address" if uncertain else f"{style.title()} · review translation")

    def _show_text(self, text: str) -> None:
        self.changing_text = True
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.edit_modified(False)
        self.changing_text = False

    def _current_text(self) -> str:
        return self.text.get("1.0", "end-1c")

    def _text_changed(self, _event=None) -> None:
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if self.changing_text:
            return
        self.transcript = self._current_text()
        self.variants = {}
        self._set_ai_state()

    def show_transcript(self) -> None:
        if self.transcript and not self.dictation.recording and not self.dictation.working:
            self._expand()

    def copy_text(self) -> None:
        self.transcript = self._current_text()
        if not self.transcript:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.transcript)
            self.root.update()
        except tk.TclError as exc:
            self.status.set("Could not copy")
            self._show_text(str(exc))
            return
        self.status.set("Copied to clipboard")

    def _expand(self) -> None:
        if self.expanded:
            return
        self.expanded = True
        self.dot.pack_forget()
        self.panel.pack(fill="both", expand=True)
        self.root.geometry("410x410")
        self.root.update_idletasks()
        x = min(self.root.winfo_x(), max(0, self.root.winfo_screenwidth() - self.root.winfo_width()))
        y = min(self.root.winfo_y(), max(0, self.root.winfo_screenheight() - self.root.winfo_height()))
        self.root.geometry(f"+{x}+{y}")

    def collapse(self) -> None:
        self.panel.pack_forget()
        self.expanded = False
        self.root.geometry(f"{self.BAR_WIDTH}x{self.DOT_SIZE}")
        self.dot.pack(fill="both", expand=True)

    def close(self) -> None:
        if self.dictation.recording:
            try:
                self.dictation.stop(discard=True)
            except Exception:
                pass
        self.root.destroy()
        if self.on_close is not None:
            self.on_close()

    def run(self) -> None:
        self.root.mainloop()
