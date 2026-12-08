from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

import pygame
from pygame._sdl2 import controller


PAD_BUTTONS = {
    "cross": pygame.CONTROLLER_BUTTON_A,
    "circle": pygame.CONTROLLER_BUTTON_B,
    "square": pygame.CONTROLLER_BUTTON_X,
    "triangle": pygame.CONTROLLER_BUTTON_Y,
    "create": pygame.CONTROLLER_BUTTON_BACK,
    "ps": pygame.CONTROLLER_BUTTON_GUIDE,
    "options": pygame.CONTROLLER_BUTTON_START,
    "l3": pygame.CONTROLLER_BUTTON_LEFTSTICK,
    "r3": pygame.CONTROLLER_BUTTON_RIGHTSTICK,
    "l1": pygame.CONTROLLER_BUTTON_LEFTSHOULDER,
    "r1": pygame.CONTROLLER_BUTTON_RIGHTSHOULDER,
    "up": pygame.CONTROLLER_BUTTON_DPAD_UP,
    "down": pygame.CONTROLLER_BUTTON_DPAD_DOWN,
    "left": pygame.CONTROLLER_BUTTON_DPAD_LEFT,
    "right": pygame.CONTROLLER_BUTTON_DPAD_RIGHT,
    "touchpad": 20,  # SDL_CONTROLLER_BUTTON_TOUCHPAD in SDL 2
}
PAD_AXES = {
    "left_x": pygame.CONTROLLER_AXIS_LEFTX,
    "left_y": pygame.CONTROLLER_AXIS_LEFTY,
    "right_x": pygame.CONTROLLER_AXIS_RIGHTX,
    "right_y": pygame.CONTROLLER_AXIS_RIGHTY,
}
HAT_DIRECTIONS = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}


@dataclass
class InputSnapshot:
    name: str | None = None
    mapped: bool = False
    hat: bool = False
    axes: dict[str, float] = field(default_factory=dict)
    down: set[str] = field(default_factory=set)
    held: set[str] = field(default_factory=set)


class InputManager:
    def __init__(self, config: dict):
        self.config = config["input"]
        self.joystick = None
        self.gamepad = None
        self.name = None
        self.hat = False
        self._held: set[str] = set()
        self._last_connect_try = float("-inf")
        os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
        pygame.display.init()
        pygame.joystick.init()
        controller.init()

    def _try_connect(self) -> None:
        now = time.monotonic()
        if now - self._last_connect_try < self.config["reconnect_seconds"]:
            return
        self._last_connect_try = now

        try:
            devices = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
            if not devices:
                return
            index = next(
                (i for i, joy in enumerate(devices) if any(
                    name in joy.get_name().lower() for name in ("dualsense", "wireless controller")
                )),
                0,
            )
            joy = devices[index]
            self.gamepad = controller.Controller.from_joystick(joy) if controller.is_controller(index) else None
            self.joystick = joy
            self.name = joy.get_name()
            self.hat = joy.get_numhats() > 0
        except pygame.error:
            self._disconnect()

    def poll(self) -> InputSnapshot:
        for event in pygame.event.get():
            if event.type == pygame.JOYDEVICEREMOVED and self.joystick is not None:
                if event.instance_id == self.joystick.get_instance_id():
                    self._disconnect()
            elif event.type == pygame.JOYDEVICEADDED:
                self._last_connect_try = float("-inf")

        just_connected = self.joystick is None
        if just_connected:
            self._try_connect()
            if self.joystick is None:
                return InputSnapshot()

        if self.gamepad is not None and not self.gamepad.attached():
            self._disconnect()
            return InputSnapshot()
        try:
            snapshot = self._read()
            if just_connected:
                snapshot.down.clear()
            return snapshot
        except pygame.error:
            self._disconnect()
            return InputSnapshot()

    def _read(self) -> InputSnapshot:
        joy = self.joystick
        held = {f"button:{i}" for i in range(joy.get_numbuttons()) if joy.get_button(i)}
        if self.hat:
            x, y = joy.get_hat(0)
            for name, (dx, dy) in HAT_DIRECTIONS.items():
                if (dx and dx == x) or (dy and dy == y):
                    held.add(f"hat:{name}")

        if self.gamepad is not None:
            pad = self.gamepad
            for name, index in PAD_BUTTONS.items():
                if pad.get_button(index):
                    held.add(f"pad:{name}")
            for name, index in (("l2_button", pygame.CONTROLLER_AXIS_TRIGGERLEFT),
                                ("r2_button", pygame.CONTROLLER_AXIS_TRIGGERRIGHT)):
                token = f"pad:{name}"
                if pad.get_axis(index) > (11000 if token in self._held else 17000):
                    held.add(token)
            axes = {name: pad.get_axis(index) / 32768 for name, index in PAD_AXES.items()}
        else:
            values = [joy.get_axis(i) for i in range(joy.get_numaxes())]
            axes = {name: values[index] for name, index in self.config["axes"].items()
                    if isinstance(index, int) and 0 <= index < len(values)}
            for name in ("l2", "r2"):
                index = self.config["axes"].get(name)
                token = f"axis:{index}"
                if axes.get(name, 0.0) > (0.35 if token in self._held else 0.55):
                    held.add(token)

        down = held - self._held
        self._held = held
        return InputSnapshot(self.name, self.gamepad is not None, self.hat, axes, down, held)

    def _disconnect(self) -> None:
        if self.gamepad is not None:
            self.gamepad.quit()
        if self.joystick is not None:
            self.joystick.quit()
        self.gamepad = self.joystick = self.name = None
        self.hat = False
        self._held.clear()

    def close(self) -> None:
        self._disconnect()
        pygame.quit()

    def suspend(self) -> None:
        """Release controller handles while microphone-only mode is active."""
        self._disconnect()
        self._last_connect_try = float("-inf")
