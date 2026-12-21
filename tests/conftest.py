import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FakeClock:
    """Time that only moves when someone sleeps, so rate-limit tests are instant."""

    def __init__(self):
        self.t = 1000.0
        self.slept = 0.0

    def __call__(self):
        return self.t

    def sleep(self, dt):
        self.t += dt
        self.slept += dt
