from dataclasses import dataclass


@dataclass
class AppState:
    overlay_open: bool = False
    keyboard_mode: str = "full"

    def set_mode(self, mode: str) -> None:
        self.keyboard_mode = mode

    def toggle_overlay(self) -> None:
        self.overlay_open = not self.overlay_open

    def open_overlay(self) -> None:
        self.overlay_open = True

    def close_overlay(self) -> None:
        self.overlay_open = False
