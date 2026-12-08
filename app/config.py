import copy
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Dict, Tuple

from .bindings import ACTION_NAMES, valid_binding
from .dictation import MICROPHONE_CHOICES

DEFAULT_CONFIG: Dict[str, Any] = {
    "bindings": {},
    "controller_enabled": True,
    "teamspeak_mute": False,
    "game_voice_overlay": True,
    "game_voice_metrics": {"cpu": True, "gpu": True, "ram": True, "vram": True},
    "dictation": {"hotwords": "", "microphone": "windows", "whisper_device": "auto",
                  "qwen_device": "auto", "qwen_model": "qwen3:4b-instruct",
                  "translation_model": "qwen", "output": "original"},
    "input": {
        "poll_hz": 120,
        "reconnect_seconds": 2.0,
        "dpad": {
            "use_hat": True,
            "buttons": {
                "up": 11,
                "right": 12,
                "down": 14,
                "left": 13
            }
        },
        "buttons": {
            "square": 0,
            "cross": 1,
            "circle": 2,
            "triangle": 3,
            "l1": 4,
            "r1": 5,
            "l2_button": 6,
            "r2_button": 7,
            "create": 8,
            "options": 9,
            "l3": 10,
            "r3": 11,
            "ps": 12,
            "touchpad": 13
        },
        "axes": {
            "left_x": 0,
            "left_y": 1,
            "right_x": 2,
            "right_y": 3,
            "l2": 4,
            "r2": 5
        }
    },
    "mouse": {
        "left_stick_enabled": True,
        "right_stick_enabled": True,
        "left": {
            "deadzone": 0.12,
            "sensitivity": 16.0,
            "acceleration": 1.7,
            "invert_x": False,
            "invert_y": False
        },
        "right": {
            "deadzone": 0.16,
            "sensitivity": 5.0,
            "acceleration": 1.6,
            "invert_x": False,
            "invert_y": False
        },
        "bindings": {
            "left_click": "r2_button",
            "right_click": "circle",
            "middle_click": "triangle",
            "drag_hold": "square",
            "scroll_mode": "r1"
        }
    },
    "scroll": {
        "vertical_multiplier": 2.2,
        "horizontal_multiplier": 1.0,
        "allow_horizontal": True
    },
    "overlay": {
        "toggle_button": "l1",
        "close_button": "l1",
        "confirm_button": "triangle",
        "mode_switch_button": "create",
        "dpad_repeat_initial_ms": 300,
        "dpad_repeat_ms": 90,
        "start_mode": "t9"
    },
    "keyboard": {
        "mode_switch_cycle": ["t9", "predict", "full"],
        "full_layout": {
            "rows": [
                ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "BACKSPACE"],
                ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "[", "]", "\\"],
                ["a", "s", "d", "f", "g", "h", "j", "k", "l", ";", "'", "ENTER"],
                ["z", "x", "c", "v", "b", "n", "m", ",", ".", "/", "SPACE"],
                ["SHIFT", "TAB", "ESC", "LEFT", "DOWN", "UP", "RIGHT", "CTRL", "ALT", "WIN"]
            ]
        },
        "symbol_map": {
            "-": "-",
            "=": "=",
            "[": "[",
            "]": "]",
            "\\": "\\",
            ";": ";",
            "'": "'",
            ",": ",",
            ".": ".",
            "/": "/"
        }
    },
    "t9": {
        "tap_timeout_ms": 900,
        "double_tap_ms": 330,
        "layout": {
            "1": ".,?!",
            "2": "abc",
            "3": "def",
            "4": "ghi",
            "5": "jkl",
            "6": "mno",
            "7": "pqrs",
            "8": "tuv",
            "9": "wxyz",
            "0": "0"
        },
        "special_buttons": {
            "space_button": "triangle",
            "double_space_output": ".",
            "enter_button": "options",
            "backspace_button": "l2_button"
        }
    }
}


