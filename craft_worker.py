"""The crafting adviser's arithmetic, in a process of its own: the game and the overlay never wait for it, and when it
ends, all its memory is free again. It ends when the adviser is closed or switched off, when the overlay ends, and
after a while without a question.

Questions and answers go through the two pipes to the overlay, nothing else is read or written.
"""
import os
import pickle
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

IDLE = 180          # seconds without a question


def send(pipe, thing):
    data = pickle.dumps(thing, protocol=5)
    pipe.write(struct.pack("<I", len(data)) + data)
    pipe.flush()


def receive(pipe):
    """The next message, or None at the end."""
    head = pipe.read(4)
    if len(head) < 4:
        return None
    data = pipe.read(struct.unpack("<I", head)[0])
    return pickle.loads(data)


# ---------- the side of the overlay ----------
class Helper:
    """Starts the process when it is needed and hands its answers on. answered(turn, plan, last) comes from another
    thread, several times for one question; plan is None when the process ended before it had an answer."""

    def __init__(self, answered):
        self.answered, self.process, self.turn = answered, None, 0

    def ask(self, turn, item, goals, prices, stamp, base_cost, budget=0):
        self.turn = turn
        question = (turn, item, goals, prices, stamp, base_cost, budget)
        for _ in range(2):              # it may just have gone to sleep
            if self.process is None or self.process.poll() is not None:
                self._start()
            try:
                return send(self.process.stdin, question)
            except OSError:
                self.process = None
        self.answered(turn, None, True)

    def _start(self):
        few = {**os.environ, "OPENBLAS_NUM_THREADS": "4"}           # enough for the equations, without memory for every core
        low = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.process = subprocess.Popen([sys.executable, str(Path(__file__).resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=low, env=few)
        threading.Thread(target=self._listen, args=(self.process,), daemon=True).start()

    def _listen(self, process):
        last = 0
        while True:
            try:
                got = receive(process.stdout)
            except (OSError, ValueError, pickle.UnpicklingError, EOFError):
                got = None
            if got is None:
                break
            last = got[0] if got[2] else last
            self.answered(*got)
        process.stdout.close()
        if self.process is process and self.turn != last:       # it broke off in the middle of a question
            self.answered(self.turn, None, True)

    def stop(self):
        """Ends it at once, whatever it is doing."""
        process, self.process = self.process, None
        if process:
            if process.poll() is None:
                process.kill()
                process.wait(5)
            try:
                process.stdin.close()
            except OSError:
                pass                    # a question was still on its way


# ---------- the process itself ----------
def main():
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)        # the package's own Python does not look beside the file it starts
    import crafting
    import sheet
    pipe_in, pipe_out = sys.stdin.buffer, sys.stdout.buffer
    asked, there, last = [], threading.Event(), [time.monotonic()]

    def listen():
        while (question := receive(pipe_in)) is not None:
            last[0] = time.monotonic()
            asked[:] = [question]       # only the newest counts
            there.set()
        os._exit(0)                     # the overlay is gone
    threading.Thread(target=listen, daemon=True).start()
    adviser = crafting.Adviser(sheet.facts())
    while True:
        if not there.wait(20):
            if time.monotonic() - last[0] > IDLE:
                return
            continue
        there.clear()
        turn, item, goals, prices, stamp, base_cost, budget = asked[0]

        def say(plan, last=False):
            send(pipe_out, (turn, plan.packed(), last))
        try:
            say(adviser.plan(item, goals, prices.get, stamp, base_cost, there.is_set, say, budget), True)
        except crafting.Stopped:
            pass
        except Exception as e:
            say(crafting.Plan(item, goals, trouble="I could not work this one out. Try other wishes, or copy the item again.", notes=[f"{type(e).__name__}: {e}"[:200]]), True)
        last[0] = time.monotonic()


if __name__ == "__main__":
    main()
