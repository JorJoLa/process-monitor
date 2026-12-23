import tkinter as tk
from tkinter import ttk

COLORS = {"pending": "#9e9e9e", "running": "#f9a825", "done": "#2e7d32",
          "error": "#c62828", "cancelled": "#6d4c41"}


class StatusLamp(tk.Canvas):
    def __init__(self, master, size=16):
        super().__init__(master, width=size, height=size, highlightthickness=0)
        self._oval = self.create_oval(2, 2, size - 2, size - 2,
                                      fill=COLORS["pending"])

    def set_state(self, state):
        self.itemconfigure(self._oval, fill=COLORS[state])


class StepWidget(ttk.Frame):
    def __init__(self, master, title):
        super().__init__(master, padding=4)
        self.lamp = StatusLamp(self)
        self.lamp.grid(row=0, column=0, padx=(0, 8))
        ttk.Label(self, text=title, width=28).grid(row=0, column=1, sticky="w")
        self.bar = ttk.Progressbar(self, maximum=100)
        self.bar.grid(row=0, column=2, sticky="ew")
        self.columnconfigure(2, weight=1)

    def set_state(self, state):
        self.lamp.set_state(state)

    def set_progress(self, value):
        self.bar["value"] = value

    def reset(self):
        self.set_state("pending")
        self.set_progress(0)
