import threading
from dataclasses import dataclass
from typing import Callable


@dataclass
class Step:
    title: str
    units: int
    action: Callable[[int], None]


class PipelineWorker(threading.Thread):
    def __init__(self, steps, events):
        super().__init__(daemon=True)
        self.steps = list(steps)
        self.events = events
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def _emit(self, index, kind, value):
        self.events.put((index, kind, value))

    def run(self):
        outcome = "done"
        index = None
        try:
            for index, step in enumerate(self.steps):
                if self._cancel.is_set():
                    outcome = "cancelled"
                    return
                self._emit(index, "state", "running")
                self._emit(index, "log", f"დაიწყო: {step.title}")
                for unit in range(step.units):
                    if self._cancel.is_set():
                        self._emit(index, "state", "cancelled")
                        outcome = "cancelled"
                        return
                    step.action(unit)
                    self._emit(index, "progress", (unit + 1) * 100 // step.units)
                self._emit(index, "state", "done")
                self._emit(index, "log", f"დასრულდა: {step.title}")
        except Exception as error:
            outcome = "error"
            self._emit(index, "state", "error")
            self._emit(index, "log", f"შეცდომა: {error}")
        finally:
            self._emit(None, "finished", outcome)
