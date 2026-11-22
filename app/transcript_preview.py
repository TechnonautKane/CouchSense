import tkinter as tk
from tkinter import ttk

from .passive_window import passive_window, show_passive


class TranscriptPreview:
    def __init__(self, root: tk.Tk, redo, paste, dismiss):
        self.window = passive_window(root)
        self.window.title("Dictation preview")
        width = min(570, root.winfo_screenwidth() - 48)
        self.window.geometry(f"{width}x300+{max(16, root.winfo_screenwidth() - width - 30)}+38")
        self.window.configure(bg="#242a34")
        body = ttk.Frame(self.window, padding=12)
        body.pack(expand=True, fill="both", padx=1, pady=1)

        ttk.Label(body, text="Dictation preview", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.status = ttk.Label(body, wraplength=width - 28)
        self.status.pack(anchor="w", pady=(3, 8))

        content = ttk.Frame(body)
        content.pack(expand=True, fill="both")
        self.text = tk.Text(content, wrap="word", height=5, font=("Segoe UI", 12),
                            padx=9, pady=7, takefocus=False)
        scrollbar = ttk.Scrollbar(content, command=self.text.yview)
        self.text.configure(state="disabled", yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", expand=True, fill="both")
        self.displayed = ""

        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(10, 0))
        self.redo = ttk.Button(actions, command=redo)
        self.redo.pack(side="left")
        self.paste = ttk.Button(actions, command=paste)
        self.paste.pack(side="left", padx=8)
        ttk.Button(actions, text="Close", command=dismiss).pack(side="right")

    def update(self, text: str, status: str, *, recording: bool, working: bool,
               manual: bool, paste_hint: str | None):
        display = text or "No transcript yet."
        if display != self.displayed:
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", display)
            self.text.configure(state="disabled")
            self.displayed = display
        self.status.configure(text=status)
        self.redo.configure(
            text="Finish recording" if manual else "Redo" if text else "Record",
            state="disabled" if working or (recording and not manual) else "normal",
        )
        self.paste.configure(
            text=f"Paste ({paste_hint})" if paste_hint else "Paste",
            state="normal" if text and not (recording or working) else "disabled",
        )

    def show(self) -> None:
        if not self.visible():
            show_passive(self.window)

    def hide(self) -> None:
        self.window.withdraw()

    def visible(self) -> bool:
        return self.window.state() != "withdrawn"
