from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

from .keyboard_injector import KeyboardInjector


@dataclass
class T9Preview:
    group: Optional[str] = None
    chars: str = ""
    index: int = 0


class T9InputHandler:
    def __init__(self, config: Dict[str, Any], injector: KeyboardInjector):
        self.injector = injector

        self.layout = config["t9"]["layout"]
        self.tap_timeout_s = config["t9"]["tap_timeout_ms"] / 1000.0
        self.double_tap_s = config["t9"]["double_tap_ms"] / 1000.0
        self.special = config["t9"]["special_buttons"]

        self.pending_group: Optional[str] = None
        self.pending_index: int = 0
        self.last_tap_time: float = 0.0

        self.last_space_press_time: float = 0.0

    def update(self) -> None:
        if self.pending_group and (time.monotonic() - self.last_tap_time) >= self.tap_timeout_s:
            self.commit()

    def select_group(self, group: str) -> None:
        chars = self.layout.get(group, "")
        if not chars:
            return
        self.last_space_press_time = 0.0

        now = time.monotonic()

        if self.pending_group == group and (now - self.last_tap_time) <= self.tap_timeout_s:
            self.pending_index = (self.pending_index + 1) % len(chars)
            self.last_tap_time = now
            return

        self.commit()
        self.pending_group = group
        self.pending_index = 0
        self.last_tap_time = now

    def handle_action(self, action: str) -> None:
        if action == "space_button":
            self._handle_space_button()
        elif action == "enter_button":
            self.commit()
            self.last_space_press_time = 0.0
            self.injector.tap_key("ENTER")
        elif action == "backspace_button":
            pending = self.pending_group is not None
            self.reset()
            if not pending:
                self.injector.tap_key("BACKSPACE")
        elif action == "commit_button":
            self.commit()

    def reset(self) -> None:
        self.pending_group = None
        self.pending_index = 0
        self.last_tap_time = 0.0
        self.last_space_press_time = 0.0

    def preview(self) -> T9Preview:
        if not self.pending_group:
            return T9Preview()
        chars = self.layout.get(self.pending_group, "")
        return T9Preview(group=self.pending_group, chars=chars, index=self.pending_index)

    def _handle_space_button(self) -> None:
        now = time.monotonic()
        double_output = self.special.get("double_space_output", ".")

        if now - self.last_space_press_time <= self.double_tap_s:
            self.injector.tap_key("BACKSPACE")
            self.injector.type_text(double_output)
            self.last_space_press_time = 0.0
            return

        self.commit()
        self.injector.type_text(" ")
        self.last_space_press_time = now

    def commit(self) -> None:
        preview = self.preview()
        self.pending_group = None
        self.pending_index = 0
        self.last_tap_time = 0.0
        if preview.group:
            self.injector.type_text(preview.chars[preview.index])
