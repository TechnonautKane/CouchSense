from __future__ import annotations

from math import copysign, trunc
from typing import Any, Dict, Tuple

from pynput.mouse import Button, Controller


class MouseController:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.mouse = Controller()
        self.drag_active = False
        self.remainder = (0.0, 0.0)

    def move_from_sticks(self, left_xy: Tuple[float, float], right_xy: Tuple[float, float]) -> None:
        x_total = 0.0
        y_total = 0.0
        mouse_cfg = self.config["mouse"]

        if mouse_cfg["left_stick_enabled"]:
            dx, dy = self._axis_to_delta(left_xy, mouse_cfg["left"])
            x_total += dx
            y_total += dy

        if mouse_cfg["right_stick_enabled"]:
            dx, dy = self._axis_to_delta(right_xy, mouse_cfg["right"])
            x_total += dx
            y_total += dy

        x_total = x_total + self.remainder[0] if x_total else 0.0
        y_total = y_total + self.remainder[1] if y_total else 0.0
        dx, dy = trunc(x_total), trunc(y_total)
        self.remainder = (x_total - dx, y_total - dy)
        if dx or dy:
            x, y = self.mouse.position
            self.mouse.position = (x + dx, y + dy)

    def scroll_from_stick(self, xy: Tuple[float, float]) -> None:
        sx, sy = xy
        cfg = self.config["scroll"]
        vert = int(-sy * cfg["vertical_multiplier"])
        horiz = int(sx * cfg["horizontal_multiplier"]) if cfg["allow_horizontal"] else 0
        if vert or horiz:
            self.mouse.scroll(horiz, vert)

    def click(self, which: str) -> None:
        button_map = {
            "left": Button.left,
            "right": Button.right,
            "middle": Button.middle,
        }
        button = button_map.get(which)
        if button:
            self.mouse.click(button)

    def set_drag(self, active: bool) -> None:
        if active and not self.drag_active:
            self.mouse.press(Button.left)
            self.drag_active = True
        elif not active and self.drag_active:
            self.mouse.release(Button.left)
            self.drag_active = False

    def _axis_to_delta(self, xy: Tuple[float, float], stick_cfg: Dict[str, Any]) -> Tuple[float, float]:
        x, y = xy
        if stick_cfg.get("invert_x"):
            x = -x
        if stick_cfg.get("invert_y"):
            y = -y

        deadzone = float(stick_cfg["deadzone"])
        sensitivity = float(stick_cfg["sensitivity"])
        accel = float(stick_cfg["acceleration"])
        x_out = copysign(max(0.0, (abs(x) - deadzone) / (1 - deadzone)) ** accel * sensitivity, x)
        y_out = copysign(max(0.0, (abs(y) - deadzone) / (1 - deadzone)) ** accel * sensitivity, y)
        return x_out, y_out
