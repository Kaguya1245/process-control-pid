from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class ControlMode(str, Enum):
    MANUAL = "manual"
    AUTO = "auto"


@dataclass
class DeviceSettings:
    mode: str = "simulator"
    plc_ip: str = "192.168.2.1"
    plc_port: int = 102
    local_ip: str = "192.168.2.100"
    local_port: int = 3000
    rack: int = 0
    slot: int = 1
    timeout_ms: int = 1000


@dataclass
class RegisterSettings:
    pv_vd_offset: int = 42
    flow_vd_offset: int = 42
    level_vd_offset: int = 50
    output_vd_offset: int = 708
    optional_pv_offsets: list[int] = field(default_factory=lambda: [42, 46, 50])
    inverter_start_q: str = "Q0.0"
    use_inverter_start_pulse: bool = False


@dataclass
class RangeSettings:
    flow_l_min: tuple[float, float] = (0.0, 33.33)
    level_cm: tuple[float, float] = (0.0, 50.0)
    electric_valve_flow_l_min: tuple[float, float] = (0.0, 33.33)
    inverter_flow_l_min: tuple[float, float] = (0.0, 75.0)
    output_percent: tuple[float, float] = (0.0, 100.0)


@dataclass
class PidSettings:
    kp: float = 1.0
    ki: float = 0.08
    kd: float = 0.0
    sample_time_s: float = 0.5
    integral_separation_threshold: float = 2.0
    output_min: float = 0.0
    output_max: float = 100.0
    manual_output: float = 20.0
    setpoint: float = 10.0
    input_filter_enabled: bool = False
    input_filter_alpha: float = 0.35


@dataclass
class AlarmSettings:
    pv_low: float = 0.0
    pv_high: float = 33.33


@dataclass
class LoggingSettings:
    enabled: bool = True
    directory: str = "logs"


@dataclass
class FilterSettings:
    enabled: bool = True
    median_window: int = 5
    ema_alpha: float = 0.35
    flow_spike_threshold_l_min: float = 0.8
    level_spike_threshold_cm: float = 1.2


@dataclass
class LlmSettings:
    agent_max_iterations: int = 5
    agent_initial_output_percent: float = 30.0
    agent_step_setpoint_l_min: float = 5.0
    agent_stable_max_pv_l_min: float = 3.25
    agent_stable_delta_l_min: float = 0.01


@dataclass
class ProjectSettings:
    title: str = "基于单回路流量的积分分离 PID 实时控制系统"
    student_name: str = "请填写姓名"
    class_name: str = "请填写专业班级"


@dataclass
class AppSettings:
    project: ProjectSettings = field(default_factory=ProjectSettings)
    device: DeviceSettings = field(default_factory=DeviceSettings)
    registers: RegisterSettings = field(default_factory=RegisterSettings)
    range: RangeSettings = field(default_factory=RangeSettings)
    pid: PidSettings = field(default_factory=PidSettings)
    alarm: AlarmSettings = field(default_factory=AlarmSettings)
    logging: LoggingSettings = field(default_factory=LoggingSettings)
    filtering: FilterSettings = field(default_factory=FilterSettings)
    llm: LlmSettings = field(default_factory=LlmSettings)


@dataclass
class PidParams:
    kp: float
    ki: float
    kd: float
    sample_time_s: float
    integral_separation_threshold: float
    output_min: float
    output_max: float


@dataclass
class RawMeasurements:
    flow_ma: float = 4.0
    level_ma: float = 4.0


@dataclass
class ProcessSnapshot:
    timestamp: datetime
    sp: float
    pv: float
    out: float
    mode: ControlMode
    connected: bool
    message: str = ""
    flow_raw_ma: float = 4.0
    level_raw_ma: float = 4.0
    level: float = 0.0
    q0_0: bool = False
    control_error: float = 0.0
    integral_active: bool = False
    settling_time_s: float | None = None
    overshoot_l_min: float = 0.0
    overshoot_percent: float = 0.0


@dataclass
class AlarmEvent:
    timestamp: datetime
    level: str
    source: str
    message: str
    active: bool = True
    acknowledged: bool = False
