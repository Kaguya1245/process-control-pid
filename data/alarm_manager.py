from __future__ import annotations

from datetime import datetime

from app.models import AlarmEvent, AlarmSettings, ProcessSnapshot


class AlarmManager:
    def __init__(self, settings: AlarmSettings) -> None:
        self.settings = settings
        self.active: dict[str, AlarmEvent] = {}
        self.history: list[AlarmEvent] = []

    def update_limits(self, pv_low: float, pv_high: float) -> None:
        if pv_low > pv_high:
            pv_low, pv_high = pv_high, pv_low
        self.settings.pv_low = pv_low
        self.settings.pv_high = pv_high

    def evaluate(self, snapshot: ProcessSnapshot, output_min: float, output_max: float) -> list[AlarmEvent]:
        now = snapshot.timestamp
        self._set_alarm(
            key="comm",
            active=not snapshot.connected,
            event=AlarmEvent(now, "高", "通信", "PLC 通信断开或读取失败"),
        )
        self._set_alarm(
            key="pv_high",
            active=snapshot.pv > self.settings.pv_high,
            event=AlarmEvent(now, "高", "PV", f"流量高于上限 {self.settings.pv_high:.2f} L/min"),
        )
        self._set_alarm(
            key="pv_low",
            active=snapshot.pv < self.settings.pv_low,
            event=AlarmEvent(now, "高", "PV", f"流量低于下限 {self.settings.pv_low:.2f} L/min"),
        )
        eps = 1e-6
        self._set_alarm(
            key="out_high",
            active=snapshot.out >= output_max - eps,
            event=AlarmEvent(now, "中", "OUT", "控制输出达到上限"),
        )
        self._set_alarm(
            key="out_low",
            active=snapshot.out <= output_min + eps,
            event=AlarmEvent(now, "中", "OUT", "控制输出达到下限"),
        )
        return list(self.active.values())

    def acknowledge_all(self) -> None:
        for event in self.active.values():
            event.acknowledged = True

    def _set_alarm(self, key: str, active: bool, event: AlarmEvent) -> None:
        if active:
            if key not in self.active:
                self.active[key] = event
                self.history.append(event)
            return

        old = self.active.pop(key, None)
        if old:
            old.active = False

