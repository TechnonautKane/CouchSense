from __future__ import annotations

import tkinter as tk

from .bindings import binding_label
from .passive_window import passive_window, show_passive


class OverlayUI:
    PHONE_ROWS = [
        ["1", "2", "3"],
        ["4", "5", "6"],
        ["7", "8", "9"],
    ]
    MODE_LABELS = {"predict": "Predictive keypad", "t9": "Multi-tap keypad", "full": "Full keyboard"}

    def __init__(self, root: tk.Tk, config: dict):
        self.root = root
        self.full_rows = config["keyboard"]["full_layout"]["rows"]
        self.groups = config["t9"]["layout"]
        self.cycle = config["keyboard"]["mode_switch_cycle"]
        self.mode = ""
        self.bindings: dict[str, str | None] = {}
        self.selected_row = self.selected_col = 0
        self.cells: dict[tuple[int, int], tk.Frame] = {}
        self.background = "#14181f"

        self.window = passive_window(root)
        self.window.configure(bg=self.background)
        self.window.title("DualSense Overlay")

        self.status = tk.Label(
            self.window, bg=self.background, fg="#f4f5f6",
            font=("Segoe UI", 13, "bold"), anchor="w", padx=12,
        )
        self.status.pack(fill="x", pady=(8, 4))
        self.typed = tk.Label(
            self.window, text="Text preview", bg="#202731", fg="#ffffff",
            font=("Segoe UI", 15), anchor="w", justify="left", padx=12, pady=8,
        )
        self.typed.pack(fill="x", padx=12)

        self.grid_frame = tk.Frame(self.window, bg=self.background)
        self.grid_frame.pack(fill="both", expand=True, padx=9, pady=6)

        self.preview_label = tk.Label(
            self.window, bg=self.background, fg="#f5cf64",
            font=("Segoe UI", 10, "bold"), anchor="w", padx=12,
        )
        self.preview_label.pack(fill="x")
        self.shortcuts = tk.Label(
            self.window, bg=self.background, fg="#e0e4eb",
            font=("Segoe UI", 10), anchor="w", justify="left", padx=12, pady=7,
        )
        self.shortcuts.pack(fill="x")

    def show(self, mode: str) -> None:
        self.set_mode(mode)
        show_passive(self.window)

    def hide(self) -> None:
        self.window.withdraw()

    def is_visible(self) -> bool:
        return self.window.state() != "withdrawn"

    def set_mode(self, mode: str) -> None:
        old = (self.selected_row, self.selected_col)
        phone = mode != "full"
        self.selected_row = self.selected_col = -1 if phone else 0
        if mode == self.mode:
            self._paint_cell(old)
            self._paint_cell((self.selected_row, self.selected_col))
            return
        self.mode = mode
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        width = min(570 if phone else 920, screen_width - 32)
        height = min(440 if phone else 380, screen_height - 90)
        self.window.geometry(f"{width}x{height}+{(screen_width - width) // 2}+{screen_height - height - 66}")
        self.typed.configure(wraplength=width - 48)
        self.shortcuts.configure(wraplength=width - 24)
        self.status.configure(text=self.MODE_LABELS[mode])
        self._build_cells()
        self.set_bindings(self.bindings)

    def set_bindings(self, bindings: dict[str, str | None]) -> None:
        self.bindings = bindings
        if not self.mode:
            return
        pos = self.cycle.index(self.mode) if self.mode in self.cycle else -1
        next_mode = self.MODE_LABELS[self.cycle[(pos + 1) % len(self.cycle)]].lower()
        common = self._hint_labels((("mode", next_mode), ("toggle", "close")))
        if self.mode == "full":
            labels = [binding_label(bindings.get(key)) for key in ("up", "down", "left", "right")]
            navigation = ("D-pad move" if all(label.startswith("D-pad") for label in labels)
                          else "  ".join(f"{arrow} {label}" for arrow, label in zip("↑↓←→", labels)))
            lines = [navigation, *self._hint_labels((("confirm", "select"), ("backspace_button", "delete"))), *common]
            text = "  ·  ".join(lines)
        else:
            predictive = self.mode == "predict"
            for (row, col), cell in self.cells.items():
                digit = self.PHONE_ROWS[row][col]
                button = binding_label(bindings.get(f"digit_{digit}"))
                cell.winfo_children()[0].configure(text=f"{digit}   {button}")
            quick_keys = self._hint_labels((
                ("space_button", "accept / space" if predictive else "space"),
                ("backspace_button", "delete"), ("enter_button", "Enter"),
                ("commit_button", "next suggestion" if predictive else "finish letter"),
            ))
            instruction = "One press per letter" if predictive else "Tap the same button repeatedly to cycle letters"
            text = "  ·  ".join([instruction, *common]) + "\n" + "  ·  ".join(quick_keys)
        self.shortcuts.configure(text=text)

    def _hint_labels(self, actions: tuple[tuple[str, str], ...]) -> list[str]:
        return [f"{binding_label(self.bindings[action])} {label}" for action, label in actions
                if self.bindings.get(action)]

    def move_selection(self, dx: int, dy: int) -> None:
        rows = self._current_rows()
        old = (self.selected_row, self.selected_col)
        self.selected_row = (self.selected_row + dy) % len(rows)
        self.selected_col = (self.selected_col + dx) % len(rows[self.selected_row])
        self._paint_cell(old)
        self._paint_cell((self.selected_row, self.selected_col))

    def selected_key(self) -> str:
        return self._current_rows()[self.selected_row][self.selected_col]

    def highlight_digit(self, digit: str) -> None:
        old = (self.selected_row, self.selected_col)
        self.selected_row, self.selected_col = divmod(int(digit) - 1, 3)
        self._paint_cell(old)
        self._paint_cell((self.selected_row, self.selected_col))

    def set_t9_preview(self, text: str) -> None:
        if self.preview_label.cget("text") != text:
            self.preview_label.configure(text=text)

    def set_typed_text(self, text: str) -> None:
        display = text.replace("\n", " ↵ ").replace("\t", " ⇥ ")[-110:] or "Text preview"
        if self.typed.cget("text") != display:
            self.typed.configure(text=display)

    def _build_cells(self) -> None:
        cols, rows = self.grid_frame.grid_size()
        for child in self.grid_frame.winfo_children():
            child.destroy()
        for col in range(cols):
            self.grid_frame.grid_columnconfigure(col, weight=0, uniform="")
        for row in range(rows):
            self.grid_frame.grid_rowconfigure(row, weight=0, uniform="")
        self.cells.clear()

        phone = self.mode != "full"
        for row_idx, row in enumerate(self._current_rows()):
            self.grid_frame.grid_rowconfigure(row_idx, weight=1, uniform="keys" if phone else "")
            for col_idx, key in enumerate(row):
                self.grid_frame.grid_columnconfigure(col_idx, weight=1, uniform="keys" if phone else "")
                cell = tk.Frame(self.grid_frame)
                cell.grid(row=row_idx, column=col_idx, sticky="nsew", padx=3, pady=3)
                group = self.groups.get(key) if phone else None
                if phone:
                    tk.Label(cell, text=key, font=("Segoe UI", 10)).pack(pady=(2, 0))
                    tk.Label(cell, text=(group or key).upper(), font=("Segoe UI", 17, "bold")).pack(expand=True)
                else:
                    tk.Label(cell, text=key, font=("Segoe UI", 11, "bold")).pack(
                        expand=True, padx=5,
                    )
                position = (row_idx, col_idx)
                self.cells[position] = cell
                self._paint_cell(position)

    def _paint_cell(self, position: tuple[int, int]) -> None:
        cell = self.cells.get(position)
        if cell is None:
            return
        selected = position == (self.selected_row, self.selected_col)
        bg, fg = ("#f5cf64", "#171a1f") if selected else ("#252e3a", "#f4f5f6")
        cell.configure(bg=bg)
        for label in cell.winfo_children():
            label.configure(bg=bg, fg=fg)

    def _current_rows(self) -> list[list[str]]:
        return self.full_rows if self.mode == "full" else self.PHONE_ROWS
