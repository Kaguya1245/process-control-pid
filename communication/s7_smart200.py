from __future__ import annotations

import struct
import time

from app.models import AppSettings, RawMeasurements
from communication.plc_client import PlcClient


class S7Smart200Client(PlcClient):
    """S7 client for Smart S7-200 V memory.

    Many S7-200/Smart mappings expose V memory as DB1 in S7 communication.
    The class is isolated so the mapping can be adjusted after现场 verification.
    """

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self._client = None
        self._connected = False

    def connect(self) -> None:
        try:
            import snap7
        except ImportError as exc:
            raise RuntimeError("缺少 python-snap7，请先安装 requirements.txt") from exc

        self._client = snap7.client.Client()
        try:
            self._client.set_param(3, int(self.settings.device.timeout_ms))
            self._client.set_param(4, int(self.settings.device.timeout_ms))
        except Exception:
            pass

        try:
            self._client.connect(
                self.settings.device.plc_ip,
                int(self.settings.device.rack),
                int(self.settings.device.slot),
                tcpport=int(self.settings.device.plc_port),
            )
        except TypeError:
            self._client.connect(
                self.settings.device.plc_ip,
                int(self.settings.device.rack),
                int(self.settings.device.slot),
            )
        self._connected = bool(self._client.get_connected())

        if self.settings.registers.use_inverter_start_pulse:
            self.pulse_inverter_start()

    def disconnect(self) -> None:
        if self._client:
            try:
                self._client.disconnect()
            finally:
                self._connected = False

    def is_connected(self) -> bool:
        if self._client:
            try:
                self._connected = bool(self._client.get_connected())
            except Exception:
                self._connected = False
        return self._connected

    def read_measurements(self) -> RawMeasurements:
        return RawMeasurements(
            flow_ma=self.read_vd_float(int(self.settings.registers.flow_vd_offset)),
            level_ma=self.read_vd_float(int(self.settings.registers.level_vd_offset)),
        )

    def write_output(self, value: float) -> None:
        self.write_vd_float(int(self.settings.registers.output_vd_offset), value)

    def read_q0_0(self) -> bool:
        byte_index, bit_index = self._parse_q_address(self.settings.registers.inverter_start_q)
        return self._read_output_bit(byte_index, bit_index)

    def write_q0_0(self, value: bool) -> None:
        byte_index, bit_index = self._parse_q_address(self.settings.registers.inverter_start_q)
        self._write_output_bit(byte_index, bit_index, bool(value))

    def read_vd_float(self, offset: int) -> float:
        self._ensure_connected()
        data = self._client.db_read(1, offset, 4)
        try:
            from snap7.util import get_real

            return float(get_real(data, 0))
        except Exception:
            return float(struct.unpack(">f", bytes(data))[0])

    def write_vd_float(self, offset: int, value: float) -> None:
        self._ensure_connected()
        data = bytearray(4)
        try:
            from snap7.util import set_real

            set_real(data, 0, float(value))
        except Exception:
            data[:] = struct.pack(">f", float(value))
        self._client.db_write(1, offset, data)

    def pulse_inverter_start(self) -> None:
        bit_address = self.settings.registers.inverter_start_q
        byte_index, bit_index = self._parse_q_address(bit_address)
        self._write_output_bit(byte_index, bit_index, False)
        time.sleep(0.1)
        self._write_output_bit(byte_index, bit_index, True)

    def _read_output_bit(self, byte_index: int, bit_index: int) -> bool:
        self._ensure_connected()
        try:
            from snap7.type import Areas
        except Exception:
            from snap7.types import Areas

        data = bytearray(self._client.read_area(Areas.PA, 0, byte_index, 1))
        return bool(data[0] & (1 << bit_index))

    def _write_output_bit(self, byte_index: int, bit_index: int, value: bool) -> None:
        self._ensure_connected()
        try:
            from snap7.type import Areas
        except Exception:
            from snap7.types import Areas

        data = bytearray(self._client.read_area(Areas.PA, 0, byte_index, 1))
        if value:
            data[0] |= 1 << bit_index
        else:
            data[0] &= ~(1 << bit_index)
        self._client.write_area(Areas.PA, 0, byte_index, data)

    @staticmethod
    def _parse_q_address(address: str) -> tuple[int, int]:
        raw = address.upper().replace("Q", "")
        byte_text, bit_text = raw.split(".")
        return int(byte_text), int(bit_text)

    def _ensure_connected(self) -> None:
        if not self.is_connected():
            raise ConnectionError("PLC 未连接")
