from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.models import ControlMode, PidParams, ProcessSnapshot
from data.response_memory import append_response_memory, make_response_memory_entry, memory_path_for_mode


@dataclass(frozen=True)
class ResponseMetrics:
    target_sp: float
    initial_pv: float
    overshoot_value: float
    overshoot_percent: float
    settling_time_s: float | None
    band_low: float
    band_high: float
    band_width: float


@dataclass
class AutoResponseRecorder:
    mode_name: str
    root_dir: Path = field(default_factory=lambda: Path.cwd() / "llm_workspace")
    target_seconds: float = 100.0

    active: bool = False
    completed_current_auto: bool = False
    start_time: datetime | None = None
    rows: list[tuple[float, float, float]] = field(default_factory=list)
    step_initial_output_percent: float | None = None
    step_setpoint_l_min: float | None = None
    active_initial_output_percent: float | None = None
    active_setpoint_l_min: float | None = None
    last_manual_output_percent: float | None = None

    def set_step_context(self, initial_output_percent: float, setpoint_l_min: float) -> None:
        self.step_initial_output_percent = float(initial_output_percent)
        self.step_setpoint_l_min = float(setpoint_l_min)

    def current_metrics(self) -> ResponseMetrics | None:
        if not self.rows:
            return None
        times = [row[0] for row in self.rows]
        sp_values = [row[1] for row in self.rows]
        pv_values = [row[2] for row in self.rows]
        return calculate_response_metrics(times, sp_values, pv_values)

    def update(self, snapshot: ProcessSnapshot, params: PidParams) -> Path | None:
        if snapshot.mode == ControlMode.AUTO:
            if not self.active and not self.completed_current_auto:
                self._start(snapshot)

            if self.active:
                elapsed = self._elapsed(snapshot)
                self.rows.append((elapsed, snapshot.sp, snapshot.pv))
                if elapsed >= self.target_seconds:
                    return self._finish(snapshot, params, reason="100s")
            return None

        if self.active:
            return self._finish(snapshot, params, reason="auto_off")

        self.last_manual_output_percent = float(snapshot.out)
        self.completed_current_auto = False
        return None

    def finish_if_active(self, snapshot: ProcessSnapshot | None, params: PidParams) -> Path | None:
        if not self.active:
            return None
        if snapshot is None:
            return None
        return self._finish(snapshot, params, reason="stopped")

    def _start(self, snapshot: ProcessSnapshot) -> None:
        self.active = True
        self.completed_current_auto = False
        self.start_time = snapshot.timestamp
        self.rows = []
        self.active_initial_output_percent = (
            self.step_initial_output_percent
            if self.step_initial_output_percent is not None
            else self.last_manual_output_percent
        )
        self.active_setpoint_l_min = (
            self.step_setpoint_l_min if self.step_setpoint_l_min is not None else float(snapshot.sp)
        )

    def _elapsed(self, snapshot: ProcessSnapshot) -> float:
        if self.start_time is None:
            return 0.0
        return max(0.0, (snapshot.timestamp - self.start_time).total_seconds())

    def _finish(self, snapshot: ProcessSnapshot, params: PidParams, reason: str) -> Path | None:
        if not self.rows:
            self.rows.append((0.0, snapshot.sp, snapshot.pv))
        path = self._save_plot(params, reason)
        self.active = False
        self.completed_current_auto = True
        self.step_initial_output_percent = None
        self.step_setpoint_l_min = None
        self.active_initial_output_percent = None
        self.active_setpoint_l_min = None
        return path

    def _save_plot(self, params: PidParams, reason: str) -> Path:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False

        out_dir = self.root_dir / self.mode_name.lower()
        out_dir.mkdir(parents=True, exist_ok=True)
        filename = f"auto_response_{datetime.now():%Y%m%d_%H%M%S}_{reason}.png"
        path = out_dir / filename

        times = [row[0] for row in self.rows]
        sp_values = [row[1] for row in self.rows]
        pv_values = [row[2] for row in self.rows]

        fig, ax = plt.subplots(figsize=(10, 6), dpi=150)
        ax.plot(times, sp_values, label="SP", color="#1c7ed6", linewidth=2)
        ax.plot(times, pv_values, label="PV", color="#2b8a3e", linewidth=2)
        metrics = calculate_response_metrics(times, sp_values, pv_values)
        ax.axhspan(metrics.band_low, metrics.band_high, color="#1c7ed6", alpha=0.08, label="5% error band")
        ax.axhline(metrics.band_low, color="#1c7ed6", linestyle="--", linewidth=0.9, alpha=0.55)
        ax.axhline(metrics.band_high, color="#1c7ed6", linestyle="--", linewidth=0.9, alpha=0.55)
        ax.set_title("SP/PV Auto Mode Response")
        ax.set_xlabel("Time (s)")
        ax.set_ylabel("Flow (L/min)")
        ax.grid(True, alpha=0.3)
        ax.legend(loc="upper right")

        settling_text = (
            f"{metrics.settling_time_s:.2f} s" if metrics.settling_time_s is not None else "not settled"
        )
        metric_note = (
            f"Initial valve={self._initial_output_for_memory():.3g}%\n"
            f"Target SP={metrics.target_sp:.3g} L/min\n"
            f"5% band=[{metrics.band_low:.3g}, {metrics.band_high:.3g}] L/min\n"
            f"Overshoot={metrics.overshoot_value:.3g} L/min ({metrics.overshoot_percent:.2f}%)\n"
            f"Settling time={settling_text}"
        )
        ax.text(
            0.02,
            0.97,
            metric_note,
            transform=ax.transAxes,
            fontsize=9,
            va="top",
            ha="left",
            bbox={"boxstyle": "round,pad=0.35", "facecolor": "white", "edgecolor": "#ced4da", "alpha": 0.88},
        )

        note = (
            "Controller: Integral Separation PID\n"
            f"Kp={params.kp:.4g}, Ki={params.ki:.4g}, Kd={params.kd:.4g}, "
            f"T={params.sample_time_s:.4g}s\n"
            f"Integral separation threshold={params.integral_separation_threshold:.4g} L/min\n"
            f"Output range=[{params.output_min:.4g}, {params.output_max:.4g}]%"
        )
        fig.text(0.02, 0.02, note, fontsize=9, va="bottom", ha="left")
        fig.tight_layout(rect=(0, 0.16, 1, 1))
        fig.savefig(path)
        plt.close(fig)
        append_response_memory(
            memory_path_for_mode(self.mode_name, self.root_dir),
            make_response_memory_entry(
                path,
                params,
                metrics,
                reason,
                initial_output_percent=self._initial_output_for_memory(),
                setpoint_l_min=self._setpoint_for_memory(metrics),
            ),
        )
        return path

    def _initial_output_for_memory(self) -> float:
        if self.active_initial_output_percent is not None:
            return float(self.active_initial_output_percent)
        if self.last_manual_output_percent is not None:
            return float(self.last_manual_output_percent)
        return 30.0

    def _setpoint_for_memory(self, metrics: ResponseMetrics) -> float:
        if self.active_setpoint_l_min is not None:
            return float(self.active_setpoint_l_min)
        return float(metrics.target_sp)


