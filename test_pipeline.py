import queue
import unittest

from pipeline import PipelineWorker, Step


def drain(q):
    items = []
    while not q.empty():
        items.append(q.get())
    return items


class PipelineTest(unittest.TestCase):
    def run_worker(self, action, cancel=False):
        events = queue.Queue()
        worker = PipelineWorker([Step("ტესტი", 3, action)], events)
        if cancel:
            worker.cancel()
        worker.run()
        return drain(events)

    def test_success(self):
        events = self.run_worker(lambda unit: None)
        self.assertEqual(events[-1], (None, "finished", "done"))

    def test_cancel(self):
        events = self.run_worker(lambda unit: None, cancel=True)
        self.assertEqual(events, [(None, "finished", "cancelled")])

    def test_error(self):
        events = self.run_worker(lambda unit: 1 / 0)
        self.assertIn((0, "state", "error"), events)
        self.assertEqual(events[-1], (None, "finished", "error"))


if __name__ == "__main__":
    unittest.main()
