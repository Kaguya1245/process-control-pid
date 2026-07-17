from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from app.models import PidParams


MEMORY_FILE_NAME = "memery.json"
MEMORY_LIMIT = 5
DEFAULT_STEP_INITIAL_OUTPUT_PERCENT = 30.0
DEFAULT_STEP_SETPOINT_L_MIN = 5.0


def memory_path_for_mode(mode: str, workspace_root: Path | None = None) -> Path:
    root = workspace_root or Path.cwd() / "llm_workspace"
    return root / mode.lower() / MEMORY_FILE_NAME


def make_response_memory_entry(
    image_path: Path,
    params: PidParams,
    metrics: Any,
    reason: str,
    initial_output_percent: float | None = None,
    setpoint_l_min: float | None = None,
) -> dict[str, Any]:
    target_sp = getattr(metrics, "target_sp", DEFAULT_STEP_SETPOINT_L_MIN)
    return {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "image": str(image_path),
        "reason": reason,
        "step": {
            "initial_output_percent": float(
                DEFAULT_STEP_INITIAL_OUTPUT_PERCENT
                if initial_output_percent is None
                else initial_output_percent
            ),
            "setpoint_l_min": float(target_sp if setpoint_l_min is None else setpoint_l_min),
        },
        "pid": {
            "kp": float(params.kp),
            "ki": float(params.ki),
            "kd": float(params.kd),
            "integral_separation_threshold": float(params.integral_separation_threshold),
        },
        "performance": {
            "overshoot_l_min": float(metrics.overshoot_value),
            "overshoot_percent": float(metrics.overshoot_percent),
            "settling_time_s": (
                None if metrics.settling_time_s is None else float(metrics.settling_time_s)
            ),
        },
    }


def append_response_memory(memory_path: Path, entry: dict[str, Any], limit: int = MEMORY_LIMIT) -> None:
    memory_path.parent.mkdir(parents=True, exist_ok=True)
    rows = load_response_memory_from_path(memory_path)
    rows.append(entry)
    rows = rows[-max(1, int(limit)) :]
    memory_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def load_response_memory(mode: str, workspace_root: Path | None = None) -> list[dict[str, Any]]:
    return load_response_memory_from_path(memory_path_for_mode(mode, workspace_root))


def load_response_memory_from_path(memory_path: Path) -> list[dict[str, Any]]:
    if not memory_path.exists():
        return []
    try:
        data = json.loads(memory_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [_normalize_response_memory_entry(item) for item in data if isinstance(item, dict)]


def format_response_memory(memory: list[dict[str, Any]]) -> str:
    if not memory:
        return "[]"
    return json.dumps(memory, ensure_ascii=False, indent=2)


def _normalize_response_memory_entry(entry: dict[str, Any]) -> dict[str, Any]:
    row = dict(entry)
    step = row.get("step")
    if not isinstance(step, dict):
        step = {}
    row["step"] = {
        "initial_output_percent": _float_or_default(
            step.get("initial_output_percent"),
            DEFAULT_STEP_INITIAL_OUTPUT_PERCENT,
        ),
        "setpoint_l_min": _float_or_default(step.get("setpoint_l_min"), DEFAULT_STEP_SETPOINT_L_MIN),
    }
    return row


def _float_or_default(value: Any, default: float) -> float:
    try:
        if value is None or value == "":
            return float(default)
        return float(value)
    except (TypeError, ValueError):
        return float(default)
