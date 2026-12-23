import queue
import tkinter as tk
from tkinter import ttk

from pipeline import PipelineWorker
from widgets import StepWidget


class ProcessView(ttk.Frame):
    POLL_MS = 100

    def __init__(self, master, steps):
        super().__init__(master, padding=10)
        self.steps = list(steps)
        self.events = queue.Queue()
        self.worker = None
        self._after_id = None
        self._progress = [0] * len(self.steps)

        self.step_widgets = []
        for step in self.steps:
            widget = StepWidget(self, step.title)
            widget.pack(fill="x")
            self.step_widgets.append(widget)

        self.total = ttk.Progressbar(self, maximum=100)
        self.total.pack(fill="x", pady=8)
        self.log = tk.Text(self, height=10, state="disabled")
        self.log.pack(fill="both", expand=True)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(8, 0))
        self.start_button = ttk.Button(buttons, text="დაწყება",
                                       command=self.start)
        self.start_button.pack(side="left")
        self.cancel_button = ttk.Button(buttons, text="გაუქმება",
                                        command=self.cancel, state="disabled")
        self.cancel_button.pack(side="left", padx=8)

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        for widget in self.step_widgets:
            widget.reset()
        self._progress = [0] * len(self.steps)
        self.total["value"] = 0
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

        self.events = queue.Queue()
        self.worker = PipelineWorker(self.steps, self.events)
        self.start_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.worker.start()
        self._after_id = self.after(self.POLL_MS, self._poll)

    def cancel(self):
        if self.worker:
            self.worker.cancel()
            self.cancel_button.configure(state="disabled")

    def _poll(self):
        self._after_id = None
        while True:
            try:
                index, kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "finished":
                self._finish(value)
                return
            self._handle(index, kind, value)
        self._after_id = self.after(self.POLL_MS, self._poll)

    def _handle(self, index, kind, value):
        if kind == "state":
            self.step_widgets[index].set_state(value)
        elif kind == "progress":
            self.step_widgets[index].set_progress(value)
            self._progress[index] = value
            self.total["value"] = sum(self._progress) / len(self._progress)
        elif kind == "log":
            self._write(value)

    def _finish(self, outcome):
        texts = {"done": "პროცესი წარმატებით დასრულდა",
                 "cancelled": "პროცესი გაუქმდა",
                 "error": "პროცესი შეცდომით შეწყდა"}
        self._write(texts[outcome])
        self.start_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")

    def _write(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def destroy(self):
        if self.worker:
            self.worker.cancel()
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None
        super().destroy()
