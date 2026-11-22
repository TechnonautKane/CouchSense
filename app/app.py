from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path

from .bindings import ACTION_NAMES, CONTEXTS, DIGIT_INPUTS, binding_label, default_bindings
from .config import ConfigLoader
from .dictation import Dictation, MICROPHONE_CHOICES
from .input_manager import InputManager, InputSnapshot
from .keyboard_injector import KeyboardInjector
from .mouse_controller import MouseController
from .overlay import OverlayUI
from .passive_window import passive_window, show_passive
from .predictive import PredictiveInput
from .settings import SettingsWindow
from .state import AppState
from .t9 import T9InputHandler
from .transcript_preview import TranscriptPreview


MOVE = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
T9_ACTIONS = ("space_button", "enter_button", "backspace_button", "commit_button")


class DesktopControllerApp:
    def __init__(self, config_path: Path):
        self.config_loader = ConfigLoader(config_path)
        self.config_loader.ensure_sample_exists()
        self.config, warnings = self.config_loader.load()
        self.state = AppState(keyboard_mode=self.config["overlay"]["start_mode"])
        self.input_mgr = InputManager(self.config)
        self.mouse = MouseController(self.config)
        self.injector = KeyboardInjector(self._preview_key)
        self.t9 = T9InputHandler(self.config, self.injector)
        self.predictive = PredictiveInput(self.config["t9"]["layout"])
        voice_config = self.config["dictation"]
        self.dictation = Dictation(voice_config["hotwords"], voice_config["microphone"])
        self.typed_text = ""
        self.transcript = ""
        self.transcript_pending = False
        self.recording_origin: str | None = None
        self.bluetooth_held: set[str] | None = None
        self.sdl_resume_at = 0.0
        self.voice_message = "Record something to see a transcript."

        self.root = tk.Tk()
        self.root.geometry("665x655")
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
        self.overlay = OverlayUI(self.root, self.config)
        self.voice_preview = TranscriptPreview(
            self.root, self._redo_dictation, self._paste_transcript, self._dismiss_preview,
        )
        self.settings = SettingsWindow(
            self.root, self.config["mouse"], self._begin_capture, self._save_binding, self._cancel_capture,
            self._save_pointer, voice_config, self._save_hotwords, self._save_microphone, self._show_preview,
        )
        if warnings:
            self.settings.capture.set(" ".join(warnings))

        self.toast = passive_window(self.root)
        self.toast.geometry(f"350x65+{max(0, self.root.winfo_screenwidth() - 380)}+36")
        self.toast_label = tk.Label(
            self.toast, bg="#171d2b", fg="white", font=("Segoe UI", 11, "bold"),
            padx=16, wraplength=320, justify="left",
        )
        self.toast_label.pack(expand=True, fill="both")
        self.toast_timer: str | None = None

        self.poll_ms = max(4, int(1000 / self.config["input"]["poll_hz"]))
        self.dpad_repeat: dict[str, float] = {}
        self.device = (None, False, False)
        self.capture_action: str | None = None
        self.wait_for_release = False
        self._refresh_bindings()
        self._show_voice_hardware()

    def run(self) -> None:
        self.root.after(self.poll_ms, self._tick)
        self.root.mainloop()

    def _tick(self) -> None:
        self.root.after(self.poll_ms, self._tick)
        now = time.monotonic()
        snapshot = self.input_mgr.poll()
        self._poll_transcript()
        stream = self.dictation.bluetooth_stream
        if stream is not None:
            self._handle_bluetooth_recording(stream, now)
            return
        if now < self.sdl_resume_at:
            return

        device = (snapshot.name, snapshot.mapped, snapshot.hat)
        if device != self.device:
            self.device = device
            self.settings.device.set(f"Connected · {snapshot.name}" if snapshot.name else "Waiting for controller…")
            self.dpad_repeat.clear()
            self.wait_for_release = True
            self._refresh_bindings()

        self._show_control_mode()
        if self.dictation.recording and now - self.dictation.started_at >= self.dictation.MAX_SECONDS:
            self._stop_dictation()
        if not snapshot.name:
            self.mouse.set_drag(False)
            if self.recording_origin == "controller":
                self._stop_dictation(discard=True)
            return
        if self.wait_for_release:
            self.wait_for_release = bool(snapshot.held)
            return
        if self.capture_action:
            self._capture(snapshot)
            return

        if self.bindings.get("toggle") in snapshot.down:
            if self.state.overlay_open:
                self._close_overlay()
            else:
                self._open_overlay()
            return
        if self.state.overlay_open:
            self._handle_overlay(snapshot, now)
        else:
            self._handle_desktop(snapshot, now)

    def _handle_bluetooth_recording(self, stream, now: float) -> None:
        # SDL 2 can treat Bluetooth Opus packets as button reports for the same device.
        # Read verified state packets directly until the microphone stream has stopped.
        state = stream.state
        if stream.error is not None or now - (state[0] if state else self.dictation.started_at) > 1:
            self._stop_dictation(discard=True)
            self._voice_status("Lost DualSense input during recording.", duration=4000)
            return
        if now - self.dictation.started_at >= self.dictation.MAX_SECONDS:
            self._stop_dictation()
            return
        if state is None:
            return
        _, axes, held = state
        previous = self.bluetooth_held if self.bluetooth_held is not None else held
        self.bluetooth_held = held
        self._handle_desktop(InputSnapshot(axes=axes, down=held - previous, held=held), now)

    def _handle_desktop(self, snapshot: InputSnapshot, now: float) -> None:
        down, held = snapshot.down, snapshot.held
        dictate = self.bindings.get("dictate")
        if dictate in down:
            self._start_dictation("controller")
        if self.recording_origin == "controller" and dictate not in held:
            self._stop_dictation()
        if self.bindings.get("voice_preview") in down:
            if self.voice_preview.visible():
                self._dismiss_preview()
            else:
                self._show_preview()

        if self.bindings.get("paste") in down:
            if self.dictation.recording or self.dictation.working:
                self._voice_status("Wait for the transcript before pasting.")
            elif self.transcript_pending or self.voice_preview.visible():
                self._paste_transcript()
            else:
                self.injector.paste()

        left = (snapshot.axes.get("left_x", 0.0), snapshot.axes.get("left_y", 0.0))
        right = (snapshot.axes.get("right_x", 0.0), snapshot.axes.get("right_y", 0.0))
        if self.bindings.get("scroll_mode") in held:
            self.mouse.scroll_from_stick(left)
        else:
            self.mouse.move_from_sticks(left, right)
        for button in ("left", "right", "middle"):
            if self.bindings.get(f"{button}_click") in down:
                self.mouse.click(button)
        self.mouse.set_drag(self.bindings.get("drag_hold") in held)
        if self.bindings.get("backspace_button") in down:
            self.injector.tap_key("BACKSPACE")

    def _handle_overlay(self, snapshot: InputSnapshot, now: float) -> None:
        if self.bindings.get("close") in snapshot.down:
            self._close_overlay()
            return
        if self.bindings.get("mode") in snapshot.down:
            self.t9.commit()
            cycle = self.config["keyboard"]["mode_switch_cycle"]
            position = cycle.index(self.state.keyboard_mode) if self.state.keyboard_mode in cycle else -1
            self.state.set_mode(cycle[(position + 1) % len(cycle)])
            self.overlay.set_mode(self.state.keyboard_mode)
            self.t9.reset()
            self.predictive.reset()
            self.overlay.set_typed_text(self.typed_text)
            self.overlay.set_t9_preview("")
            self.dpad_repeat.clear()
            return

        if self.state.keyboard_mode != "full":
            self._handle_phone(snapshot)
            return

        overlay_cfg = self.config["overlay"]
        for direction, (dx, dy) in MOVE.items():
            if self.bindings.get(direction) not in snapshot.held:
                self.dpad_repeat.pop(direction, None)
            elif now >= self.dpad_repeat.get(direction, 0):
                delay = "dpad_repeat_ms" if direction in self.dpad_repeat else "dpad_repeat_initial_ms"
                self.overlay.move_selection(dx, dy)
                self.dpad_repeat[direction] = now + overlay_cfg[delay] / 1000

        if self.bindings.get("backspace_button") in snapshot.down:
            self.injector.tap_key("BACKSPACE")
        elif self.bindings.get("confirm") in snapshot.down:
            key = self.overlay.selected_key()
            symbols = self.config["keyboard"]["symbol_map"]
            if key in KeyboardInjector.KEY_MAP:
                self.injector.tap_key(key)
            elif key in symbols or len(key) == 1:
                self.injector.type_text(symbols.get(key, key))

    def _handle_phone(self, snapshot: InputSnapshot) -> None:
        self.t9.update()
        predictive_mode = self.state.keyboard_mode == "predict"
        for digit in DIGIT_INPUTS:
            if self.bindings.get(f"digit_{digit}") not in snapshot.down:
                continue
            self.overlay.highlight_digit(digit)
            if not predictive_mode:
                self.t9.select_group(digit)
            elif digit == "1":
                if self._accept_prediction():
                    self.t9.select_group(digit)
            else:
                self.t9.commit()
                self.t9.reset()
                self.predictive.add(digit)

        for action in T9_ACTIONS:
            if self.bindings.get(action) not in snapshot.down:
                continue
            if predictive_mode and self.predictive.digits:
                if action == "backspace_button":
                    self.predictive.delete()
                elif action == "commit_button":
                    self.predictive.next()
                elif self._accept_prediction():
                    self.t9.handle_action(action)
            else:
                self.t9.handle_action(action)

        preview = self.t9.preview()
        pending = preview.chars[preview.index] if preview.group else ""
        if predictive_mode and self.predictive.digits:
            selected = self.predictive.current()
            choices = self.predictive.choices()
            text = "  ·  ".join(f"[{word}]" if i == self.predictive.index else word
                                for i, word in enumerate(choices))
            if not text:
                text = "No match. Delete a digit or switch to multi-tap."
            self.overlay.set_typed_text(self.typed_text + selected)
            self.overlay.set_t9_preview(f"{self.predictive.digits}   {text}")
        else:
            self.overlay.set_typed_text(self.typed_text + pending)
            self.overlay.set_t9_preview(f"Selected: {pending}" if pending else "")

    def _accept_prediction(self) -> bool:
        if not self.predictive.digits:
            return True
        word = self.predictive.current()
        if not word:
            return False
        self.predictive.reset()
        self.injector.type_text(word)
        return True

    def _preview_key(self, kind: str, value: str) -> None:
        if not self.state.overlay_open:
            return
        if kind == "text":
            self.typed_text += value
        elif value == "BACKSPACE":
            self.typed_text = self.typed_text[:-1]
        elif value in {"SPACE", "ENTER", "TAB"}:
            self.typed_text += {"SPACE": " ", "ENTER": "\n", "TAB": "\t"}[value]
        self.typed_text = self.typed_text[-1000:]
        self.overlay.set_typed_text(self.typed_text)

    def _open_overlay(self) -> None:
        self.mouse.set_drag(False)
        self._stop_dictation(discard=True)
        self.voice_preview.hide()
        self.state.set_mode(self.config["overlay"]["start_mode"])
        self.state.open_overlay()
        self.typed_text = ""
        self.overlay.set_typed_text("")
        self.overlay.set_t9_preview("")
        self.overlay.show(self.state.keyboard_mode)

    def _close_overlay(self) -> None:
        self.t9.commit()
        self.state.close_overlay()
        self.overlay.hide()
        self.dpad_repeat.clear()
        self.t9.reset()
        self.predictive.reset()
        self.wait_for_release = True

    def _refresh_bindings(self) -> None:
        name, mapped, hat = self.device
        self.defaults = default_bindings(self.config, mapped or not name, hat)
        self.bindings = self.defaults | self.config["bindings"]
        self.settings.refresh(self.bindings)
        self.overlay.set_bindings(self.bindings)
        self._refresh_preview()

    def _show_control_mode(self) -> None:
        if self.capture_action:
            text = "Remapping · Controller actions paused"
        elif not self.device[0]:
            text = "Connect a controller to use the desktop controls."
        elif self.state.overlay_open:
            text = "Keyboard open · Desktop mouse and dictation paused"
        elif self.wait_for_release:
            text = "Release held buttons to resume desktop controls."
        else:
            text = "Desktop controls active"
        if self.settings.mode.get() != text:
            self.settings.mode.set(text)

    def _begin_capture(self, action: str) -> None:
        self._close_overlay()
        self.mouse.set_drag(False)
        self._stop_dictation(discard=True)
        self.capture_action = action
        self.settings.capture.set(f"Release any held buttons, then press the input for {ACTION_NAMES[action]}.")

    def _cancel_capture(self) -> None:
        if self.capture_action:
            self.capture_action = None
            self.wait_for_release = True
            self.settings.capture.set("Remapping canceled.")

    def _capture(self, snapshot: InputSnapshot) -> None:
        for prefix in ("pad:", "hat:", "button:", "axis:"):
            candidates = sorted(token for token in snapshot.down if token.startswith(prefix))
            if len(candidates) == 1:
                self._save_binding(self.capture_action, candidates[0])
                return
            if candidates:
                self.settings.capture.set("Press one controller input at a time.")
                self.wait_for_release = True
                return

    def _save_binding(self, action: str, value: str | None, *, use_default: bool = False) -> None:
        effective = self.defaults.get(action) if use_default else value
        self.wait_for_release = True
        for context in CONTEXTS:
            if effective is None or action not in context:
                continue
            for other in ACTION_NAMES:
                if other != action and other in context and self.bindings.get(other) == effective:
                    self.settings.capture.set(
                        f"{binding_label(effective)} is assigned to {ACTION_NAMES[other]}. Choose another input or clear that action."
                    )
                    return
        overrides = self.config["bindings"].copy()
        if use_default:
            overrides.pop(action, None)
        else:
            overrides[action] = value
        updated = self.config | {"bindings": overrides}
        try:
            self.config_loader.save(updated)
        except OSError as exc:
            self.settings.capture.set(f"Could not save settings: {exc}")
            return
        self.config = updated
        self.capture_action = None
        self._refresh_bindings()
        self.settings.capture.set(f"Saved · {ACTION_NAMES[action]} → {binding_label(effective)}")

    def _save_pointer(self, speeds: dict[str, float], right_enabled: bool) -> None:
        settings = self.config["mouse"]
        mouse = settings | {
            "right_stick_enabled": right_enabled,
            **{side: settings[side] | {"sensitivity": speed} for side, speed in speeds.items()},
        }
        updated = self.config | {"mouse": mouse}
        try:
            self.config_loader.save(updated)
        except OSError as exc:
            self.settings.pointer_status.set(f"Could not save pointer settings: {exc}")
            return
        self.config = updated
        self.mouse.config = updated
        self.settings.show_pointer_binding(mouse)
        self.settings.pointer_status.set("Pointer settings saved.")

    def _start_dictation(self, origin: str) -> None:
        if self.dictation.recording or self.dictation.working:
            return
        if self.state.overlay_open or self.capture_action:
            self._voice_status("Close the keyboard or finish remapping before recording.", duration=3000)
            return
        try:
            self.dictation.start()
        except Exception as exc:
            if self.dictation.microphone == "dualsense":
                self.sdl_resume_at = time.monotonic() + 0.15
                self.wait_for_release = True
            self._voice_error("Could not open the microphone", exc)
            return
        self.recording_origin = origin
        self.bluetooth_held = None
        self.transcript = ""
        self.transcript_pending = False
        self._show_voice_hardware()
        if origin == "preview":
            self._voice_status("Recording… click Finish recording when ready.")
        else:
            self._voice_status("Recording… release to transcribe")

    def _stop_dictation(self, *, discard: bool = False) -> None:
        self.recording_origin = None
        if not self.dictation.recording:
            return
        bluetooth = self.dictation.bluetooth_stream is not None
        submitted = False
        try:
            submitted = self.dictation.stop(discard=discard)
        except Exception as exc:
            self._voice_error("Could not finish recording", exc)
            return
        finally:
            if bluetooth:
                self.sdl_resume_at = time.monotonic() + 0.15
                self.wait_for_release = True
        if submitted:
            self._voice_status("Transcribing with Whisper…")
        elif discard:
            self._voice_status("Recording canceled", duration=2400)
        else:
            self._voice_status("Recording was too short. Try again.", duration=3000)

    def _redo_dictation(self) -> None:
        if self.recording_origin == "preview":
            self._stop_dictation()
        else:
            self._start_dictation("preview")

    def _show_preview(self) -> None:
        self._hide_toast()
        self._refresh_preview()
        self.voice_preview.show()

    def _dismiss_preview(self) -> None:
        if self.recording_origin == "preview":
            self._stop_dictation(discard=True)
        self.voice_preview.hide()

    def _refresh_preview(self) -> None:
        paste = self.bindings.get("paste")
        self.voice_preview.update(
            self.transcript, self.voice_message, recording=self.dictation.recording,
            working=self.dictation.working, manual=self.recording_origin == "preview",
            paste_hint=binding_label(paste) if paste else None,
        )

    def _paste_transcript(self) -> None:
        if not self.transcript or self.dictation.recording or self.dictation.working:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.transcript)
        except tk.TclError as exc:
            self._voice_error("Could not copy the transcript", exc)
            return
        self.voice_preview.hide()
        self.injector.paste()
        self.transcript_pending = False
        self._voice_status("Paste sent", duration=2400)

    def _save_microphone(self, value: str) -> None:
        updated = self.config | {"dictation": self.config["dictation"] | {"microphone": value}}
        try:
            self.config_loader.save(updated)
        except OSError as exc:
            self.settings.microphone_status.set(f"Could not save microphone: {exc}")
            return
        self.config = updated
        self.dictation.microphone = value
        self.settings.microphone_status.set("Microphone saved for the next recording.")
        if not self.dictation.recording:
            self.dictation.microphone_name = ""
            self._show_voice_hardware()

    def _save_hotwords(self, value: str) -> None:
        value = ", ".join(term.strip() for term in value.split(",") if term.strip())
        if len(value) > 400:
            self.settings.hotwords_status.set("Use up to 400 characters.")
            return
        updated = self.config | {"dictation": self.config["dictation"] | {"hotwords": value}}
        try:
            self.config_loader.save(updated)
        except OSError as exc:
            self.settings.hotwords_status.set(f"Could not save vocabulary: {exc}")
            return
        self.config = updated
        self.dictation.hotwords = value
        self.settings.hotwords.set(value)
        self.settings.hotwords_status.set("Vocabulary saved.")

    def _show_voice_hardware(self) -> None:
        microphone = self.dictation.microphone_name or MICROPHONE_CHOICES[self.dictation.microphone]
        label = f"Microphone: {microphone}"
        if self.dictation.backend:
            label += f"  ·  Transcription: {self.dictation.backend}"
        self.settings.voice_hardware.set(label)

    def _poll_transcript(self) -> None:
        result = self.dictation.poll()
        if result is None:
            return
        self._show_voice_hardware()
        kind, text = result
        if kind == "error":
            self._voice_error("Whisper could not transcribe", text)
        elif not text:
            self._voice_status("No speech detected", duration=3500)
        else:
            self.transcript = text
            self.transcript_pending = True
            if not self.state.overlay_open:
                self._show_preview()
            self._voice_status("Ready to paste", duration=4500)

    def _voice_status(self, text: str, *, duration: int | None = None) -> None:
        self.voice_message = text
        self.settings.voice.set(text)
        self._refresh_preview()
        if self.voice_preview.visible():
            return
        self.toast_label.configure(text=text)
        if self.toast.state() == "withdrawn":
            show_passive(self.toast)
        if self.toast_timer is not None:
            self.root.after_cancel(self.toast_timer)
            self.toast_timer = None
        if duration is not None:
            self.toast_timer = self.root.after(duration, self._hide_toast)

    def _hide_toast(self) -> None:
        if self.toast_timer is not None:
            self.root.after_cancel(self.toast_timer)
            self.toast_timer = None
        self.toast.withdraw()

    def _voice_error(self, message: str, exc: object) -> None:
        self._voice_status(message, duration=4500)
        self.settings.voice.set(f"{message}. {str(exc).splitlines()[0] if str(exc) else ''}")

    def shutdown(self) -> None:
        try:
            self.dictation.stop(discard=True)
        finally:
            self.mouse.set_drag(False)
            self.input_mgr.close()
