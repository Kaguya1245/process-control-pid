from __future__ import annotations

from collections import deque
from statistics import median


class SpikeRejectingEmaFilter:
    def __init__(self, window: int = 5, alpha: float = 0.35, spike_threshold: float = 0.8) -> None:
        self.window = max(3, int(window))
        self.alpha = max(0.0, min(1.0, float(alpha)))
        self.spike_threshold = max(0.0, float(spike_threshold))
        self.history: deque[float] = deque(maxlen=self.window)
        self.filtered: float | None = None

    def reset(self) -> None:
        self.history.clear()
        self.filtered = None

    def update(self, value: float) -> float:
        value = float(value)
        if self.filtered is None:
            self.filtered = value
            self.history.append(value)
            return value

        if len(self.history) >= 3:
            center = median(self.history)
            if abs(value - center) > self.spike_threshold:
                return self.filtered

        self.filtered = self.alpha * value + (1.0 - self.alpha) * self.filtered
        self.history.append(value)
        return self.filtered


class FirstOrderLowPassFilter:
    def __init__(self, alpha: float = 0.35) -> None:
        self.alpha = self._clamp_alpha(alpha)
        self.filtered: float | None = None

    def reset(self, value: float | None = None) -> None:
        self.filtered = None if value is None else float(value)

    def update(self, value: float) -> float:
        value = float(value)
        if self.filtered is None:
            self.filtered = value
            return value
        self.filtered = self.alpha * value + (1.0 - self.alpha) * self.filtered
        return self.filtered

    def set_alpha(self, alpha: float) -> None:
        self.alpha = self._clamp_alpha(alpha)

    @staticmethod
    def _clamp_alpha(alpha: float) -> float:
        return max(0.001, min(1.0, float(alpha)))
