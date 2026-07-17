from __future__ import annotations

from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any, TypeVar

import yaml

from app.models import (
    AlarmSettings,
    AppSettings,
    DeviceSettings,
    FilterSettings,
    LoggingSettings,
    LlmSettings,
    PidSettings,
    ProjectSettings,
    RangeSettings,
    RegisterSettings,
)

T = TypeVar("T")


def _coerce_dataclass(cls: type[T], data: dict[str, Any] | None) -> T:
    obj = cls()
    if not data:
        return obj
    for item in fields(obj):
        if item.name not in data:
            continue
        value = data[item.name]
        current = getattr(obj, item.name)
        if is_dataclass(current) and isinstance(value, dict):
            setattr(obj, item.name, _coerce_dataclass(type(current), value))
        elif isinstance(current, tuple) and isinstance(value, list):
            setattr(obj, item.name, tuple(value))
        else:
            setattr(obj, item.name, value)
    return obj


def load_settings(path: Path) -> AppSettings:
    if not path.exists():
        settings = AppSettings()
        settings.config_path = path
        return settings
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    range_raw = raw.get("range") or {}
    if "flow_l_min" not in range_raw and "electric_valve_flow_l_min" in range_raw:
        range_raw["flow_l_min"] = range_raw["electric_valve_flow_l_min"]

    settings = AppSettings(
        project=_coerce_dataclass(ProjectSettings, raw.get("project")),
        device=_coerce_dataclass(DeviceSettings, raw.get("device")),
        registers=_coerce_dataclass(RegisterSettings, raw.get("registers")),
        range=_coerce_dataclass(RangeSettings, range_raw),
        pid=_coerce_dataclass(PidSettings, raw.get("pid")),
        alarm=_coerce_dataclass(AlarmSettings, raw.get("alarm")),
        logging=_coerce_dataclass(LoggingSettings, raw.get("logging")),
        filtering=_coerce_dataclass(FilterSettings, raw.get("filtering")),
        llm=_coerce_dataclass(LlmSettings, raw.get("llm")),
    )
    settings.config_path = path
    return settings


def pid_params_from_settings(settings: AppSettings):
    from app.models import PidParams

    pid = settings.pid
    return PidParams(
        kp=float(pid.kp),
        ki=float(pid.ki),
        kd=float(pid.kd),
        sample_time_s=max(float(pid.sample_time_s), 0.05),
        integral_separation_threshold=max(float(pid.integral_separation_threshold), 0.0),
        output_min=float(pid.output_min),
        output_max=float(pid.output_max),
    )


def save_settings(settings: AppSettings, path: Path | None = None) -> None:
    path = path or getattr(settings, "config_path", None)
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(_dataclass_to_dict(settings), fh, allow_unicode=True, sort_keys=False)


def _dataclass_to_dict(obj: Any) -> Any:
    if is_dataclass(obj):
        return {item.name: _dataclass_to_dict(getattr(obj, item.name)) for item in fields(obj)}
    if isinstance(obj, tuple):
        return [_dataclass_to_dict(item) for item in obj]
    if isinstance(obj, list):
        return [_dataclass_to_dict(item) for item in obj]
    return obj
