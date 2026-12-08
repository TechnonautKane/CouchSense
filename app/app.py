from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread

from .bindings import ACTION_NAMES, CONTEXTS, DIGIT_INPUTS, GAME_VOICE_ACTIONS, binding_label, default_bindings
from .config import ConfigLoader
from .dictation import Dictation, microphone_label
from .input_manager import InputManager, InputSnapshot
from .keyboard_injector import KeyboardInjector
from .local_text import process
from .mouse_controller import MouseController
from .overlay import OverlayUI
from .passive_window import passive_window, show_passive
from .predictive import PredictiveInput
from .settings import SettingsWindow
from .state import AppState
from .t9 import T9InputHandler
from .transcript_preview import TranscriptPreview
from .voice_widget import VoiceWidget
from .teamspeak_bridge import TeamSpeakBridge
from .game_voice_overlay import GameVoiceOverlay, wow_foreground
from .teamspeak_mute import TeamSpeakMute


MOVE = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
T9_ACTIONS = ("space_button", "enter_button", "backspace_button", "commit_button")
GAME_PASTE_HOLD_SECONDS = 0.8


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
        self.dictation = Dictation(voice_config["hotwords"], voice_config["microphone"], voice_config["whisper_device"])
        self.teamspeak = TeamSpeakMute(self.config["teamspeak_mute"])
        self.dictation.teamspeak_mute = self.teamspeak
        self.ai_busy = False
        self.ai_results = SimpleQueue()
        self.typed_text = ""
        self.transcript = ""
        self.transcript_pending = False
        self.recording_origin: str | None = None
        self.bluetooth_held: set[str] | None = None
        self.sdl_resume_at = 0.0
        self.voice_bt_active = False
        self.voice_message = "Record something to see a transcript."

        self.root = tk.Tk()
        self.bridge = TeamSpeakBridge()
        self.controller_enabled = tk.BooleanVar(master=self.root, value=self.config["controller_enabled"])
        self.ts_enabled = tk.BooleanVar(master=self.root, value=self.config["teamspeak_mute"])
        self.game_voice_enabled = tk.BooleanVar(master=self.root, value=self.config["game_voice_overlay"])
        self.game_voice_output = "proofread"
        self.game_voice_channel = "party"
        self.game_voice_result = False
        self.game_record_down_at: float | None = None
        self.game_record_long_handled = False
        self.game_overlay = GameVoiceOverlay(self.root, self.config["game_voice_metrics"])
        self.voice_widget = None
        self.root.geometry("665x655")
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
        self.overlay = OverlayUI(self.root, self.config)
        self.voice_preview = TranscriptPreview(
            self.root, self._redo_dictation, self._paste_transcript, self._dismiss_preview,
        )
        self.settings = SettingsWindow(
            self.root, self.config["mouse"], self._begin_capture, self._save_binding, self._cancel_capture,
            self._save_pointer, voice_config, self._save_hotwords, self._save_microphone, self._show_preview, self._save_models,
            self.show_voice_widget, self.controller_enabled, self._set_controller_enabled,
            self._start_bridge, self._stop_bridge, self._install_bridge_driver,
            self.game_voice_enabled, self._set_game_voice_enabled,
            self.config["game_voice_metrics"], self._save_game_metrics, self._preview_game_overlay,
            self.ts_enabled, self._set_ts_enabled, self._connect_teamspeak, self._schedule_ts_binding,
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
        if not self.controller_enabled.get():
            self.settings.device.set("CouchSense controller controls are off")
            self.settings.capture.set("Controller controls are off. Enable them to remap buttons.")
        self._show_control_mode()
        if self.teamspeak.enabled:
            self.teamspeak.connect()
        self.root.after(500, self._poll_teamspeak)

    def run(self) -> None:
        self.root.after(self.poll_ms, self._tick)
        self.root.mainloop()

    def show_voice_widget(self) -> None:
        if self.voice_widget is None:
            self.voice_widget = VoiceWidget(self.config_loader.config_path, parent=self.root,
                                            show_menu=self.show_menu, on_close=self._voice_widget_closed,
                                            controller_enabled=self.controller_enabled,
                                            set_controller_enabled=self._set_controller_enabled,
                                            save_microphone=self._save_microphone,
                                            can_record=lambda: not (self.dictation.recording or self.dictation.working),
                                            teamspeak_mute=self.teamspeak)
            self.voice_widget.dictation.dualsense_external = self.bridge.running()
        else:
            self.voice_widget.root.deiconify()
            self.voice_widget.root.lift()
        self.root.withdraw()

    def show_menu(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _voice_widget_closed(self) -> None:
        self.voice_widget = None
        self.show_menu()

    def _connect_teamspeak(self) -> None:
        self.teamspeak.connect()
        self.settings.ts_status.set("Connecting; approve CouchSense in TeamSpeak Remote Apps if requested.")

    def _set_ts_enabled(self) -> None:
        value = self.ts_enabled.get()
        if self.dictation.recording or (self.voice_widget is not None and self.voice_widget.dictation.recording):
            self.ts_enabled.set(self.config["teamspeak_mute"])
            self.settings.ts_status.set("Finish recording before changing this setting.")
            return
        if value and not self.teamspeak.ready:
            self.ts_enabled.set(False)
            self.settings.ts_status.set("Connect and approve CouchSense in TeamSpeak first.")
            return
        updated = self.config | {"teamspeak_mute": value}
        try:
            self.config_loader.save(updated)
        except OSError as exc:
            self.ts_enabled.set(self.config["teamspeak_mute"])
            self.settings.ts_status.set(f"Could not save: {exc}")
            return
        self.config = updated
        self.teamspeak.enabled = value
        self.settings.ts_status.set("Automatic mute enabled; verify your TeamSpeak Push to Mute binding." if value else "Automatic mute disabled.")

    def _schedule_ts_binding(self) -> None:
        if not self.teamspeak.ready:
            self.settings.ts_status.set("Connect and approve CouchSense first.")
            return
        self.settings.ts_status.set("In TeamSpeak choose Push to Mute and start assigning the key; keep it focused.")
        self.root.after(15000, self._send_ts_binding)

    def _send_ts_binding(self) -> None:
        try:
            self.teamspeak.binding_pulse()
            self.settings.ts_status.set("Binding sent. Confirm Push to Mute in TeamSpeak and test it before enabling.")
        except RuntimeError as exc:
            self.settings.ts_status.set(str(exc))

    def _poll_teamspeak(self) -> None:
        if self.teamspeak.held and not self.teamspeak.ready:
            if self.dictation.recording:
                self._stop_dictation(discard=True)
                self._voice_status("TeamSpeak disconnected; recording stopped.")
            if self.voice_widget is not None and self.voice_widget.dictation.recording:
                try:
                    self.voice_widget.dictation.stop(discard=True)
                except RuntimeError:
                    pass
                self.voice_widget.status.set("TeamSpeak disconnected; recording stopped.")
                self.voice_widget._draw_dot("idle")
                self.voice_widget._expand()
        if not self.teamspeak.ready and not self.teamspeak.held:
            self.settings.ts_status.set(self.teamspeak.status)
        self.root.after(500, self._poll_teamspeak)

    def _install_bridge_driver(self) -> None:
        try:
            self.bridge.install_driver()
            self.settings.bridge_status.set("Follow the USBip installer and Windows administrator prompt, then start the bridge.")
        except (OSError, RuntimeError) as exc:
            self.settings.bridge_status.set(str(exc))

    def _start_bridge(self) -> None:
        if self.dictation.recording or (self.voice_widget is not None and self.voice_widget.dictation.recording):
            self.settings.bridge_status.set("Finish recording before starting the microphone bridge.")
            return
        try:
            from .dualsense_mic import bluetooth_path
            if bluetooth_path() is None:
                raise RuntimeError("Connect the DualSense controller over Bluetooth first.")
            self.bridge.start()
        except (OSError, RuntimeError) as exc:
            self.settings.bridge_status.set(str(exc))
            return
        self.dictation.dualsense_external = True
        if self.voice_widget is not None:
            self.voice_widget.dictation.dualsense_external = True
        self.settings.bridge_status.set("Starting bridge. Select Wireless Controller in TeamSpeak once it appears. "
                                        "The virtual controller may also appear in games.")
        self.root.after(2500, self._check_bridge)

    def _check_bridge(self) -> None:
        if not self.bridge.running():
            self.dictation.dualsense_external = False
            if self.voice_widget is not None:
                self.voice_widget.dictation.dualsense_external = False
            self.settings.bridge_status.set("Bridge stopped or could not start. Check the USBip driver and other DSZ instances.")
            return
        from .dictation import microphone_choices
        choices = microphone_choices()
        if any("wireless controller" in label.lower() or "dualsense" in label.lower() for label in choices.values() if label not in ("DualSense controller",)):
            self.settings.bridge_status.set("Windows microphone detected. Select Wireless Controller in TeamSpeak.")
        else:
            self.settings.bridge_status.set("Bridge is running, but the Windows microphone is not detected yet. Check DSZ and the driver.")

    def _stop_bridge(self) -> None:
        if self.dictation.recording or (self.voice_widget is not None and self.voice_widget.dictation.recording):
            self.settings.bridge_status.set("Finish recording before stopping the microphone bridge.")
            return
        try:
            self.bridge.stop()
        except RuntimeError as exc:
            self.settings.bridge_status.set(str(exc))
            return
        self.dictation.dualsense_external = False
        if self.voice_widget is not None:
            self.voice_widget.dictation.dualsense_external = False
        self.settings.bridge_status.set("Bluetooth microphone bridge is off.")

    def _set_controller_enabled(self) -> None:
        enabled = self.controller_enabled.get()
        updated = self.config | {"controller_enabled": enabled}
        try:
            self.config_loader.save(updated)
        except OSError as exc:
            self.controller_enabled.set(self.config["controller_enabled"])
            self.settings.mode.set(f"Could not save controller setting: {exc}")
            return
        self.config = updated
        if not enabled:
            if self.recording_origin == "controller":
                self._stop_dictation(discard=True)
            self.mouse.set_drag(False)
            self.capture_action = None
            if self.state.overlay_open:
                self.state.close_overlay()
                self.overlay.hide()
                self.t9.reset()
                self.predictive.reset()
            self.dpad_repeat.clear()
            self.input_mgr.suspend()
            self.device = (None, False, False)
            self.settings.device.set("CouchSense controller controls are off")
            self.settings.capture.set("Controller controls are off. Enable them to remap buttons.")
        else:
            self.wait_for_release = True
            self.settings.device.set("Waiting for controller…")
            self.settings.capture.set("Select an action to change its controller button.")
        self._show_control_mode()

    def _set_game_voice_enabled(self) -> None:
        value = self.game_voice_enabled.get()
        updated = self.config | {"game_voice_overlay": value}
        try:
            self.config_loader.save(updated)
        except OSError as exc:
            self.game_voice_enabled.set(self.config["game_voice_overlay"])
            self.settings.mode.set(f"Could not save voice overlay setting: {exc}")
            return
        self.config = updated
        if not value:
            self.game_record_down_at = None
            self.game_record_long_handled = False
            if self.recording_origin == "game":
                self._stop_dictation(discard=True)
            self.game_overlay.hide()

    def _game_overlay_update(self, status=None) -> None:
        message = self.voice_message if status is None else status
        text = self.transcript if self.game_voice_result and self.transcript else ""
        self.game_overlay.update(self.game_voice_output, self.game_voice_channel, message, text)

    def _preview_game_overlay(self) -> None:
        self._game_overlay_update("Ready · preview")
        self.game_overlay.show()

    def _save_game_metrics(self, metrics: dict) -> None:
        updated = self.config | {"game_voice_metrics": metrics}
        try:
            self.config_loader._validate(updated)
            self.config_loader.save(updated)
        except (OSError, ValueError) as exc:
            for key, value in self.config["game_voice_metrics"].items():
                self.settings.metrics_vars[key].set(value)
            self.settings.metrics_status.set(f"Could not save: {exc}")
            return
        self.config = updated
        self.game_overlay.set_metrics(metrics)
        self.settings.metrics_status.set("Saved")

    def _handle_game_voice(self, snapshot: InputSnapshot) -> bool:
        down = snapshot.down
        record = self.bindings.get("game_record")
        if not snapshot.name:
            self.game_record_down_at = None
            self.game_record_long_handled = False
            if self.recording_origin == "game":
                self._stop_dictation(discard=True)
            return self.game_overlay.visible()
        if record and record in down:
            self.game_record_down_at = time.monotonic()
            self.game_record_long_handled = False
        if self.game_record_down_at is not None:
            held = record in snapshot.held
            elapsed = time.monotonic() - self.game_record_down_at
            if held:
                if elapsed >= GAME_PASTE_HOLD_SECONDS and not self.game_record_long_handled:
                    self.game_record_long_handled = True
                    if self.dictation.recording or self.dictation.working or self.ai_busy:
                        self._game_overlay_update("Finish recording and processing before pasting")
                    else:
                        self._paste_game_voice()
                return True
            self.game_record_down_at = None
            long_handled = self.game_record_long_handled
            self.game_record_long_handled = False
            if long_handled or elapsed >= GAME_PASTE_HOLD_SECONDS:
                if not long_handled:
                    if self.dictation.recording or self.dictation.working or self.ai_busy:
                        self._game_overlay_update("Finish recording and processing before pasting")
                    else:
                        self._paste_game_voice()
                return True
            if self.recording_origin == "game":
                self._stop_dictation()
            elif not (self.dictation.recording or self.dictation.working or self.ai_busy):
                if self.state.overlay_open:
                    return False
                if not self.game_overlay.visible():
                    self._game_overlay_update("Recording starts now")
                    self.game_overlay.show()
                self.game_voice_result = True
                self.transcript_pending = False
                self._start_dictation("game")
            return True
        if not self.game_overlay.visible():
            return False
        if not (self.dictation.recording or self.dictation.working or self.ai_busy):
            if self.bindings.get("game_language") in down:
                self.game_voice_output = "german" if self.game_voice_output == "proofread" else "proofread"
                self._game_overlay_update("Language applies to the next recording")
            elif self.bindings.get("game_channel") in down:
                self.game_voice_channel = "say" if self.game_voice_channel == "party" else "party"
                self._game_overlay_update("Open the WoW chat box before pasting")
            elif self.bindings.get("game_paste") in down:
                self._paste_game_voice()
        return True

    def _paste_game_voice(self) -> None:
        if not wow_foreground() or not self.game_voice_result or not self.transcript_pending or not self.transcript:
            self._game_overlay_update("Record a message first")
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(("/p " if self.game_voice_channel == "party" else "/s ") + self.transcript)
            self.injector.paste()
        except tk.TclError as exc:
            self._game_overlay_update(f"Paste failed: {exc}")
            return
        self.transcript_pending = False
        self._game_overlay_update("Pasted · review and send in WoW")

    def _tick(self) -> None:
        self.root.after(self.poll_ms, self._tick)
        now = time.monotonic()
        self._poll_transcript()
        self._poll_ai()
        if self.dictation.recording and now - self.dictation.started_at >= self.dictation.MAX_SECONDS:
            self._stop_dictation()
        game_enabled = self.game_voice_enabled.get() and wow_foreground()
        if not game_enabled:
            self.game_record_down_at = None
            self.game_record_long_handled = False
        if not game_enabled and self.recording_origin == "game":
            self._stop_dictation(discard=True)
        if not self.controller_enabled.get() and not game_enabled and not self.capture_action:
            return
        if self.voice_widget is not None and self.voice_widget.dictation.bluetooth_stream is not None:
            self.voice_bt_active = True
            return
        if self.voice_bt_active:
            self.voice_bt_active = False
            self.wait_for_release = True
        snapshot = self.input_mgr.poll()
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

        if self.capture_action:
            if self.wait_for_release:
                self.wait_for_release = bool(snapshot.held)
            elif snapshot.name:
                self._capture(snapshot)
            return

        if game_enabled and self._handle_game_voice(snapshot):
            return
        if not self.controller_enabled.get():
            return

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
        snapshot = InputSnapshot(name=self.device[0] or "DualSense", mapped=True, axes=axes, down=held - previous, held=held)
        if self.recording_origin == "game":
            self._handle_game_voice(snapshot)
        else:
            self._handle_desktop(snapshot, now)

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

        if self.bindings.get("voice_output") in down and not self.ai_busy and not self.dictation.working:
            modes = ("original", "proofread", "german")
            voice = self.config["dictation"]
            value = modes[(modes.index(voice["output"]) + 1) % len(modes)]
            self._save_models({"output": value})
            self.settings.model_values["output"].set(value)
            self._voice_status(f"Next voice message: {value}", duration=3000)

        if self.bindings.get("paste") in down:
            if self.dictation.recording or self.dictation.working or self.ai_busy:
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
        self.game_overlay.set_bindings(self.bindings)
        self._refresh_preview()

    def _show_control_mode(self) -> None:
        if not self.controller_enabled.get():
            text = "Microphone-only mode · CouchSense controller controls off"
        elif self.capture_action:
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
        if not self.controller_enabled.get() and not (action in GAME_VOICE_ACTIONS and self.game_voice_enabled.get()):
            self.settings.capture.set("Enable controller controls before remapping buttons.")
            return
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
        if self.dictation.recording or self.dictation.working or self.ai_busy:
            return
        if self.voice_widget is not None and (self.voice_widget.dictation.recording or self.voice_widget.dictation.working):
            self._voice_status("Wait for microphone overlay recording to finish.", duration=3000)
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
        if origin != "game":
            self.game_voice_result = False
        self.bluetooth_held = None
        self.transcript = ""
        self.transcript_pending = False
        self._show_voice_hardware()
        if origin == "preview":
            self._voice_status("Recording… click Finish recording when ready.")
        elif origin == "game":
            self._voice_status(f"Recording… press {binding_label(self.bindings.get('game_record'))} again to stop")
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
            working=self.dictation.working or self.ai_busy, manual=self.recording_origin == "preview",
            paste_hint=binding_label(paste) if paste else None,
        )

    def _paste_transcript(self) -> None:
        if not self.transcript or self.dictation.recording or self.dictation.working or self.ai_busy:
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

    def _save_microphone(self, value: str) -> bool:
        if self.dictation.recording or self.dictation.working or (self.voice_widget is not None and (
            self.voice_widget.dictation.recording or self.voice_widget.dictation.working
        )):
            self.settings.microphone_status.set("Wait for the current recording and transcription to finish.")
            return False
        updated = self.config | {"dictation": self.config["dictation"] | {"microphone": value}}
        try:
            self.config_loader.save(updated)
        except OSError as exc:
            self.settings.microphone_status.set(f"Could not save microphone: {exc}")
            return False
        self.config = updated
        self.dictation.microphone = value
        self.settings.microphone_saved = value
        self.settings.microphone.set(microphone_label(value))
        self.settings._refresh_microphones()
        self.settings.microphone_status.set("Microphone saved for the next recording.")
        if not self.dictation.recording:
            self.dictation.microphone_name = ""
            self._show_voice_hardware()
        return True

    def _save_models(self, values: dict) -> None:
        if self.dictation.recording or self.dictation.working or self.ai_busy:
            self.settings.model_status.set("Wait until the current voice task finishes.")
            return
        updated = self.config | {"dictation": self.config["dictation"] | values}
        try:
            self.config_loader._validate(updated)
            self.config_loader.save(updated)
        except (OSError, ValueError) as exc:
            self.settings.model_status.set(f"Could not save: {exc}")
            return
        self.config = updated
        device = updated["dictation"]["whisper_device"]
        if self.dictation.device != device:
            self.dictation.model = None
            self.dictation.backend = None
            self.dictation.device = device
            self._show_voice_hardware()
        self.settings.model_status.set("Saved. Changes apply to the next message.")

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
        microphone = self.dictation.microphone_name or microphone_label(self.dictation.microphone)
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
            if not self.state.overlay_open and not self.game_voice_result:
                self._show_preview()
            mode = self.game_voice_output if self.game_voice_result else self.config["dictation"]["output"]
            if mode == "original":
                self._voice_status("Ready to paste", duration=4500)
            else:
                self.ai_busy = True
                settings = self.config["dictation"].copy()
                self._voice_status("Proofreading…" if mode == "proofread" else "Translating to German…")
                def work():
                    try:
                        self.ai_results.put((True, process(text, "proofread" if mode == "proofread" else "German", settings)))
                    except Exception as exc:
                        self.ai_results.put((False, str(exc)))
                Thread(target=work, daemon=True).start()

    def _poll_ai(self) -> None:
        try:
            ok, value = self.ai_results.get_nowait()
        except Empty:
            return
        self.ai_busy = False
        if ok:
            self.transcript = value
            self._voice_status("Ready to paste · review text", duration=4500)
        else:
            if self.game_voice_result:
                self.transcript_pending = False
            self._voice_status(f"Processing failed: {value}. Original retained.")

    def _voice_status(self, text: str, *, duration: int | None = None) -> None:
        self.voice_message = text
        self.settings.voice.set(text)
        self._refresh_preview()
        if self.game_overlay.visible():
            self._game_overlay_update(text)
            return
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
        detail = str(exc).splitlines()[0] if str(exc) else ""
        self._voice_status(f"{message}: {detail}" if detail else message, duration=4500)
        self.settings.voice.set(f"{message}. {str(exc).splitlines()[0] if str(exc) else ''}")

    def shutdown(self) -> None:
        try:
            self.dictation.stop(discard=True)
        finally:
            self.mouse.set_drag(False)
            self.input_mgr.close()
            self.teamspeak.close()
            try:
                self.bridge.stop()
            except RuntimeError:
                pass
