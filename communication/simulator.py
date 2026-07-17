from __future__ import annotations

import random

from app.models import AppSettings, RawMeasurements
from communication.plc_client import PlcClient
from control.engineering import engineering_to_ma


class SimulatedPlantClient(PlcClient):
    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.connected = False
        self.flow = 0.0
        self.level = 0.0
        self.output = settings.pid.manual_output
        self.disturbance = 0.0
        self.q0_0 = False

    def connect(self) -> None:
        self.connected = True

    def disconnect(self) -> None:
        self.connected = False

    def is_connected(self) -> bool:
        return self.connected

    def read_measurements(self) -> RawMeasurements:
        if not self.connected:
            raise ConnectionError("仿真设备未连接")
        low, high = self.settings.range.flow_l_min
        gain = (high - low) / 100.0
        target = low + gain * self.output + self.disturbance
        alpha = min(max(self.settings.pid.sample_time_s / 8.0, 0.02), 0.35)
        self.flow += alpha * (target - self.flow)
        self.flow += random.uniform(-0.03, 0.03)
        self.flow = max(low, min(high, self.flow))

        level_low, level_high = self.settings.range.level_cm
        level_target = level_low + (level_high - level_low) * min(max(self.output / 100.0, 0.0), 1.0)
        self.level += min(max(self.settings.pid.sample_time_s / 20.0, 0.01), 0.12) * (level_target - self.level)
        self.level += random.uniform(-0.02, 0.02)
        self.level = max(level_low, min(level_high, self.level))

        return RawMeasurements(
            flow_ma=engineering_to_ma(self.flow, low, high),
            level_ma=engineering_to_ma(self.level, level_low, level_high),
        )

    def write_output(self, value: float) -> None:
        if not self.connected:
            raise ConnectionError("仿真设备未连接")
        low, high = self.settings.range.output_percent
        self.output = max(low, min(high, value))

    def set_disturbance(self, disturbance: float) -> None:
        self.disturbance = disturbance

    def read_q0_0(self) -> bool:
        if not self.connected:
            raise ConnectionError("仿真设备未连接")
        return self.q0_0

    def write_q0_0(self, value: bool) -> None:
        if not self.connected:
            raise ConnectionError("仿真设备未连接")
        self.q0_0 = bool(value)
