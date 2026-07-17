from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import RawMeasurements


class PlcClient(ABC):
    @abstractmethod
    def connect(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def disconnect(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def is_connected(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def read_measurements(self) -> RawMeasurements:
        raise NotImplementedError

    def read_pv(self) -> float:
        return self.read_measurements().flow_ma

    @abstractmethod
    def write_output(self, value: float) -> None:
        raise NotImplementedError

    def read_q0_0(self) -> bool:
        raise NotImplementedError

    def write_q0_0(self, value: bool) -> None:
        raise NotImplementedError

    def pulse_inverter_start(self) -> None:
        return
