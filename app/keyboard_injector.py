from __future__ import annotations

from typing import Dict

from pynput.keyboard import Controller, Key


class KeyboardInjector:
    KEY_MAP: Dict[str, Key] = {
        "ENTER": Key.enter,
        "BACKSPACE": Key.backspace,
        "TAB": Key.tab,
        "ESC": Key.esc,
        "SPACE": Key.space,
        "SHIFT": Key.shift,
        "CTRL": Key.ctrl_l,
        "ALT": Key.alt_l,
        "WIN": Key.cmd,
        "LEFT": Key.left,
        "RIGHT": Key.right,
        "UP": Key.up,
        "DOWN": Key.down,
    }

    def __init__(self, on_key=None) -> None:
        self.keyboard = Controller()
        self.on_key = on_key

    def type_text(self, text: str) -> None:
        if text:
            self.keyboard.type(text)
            if self.on_key:
                self.on_key("text", text)

    def tap_key(self, key_name: str) -> None:
        key_obj = self.KEY_MAP.get(key_name.upper())
        if key_obj is None:
            if len(key_name) == 1:
                self.type_text(key_name)
            return

        self.keyboard.press(key_obj)
        self.keyboard.release(key_obj)
        if self.on_key:
            self.on_key("key", key_name)

    def paste(self) -> None:
        with self.keyboard.pressed(Key.ctrl):
            self.keyboard.tap("v")

    def press_and_hold(self, key_name: str) -> None:
        key_obj = self.KEY_MAP.get(key_name.upper())
        if key_obj:
            self.keyboard.press(key_obj)

    def release_hold(self, key_name: str) -> None:
        key_obj = self.KEY_MAP.get(key_name.upper())
        if key_obj:
            self.keyboard.release(key_obj)
