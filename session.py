import queue
import threading

from pipeline import PipelineWorker

OUTCOMES = {"done": "პროცესი წარმატებით დასრულდა",
            "cancelled": "პროცესი გაუქმდა",
            "error": "პროცესი შეცდომით შეწყდა"}


class ProcessSession:
    """ProcessView-ის ანალოგი ვებინტერფეისისთვის."""

    def __init__(self, steps):
        self.steps = list(steps)
        self._lock = threading.Lock()
        self._reset()

    def _reset(self):
        self.events = queue.Queue()
        self.worker = None
        self.running = False
        self.cancelling = False
        self.states = ["pending"] * len(self.steps)
        self.progress = [0] * len(self.steps)
        self.log = []

    def start(self):
        with self._lock:
            self._drain()
            if self.running:
                return
            self._reset()
            self.worker = PipelineWorker(self.steps, self.events)
            self.running = True
            self.worker.start()

    def cancel(self):
        with self._lock:
            if self.running:
                self.cancelling = True
                self.worker.cancel()

    def snapshot(self):
        with self._lock:
            self._drain()
            return {
                "running": self.running,
                "cancelling": self.cancelling,
                "total": round(sum(self.progress) / len(self.progress)),
                "steps": [{"title": step.title, "state": state, "progress": value}
                          for step, state, value
                          in zip(self.steps, self.states, self.progress)],
                "log": list(self.log),
            }

    def _drain(self):
        while True:
            try:
                index, kind, value = self.events.get_nowait()
            except queue.Empty:
                return
            if kind == "state":
                self.states[index] = value
            elif kind == "progress":
                self.progress[index] = value
            elif kind == "log":
                self.log.append(value)
            elif kind == "finished":
                self.log.append(OUTCOMES[value])
                self.running = self.cancelling = False
