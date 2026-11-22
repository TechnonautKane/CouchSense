from __future__ import annotations

import tkinter as tk
from importlib.metadata import PackageNotFoundError, version
from tkinter import ttk

from .bindings import DESKTOP_ACTIONS, FULL_ACTIONS, KEYBOARD_SHARED, PHONE_ACTIONS, binding_label
from .dictation import Dictation, MICROPHONE_CHOICES


class SettingsWindow:
    def __init__(self, root: tk.Tk, mouse_config: dict, begin_capture, save_binding, cancel_capture,
                 save_pointer, dictation_config: dict, save_hotwords, save_microphone, show_preview):
        self.root = root
        self.begin_capture = begin_capture
        self.save_binding = save_binding
        self.cancel_capture = cancel_capture
        self.device = tk.StringVar(value="Waiting for controller…")
        self.mode = tk.StringVar(value="Connect a controller to use the desktop controls.")
        self.voice = tk.StringVar(value="")
        self.voice_hardware = tk.StringVar(value="Microphone: Windows default")
        self.capture = tk.StringVar(value="Select an action to change its controller button.")
        self.trees: list[ttk.Treeview] = []

        root.title("DualSense Couch Control")
        root.minsize(550, 565)
        style = ttk.Style(root)
        style.configure("Treeview", rowheight=25)
        body = ttk.Frame(root, padding=20)
        body.pack(expand=True, fill="both")

        ttk.Label(body, text="DualSense Couch Control", font=("Segoe UI", 19, "bold")).pack(anchor="w")
        ttk.Label(body, textvariable=self.device).pack(anchor="w", pady=(2, 0))
        ttk.Label(body, textvariable=self.mode).pack(anchor="w", pady=(2, 10))
        self.tabs = ttk.Notebook(body)
        self.tabs.pack(expand=True, fill="both")
        desktop = {"pointer": "Move pointer", **DESKTOP_ACTIONS, "toggle": KEYBOARD_SHARED["toggle"]}
        for name, actions in (
            ("Desktop", desktop), ("Phone keypad", PHONE_ACTIONS | KEYBOARD_SHARED),
            ("Full keyboard", FULL_ACTIONS | KEYBOARD_SHARED),
        ):
            panel = ttk.Frame(self.tabs, padding=8)
            self.tabs.add(panel, text=name)
            tree = ttk.Treeview(panel, columns=("action", "button"), show="headings", selectmode="browse")
            tree.heading("action", text="Action")
            tree.heading("button", text="Controller input")
            tree.column("action", width=260, minwidth=175)
            tree.column("button", width=140, minwidth=100)
            scrollbar = ttk.Scrollbar(panel, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side="right", fill="y")
            tree.pack(side="left", expand=True, fill="both")
            for action, label in actions.items():
                tree.insert("", "end", iid=action, values=(label, ""))
            tree.bind("<Double-1>", self._double_click)
            self.trees.append(tree)

        self.show_pointer_binding(mouse_config)
        self._add_pointer_tab(mouse_config, save_pointer)
        self._add_voice_tab(dictation_config, save_hotwords, save_microphone, show_preview)

        toolbar = ttk.Frame(body)
        toolbar.pack(fill="x", pady=(10, 4))
        self.remap_buttons = (
            ttk.Button(toolbar, text="Change button", command=self._change),
            ttk.Button(toolbar, text="Clear", command=lambda: self._save(None)),
            ttk.Button(toolbar, text="Use default", command=lambda: self._save(use_default=True)),
        )
        for button in self.remap_buttons:
            button.pack(side="left", padx=(0, 6))
        self.tabs.bind("<<NotebookTabChanged>>", self._set_remap_controls)
        ttk.Button(toolbar, text="Cancel", command=cancel_capture).pack(side="right")
        ttk.Label(body, textvariable=self.capture, wraplength=510).pack(anchor="w", pady=(3, 9))
        ttk.Separator(body).pack(fill="x")
        ttk.Label(body, text="Voice typing", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(8, 0))
        try:
            engine = f"faster-whisper {version('faster-whisper')} · {Dictation.MODEL_NAME} (English)"
        except PackageNotFoundError:
            engine = "Whisper is not installed"
        ttk.Label(body, text=engine).pack(anchor="w")
        self.voice_help = ttk.Label(body, wraplength=510)
        self.voice_help.pack(anchor="w")
        ttk.Label(body, textvariable=self.voice, wraplength=510).pack(anchor="w", pady=(2, 0))
        ttk.Label(body, text="Minimize to keep controls running. Closing this window quits the app.").pack(
            anchor="w", pady=(6, 0),
        )
        root.bind("<Escape>", lambda _: cancel_capture())

    def _add_voice_tab(self, config: dict, save_hotwords, save_microphone, show_preview) -> None:
        panel = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(panel, text="Dictation")
        self.hotwords = tk.StringVar(value=config["hotwords"])
        self.hotwords_status = tk.StringVar()
        self.microphone_status = tk.StringVar()
        ttk.Label(panel, textvariable=self.voice_hardware, wraplength=520).pack(anchor="w", pady=(0, 14))
        microphones = ttk.Frame(panel)
        microphones.pack(fill="x", pady=(0, 5))
        self.microphone = tk.StringVar(value=MICROPHONE_CHOICES[config["microphone"]])
        ttk.Combobox(
            microphones, state="readonly", values=tuple(MICROPHONE_CHOICES.values()),
            textvariable=self.microphone, width=23,
        ).pack(side="left")
        ttk.Button(
            microphones, text="Save microphone",
            command=lambda: save_microphone(next(
                value for value, label in MICROPHONE_CHOICES.items() if label == self.microphone.get()
            )),
        ).pack(side="left", padx=8)
        ttk.Button(microphones, text="Preview transcript", command=show_preview).pack(side="right")
        ttk.Label(panel, textvariable=self.microphone_status, wraplength=520).pack(anchor="w", pady=(0, 14))
        ttk.Label(panel, text="Names and terms", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        ttk.Label(
            panel, text="Separate words or phrases with commas to help Whisper recognize them.", wraplength=500,
        ).pack(anchor="w", pady=(2, 5))
        ttk.Entry(panel, textvariable=self.hotwords).pack(fill="x")
        ttk.Button(panel, text="Save vocabulary", command=lambda: save_hotwords(self.hotwords.get())).pack(
            anchor="w", pady=(10, 4),
        )
        ttk.Label(panel, textvariable=self.hotwords_status, wraplength=500).pack(anchor="w")

    def _add_pointer_tab(self, config: dict, save_pointer) -> None:
        panel = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(panel, text="Pointer speed")
        panel.columnconfigure(0, weight=1)
        self.pointer_status = tk.StringVar()
        self.speeds: dict[str, tk.DoubleVar] = {}
        for idx, (side, label) in enumerate((
            ("left", "Left stick · main pointer"), ("right", "Right stick · precision"),
        )):
            row = idx * 2
            speed = config[side]["sensitivity"]
            self.speeds[side] = tk.DoubleVar(value=speed)
            caption = tk.StringVar(value=f"{round(speed)}")
            ttk.Label(panel, text=label, font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w")
            ttk.Label(panel, textvariable=caption, width=5).grid(row=row + 1, column=1, padx=(8, 0))
            ttk.Scale(
                panel, from_=1, to=max(40, speed), variable=self.speeds[side],
                command=lambda value, target=caption: target.set(str(round(float(value)))),
            ).grid(row=row + 1, column=0, sticky="ew", pady=(4, 16))

        self.right_enabled = tk.BooleanVar(value=config["right_stick_enabled"])
        ttk.Checkbutton(panel, text="Enable the right stick for pointer movement", variable=self.right_enabled).grid(
            row=4, column=0, columnspan=2, sticky="w",
        )
        ttk.Button(
            panel, text="Apply pointer settings",
            command=lambda: save_pointer(
                {side: round(value.get()) for side, value in self.speeds.items()}, self.right_enabled.get(),
            ),
        ).grid(row=5, column=0, sticky="w", pady=(12, 4))
        ttk.Label(panel, textvariable=self.pointer_status, wraplength=490).grid(
            row=6, column=0, columnspan=2, sticky="w",
        )

    def show_pointer_binding(self, config: dict) -> None:
        sticks = [f"{side.title()} stick" for side in ("left", "right") if config[f"{side}_stick_enabled"]]
        self.trees[0].set("pointer", "button", " + ".join(sticks) or "Disabled")

    def _set_remap_controls(self, _event=None) -> None:
        state = "normal" if self.tabs.index("current") < len(self.trees) else "disabled"
        for button in self.remap_buttons:
            button.configure(state=state)

    def refresh(self, bindings: dict[str, str | None]) -> None:
        for tree in self.trees:
            for action in tree.get_children():
                if action == "pointer":
                    continue
                value = binding_label(bindings.get(action))
                if action == "scroll_mode" and bindings.get(action):
                    value += " + Left stick"
                tree.set(action, "button", value)
        dictate = binding_label(bindings.get("dictate"))
        paste = binding_label(bindings.get("paste"))
        if "Unassigned" in (dictate, paste):
            text = "Assign Dictate and Paste on the Desktop tab."
        else:
            text = f"Hold {dictate} to speak. Release to preview, then press {paste} to paste."
        self.voice_help.configure(text=text)

    def selected(self) -> str | None:
        index = self.tabs.index("current")
        if index >= len(self.trees):
            return None
        selection = self.trees[index].selection()
        return selection[0] if selection else None

    def _double_click(self, event):
        if event.widget.identify_row(event.y):
            self._change()

    def _change(self) -> None:
        action = self.selected()
        if action == "pointer":
            self.capture.set("Pointer movement uses the sticks. Select a button action to remap it.")
        elif action:
            self.begin_capture(action)
        else:
            self.capture.set("Select an action first.")

    def _save(self, value=None, *, use_default=False) -> None:
        action = self.selected()
        if action == "pointer":
            self.capture.set("Pointer movement uses the sticks. Select a button action to remap it.")
        elif action:
            self.save_binding(action, value, use_default=use_default)
        else:
            self.capture.set("Select an action first.")
