from __future__ import annotations

from .input_manager import HAT_DIRECTIONS, PAD_BUTTONS


BACKSPACE_ACTION = {"backspace_button": "Delete text (Backspace)"}
FACE_SYMBOLS = {"square": "□", "cross": "×", "circle": "○", "triangle": "△"}
DIRECTION_SYMBOLS = {"up": "↑", "down": "↓", "left": "←", "right": "→"}

DESKTOP_ACTIONS = {
    "dictate": "Dictate (hold)",
    "paste": "Paste transcript / clipboard",
    "voice_preview": "Preview dictation",
    "voice_output": "Cycle voice output (original / proofread / German)",
    "left_click": "Left click",
    "right_click": "Right click",
    "middle_click": "Middle click",
    **BACKSPACE_ACTION,
    "drag_hold": "Drag (hold)",
    "scroll_mode": "Scroll with stick (hold)",
}
GAME_VOICE_ACTIONS = {
    "game_record": "Tap to record / hold to paste",
    "game_language": "Switch English / German",
    "game_channel": "Switch Party / Say",
    "game_paste": "Paste (optional separate button)",
}
KEYBOARD_SHARED = {
    "toggle": "Open / close keyboard",
    "close": "Close keyboard only",
    "mode": "Switch keyboard layout",
    **BACKSPACE_ACTION,
}
FULL_ACTIONS = {
    "confirm": "Select highlighted key",
    **{name: f"Move {name}" for name in HAT_DIRECTIONS},
}
DIGIT_INPUTS = dict(zip("123456789", (
    "square", "cross", "circle", "left", "up", "right", "down", "r1", "r2_button",
)))
PHONE_ACTIONS = {
    **{f"digit_{digit}": f"Key {digit}" for digit in DIGIT_INPUTS},
    "space_button": "Accept word / Space",
    "enter_button": "Enter",
    **BACKSPACE_ACTION,
    "commit_button": "Next suggestion / Finish letter",
}
ACTION_NAMES = DESKTOP_ACTIONS | GAME_VOICE_ACTIONS | KEYBOARD_SHARED | FULL_ACTIONS | PHONE_ACTIONS
CONTEXTS = (
    set(DESKTOP_ACTIONS) | {"toggle"},
    set(KEYBOARD_SHARED) | set(FULL_ACTIONS),
    set(KEYBOARD_SHARED) | set(PHONE_ACTIONS),
    set(GAME_VOICE_ACTIONS),
)


def binding_label(token: str | None) -> str:
    if token is None:
        return "Unassigned"
    kind, name = token.split(":", 1)
    if kind in {"pad", "hat"} and name in HAT_DIRECTIONS:
        return f"D-pad {DIRECTION_SYMBOLS[name]}"
    if kind == "pad":
        if name in FACE_SYMBOLS:
            return FACE_SYMBOLS[name]
        return name.removesuffix("_button").upper() if name[0] in "lr" else name.title()
    if kind == "axis":
        return f"Trigger axis {name}"
    return f"Button {name}"


def valid_binding(token: object) -> bool:
    if token is None:
        return True
    if not isinstance(token, str):
        return False
    kind, _, name = token.partition(":")
    if kind == "pad":
        return name in PAD_BUTTONS or name in {"l2_button", "r2_button"}
    if kind == "hat":
        return name in HAT_DIRECTIONS
    return kind in {"button", "axis"} and name.isascii() and name.isdecimal()


def default_bindings(config: dict, mapped: bool, hat: bool) -> dict[str, str | None]:
    mouse = config["mouse"]["bindings"]
    overlay = config["overlay"]
    t9 = config["t9"]["special_buttons"]
    raw = config["input"]["buttons"]
    dpad = config["input"]["dpad"]

    def button(name: str | None) -> str | None:
        if mapped and (name in PAD_BUTTONS or name in {"l2_button", "r2_button"}):
            return f"pad:{name}"
        return f"button:{raw[name]}" if name in raw else None

    def direction(name: str) -> str | None:
        if mapped:
            return f"pad:{name}"
        if hat and dpad["use_hat"]:
            return f"hat:{name}"
        index = dpad["buttons"].get(name)
        return f"button:{index}" if isinstance(index, int) and index >= 0 else None

    bindings = {
        **{action: button(mouse.get(action)) for action in DESKTOP_ACTIONS if action in mouse},
        "dictate": direction("up"),
        "paste": direction("down"),
        "voice_preview": direction("right"),
        "voice_output": direction("left"),
        "game_record": button("create"),
        "game_language": direction("left"),
        "game_channel": direction("right"),
        "game_paste": None,
        "toggle": button(overlay["toggle_button"]),
        "close": button(overlay["close_button"]) if overlay["close_button"] != overlay["toggle_button"] else None,
        "mode": button(overlay["mode_switch_button"]),
        "confirm": button(overlay["confirm_button"]),
        **{name: direction(name) for name in HAT_DIRECTIONS},
        **{action: button(t9.get(action)) for action in ("space_button", "enter_button", "backspace_button")},
        **{f"digit_{digit}": direction(name) if name in HAT_DIRECTIONS else button(name)
           for digit, name in DIGIT_INPUTS.items()},
        "commit_button": button("r3"),
    }
    if mouse.get("right_click") == t9.get("backspace_button") == "l2_button":
        # Configurations saved before desktop Backspace used L2 for right-click.
        bindings["right_click"] = button("circle")
    return bindings