class ConfigLoader:
    def __init__(self, config_path: Path):
        self.config_path = config_path

    def load(self) -> Tuple[Dict[str, Any], list[str]]:
        warnings: list[str] = []
        merged = copy.deepcopy(DEFAULT_CONFIG)

        if not self.config_path.exists():
            warnings.append(f"Config not found at {self.config_path}. Using defaults.")
            return merged, warnings

        try:
            user_data = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(user_data, dict):
                raise ValueError("Root config must be a JSON object.")
            self._deep_merge(merged, user_data)
            self._validate(merged)
            return merged, warnings
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Invalid config: {exc}. Using defaults.")
            return copy.deepcopy(DEFAULT_CONFIG), warnings

    def ensure_sample_exists(self) -> None:
        if not self.config_path.exists():
            self.save(DEFAULT_CONFIG)

    def save(self, config: Dict[str, Any]) -> None:
        pending = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.config_path.parent, delete=False
            ) as stream:
                pending = Path(stream.name)
                json.dump(config, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
            pending.replace(self.config_path)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)

    def _deep_merge(self, base: Dict[str, Any], override: Dict[str, Any]) -> None:
        for key, value in override.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                base[key] = value

    def _validate(self, config: Dict[str, Any]) -> None:
        if not isinstance(config["controller_enabled"], bool):
            raise ValueError("controller_enabled must be true or false")
        if not isinstance(config["teamspeak_mute"], bool):
            raise ValueError("teamspeak_mute must be true or false")
        if not isinstance(config["game_voice_overlay"], bool):
            raise ValueError("game_voice_overlay must be true or false")
        metrics = config["game_voice_metrics"]
        if not isinstance(metrics, dict) or any(not isinstance(metrics.get(k), bool) for k in ("cpu", "gpu", "ram", "vram")):
            raise ValueError("Invalid game overlay metrics")
        hotwords = config["dictation"]["hotwords"]
        if not isinstance(hotwords, str) or len(hotwords) > 400:
            raise ValueError("dictation.hotwords must be text with up to 400 characters")
        mic = config["dictation"]["microphone"]
        if not isinstance(mic, str) or (mic not in MICROPHONE_CHOICES and not (mic.startswith("device:") and len(mic) > 7)):
            raise ValueError("Invalid microphone selection")
        voice = config["dictation"]
        if voice["whisper_device"] not in ("auto", "cpu", "gpu") or voice["qwen_device"] not in ("auto", "cpu", "gpu"):
            raise ValueError("Invalid processor selection")
        if voice["qwen_model"] not in ("qwen3:4b-instruct", "qwen3:1.7b") or voice["translation_model"] not in ("qwen", "opus") or voice["output"] not in ("original", "proofread", "german"):
            raise ValueError("Invalid language model selection")

        bindings = config["bindings"]
        if not isinstance(bindings, dict) or any(
            action not in ACTION_NAMES or not valid_binding(value) for action, value in bindings.items()
        ):
            raise ValueError("Invalid controller bindings")

        poll_hz = config["input"]["poll_hz"]
        if not isinstance(poll_hz, int) or poll_hz <= 0:
            raise ValueError("input.poll_hz must be a positive integer")

        for section, axis_key in (("mouse", "left"), ("mouse", "right")):
            dz = config[section][axis_key]["deadzone"]
            if not isinstance(dz, (float, int)) or not 0 <= dz < 1:
                raise ValueError(f"{section}.{axis_key}.deadzone must be between 0 and 1")

        cycle = config["keyboard"]["mode_switch_cycle"]
        if not isinstance(cycle, list) or not cycle:
            raise ValueError("keyboard.mode_switch_cycle must be a non-empty list")
        allowed = {"full", "t9", "predict"}
        if any(mode not in allowed for mode in cycle):
            raise ValueError("keyboard.mode_switch_cycle supports 'predict', 't9', and 'full'")
        if config["overlay"]["start_mode"] not in allowed:
            raise ValueError("overlay.start_mode must be 'predict', 't9', or 'full'")

        timeout_ms = config["t9"]["tap_timeout_ms"]
        if not isinstance(timeout_ms, int) or timeout_ms <= 0:
            raise ValueError("t9.tap_timeout_ms must be positive int")

        dpad = config["input"].get("dpad", {})
        if not isinstance(dpad.get("use_hat", True), bool):
            raise ValueError("input.dpad.use_hat must be boolean")
