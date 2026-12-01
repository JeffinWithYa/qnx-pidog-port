"""Generation-safe motion queues for upstream PiDog's asynchronous API."""

from collections import deque
from math import isfinite
from threading import Condition, Thread
from time import monotonic


class Motion:
    def __init__(self, robot, update_position, name):
        self.robot = robot
        self.update_position = update_position
        self.pending = deque()
        self.active = False
        self.closed = False
        self.failure = None
        self.completed = 0
        self.longest_frame_ms = 0.0
        self.condition = Condition()
        self.thread = Thread(target=self._run, name=f"pidog-{name}", daemon=True)
        self.thread.start()

    def _run(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.pending or self.closed)
                if self.closed:
                    return
                frame, speed = self.pending.popleft()
                self.active = True
            started = monotonic()
            try:
                self.robot.servo_move(frame, speed)
                self.update_position(list(frame))
                with self.condition:
                    self.completed += 1
                    self.longest_frame_ms = max(self.longest_frame_ms,
                                                (monotonic() - started) * 1000)
            except Exception as exc:
                with self.condition:
                    self.failure = exc
                    self.pending.clear()
                    self.closed = True
            finally:
                with self.condition:
                    self.active = False
                    self.condition.notify_all()

    def _check(self):
        if self.failure is not None:
            raise OSError(f"{self.thread.name} motion failed") from self.failure
        if self.closed:
            raise RuntimeError(f"{self.thread.name} motion is closed")

    def enqueue(self, frames, speed, replace):
        speed = float(speed)
        if not isfinite(speed) or not 0 <= speed <= 100:
            raise ValueError("speed must be between 0 and 100")
        jobs = [(self.robot._angles(frame, len(self.robot.servos)), speed) for frame in frames]
        with self.condition:
            self._check()
            if replace:
                self.pending.clear()
            self.pending.extend(jobs)
            self.condition.notify_all()

    def done(self):
        with self.condition:
            self._check()
            return not self.active and not self.pending

    def wait(self):
        with self.condition:
            self.condition.wait_for(lambda: self.closed or (not self.active and not self.pending))
            self._check()

    def stop(self):
        with self.condition:
            self._check()
            self.pending.clear()
            self.condition.wait_for(lambda: not self.active)
            self._check()

    def close(self):
        with self.condition:
            self.closed = True
            self.pending.clear()
            self.condition.notify_all()
        self.thread.join()