def calculate_response_metrics(
    times: list[float], sp_values: list[float], pv_values: list[float]
) -> ResponseMetrics:
    if not times or not sp_values or not pv_values:
        return ResponseMetrics(0.0, 0.0, 0.0, 0.0, None, -0.05, 0.05, 0.05)

    target_sp = float(sp_values[-1])
    initial_pv = float(pv_values[0])
    step_amplitude = target_sp - initial_pv
    direction = 1.0 if step_amplitude >= 0 else -1.0

    deviations_beyond_target = [direction * (float(pv) - target_sp) for pv in pv_values]
    overshoot_value = max(0.0, max(deviations_beyond_target))
    denominator = abs(step_amplitude) if abs(step_amplitude) > 1e-9 else max(abs(target_sp), 1.0)
    overshoot_percent = overshoot_value / denominator * 100.0

    band_width = abs(target_sp) * 0.05
    if band_width <= 1e-9:
        band_width = abs(step_amplitude) * 0.05
    if band_width <= 1e-9:
        band_width = 0.05
    band_low = target_sp - band_width
    band_high = target_sp + band_width

    settling_time_s: float | None = None
    for index, time_s in enumerate(times):
        remaining = pv_values[index:]
        if all(band_low <= float(pv) <= band_high for pv in remaining):
            settling_time_s = float(time_s)
            break

    return ResponseMetrics(
        target_sp=target_sp,
        initial_pv=initial_pv,
        overshoot_value=overshoot_value,
        overshoot_percent=overshoot_percent,
        settling_time_s=settling_time_s,
        band_low=band_low,
        band_high=band_high,
        band_width=band_width,
    )
