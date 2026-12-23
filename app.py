import time
import tkinter as tk

from pipeline import Step
from processview import ProcessView


def simulate(delay):
    return lambda unit: time.sleep(delay)


def main():
    root = tk.Tk()
    root.title("პროცესის მონიტორი")
    root.minsize(560, 420)
    steps = [
        Step("მონაცემების ჩატვირთვა", 20, simulate(0.05)),
        Step("მონაცემების შემოწმება", 30, simulate(0.04)),
        Step("დამუშავება", 50, simulate(0.06)),
        Step("ანგარიშის შექმნა", 10, simulate(0.10)),
    ]
    ProcessView(root, steps).pack(fill="both", expand=True)
    root.mainloop()


if __name__ == "__main__":
    main()
