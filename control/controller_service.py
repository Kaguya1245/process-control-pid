from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.models import AlarmEvent, AppSettings, ControlMode, PidParams, ProcessSnapshot
from app.qt_compat import QObject, QTimer, Signal, Slot
from app.settings import pid_params_from_settings, save_settings
from communication.plc_client import PlcClient
from control.engineering import ma_to_engineering
from control.integral_separation_pid import IntegralSeparationPid
from control.signal_filter import FirstOrderLowPassFilter, SpikeRejectingEmaFilter
from data.alarm_manager import AlarmManager
from data.auto_response_recorder import AutoResponseRecorder
from data.logger import CsvLogger


class ControllerService(QObject):
    snapshot_changed = Signal(object)
    alarms_changed = Signal(object)
    status_changed = Signal(str)
    running_changed = Signal(bool)
    ranges_changed = Signal()
    pid_params_changed = Signal(object)
    response_image_saved = Signal(object)

    def __init__(self, client: PlcClient, settings: AppSettings, config_path: Path | None = None) -> None:
        super().__init__()
        self.client = client
        self.settings = settings
        self.config_path = config_path or Path(__file__).resolve().parents[1] / "config" / "default_config.yaml"
        self.params = pid_params_from_settings(settings)
        self.pid = IntegralSeparationPid(self.params)
        self.alarm_manager = AlarmManager(settings.alarm)
        log_dir = Path(__file__).resolve().parents[1] / settings.logging.directory
        self.logger = CsvLogger(log_dir, settings.logging.enabled)
        self.auto_recorder = AutoResponseRecorder(settings.device.mode)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.mode = ControlMode.MANUAL
        self.sp = float(settings.pid.setpoint)
        self.manual_output = float(settings.pid.manual_output)
        self.last_pv = 0.0
        self.last_flow_raw_ma = 4.0
        self.last_level_raw_ma = 4.0
        self.last_level = 0.0
        self.flow_filter = self._make_filter(self._flow_spike_threshold_ma())
        self.level_filter = self._make_filter(self._level_spike_threshold_ma())
        self.pid_input_filter = FirstOrderLowPassFilter(settings.pid.input_filter_alpha)
        self.last_out = self.manual_output
        self.q0_0 = False
        self.last_message = "未连接"
        self._running = False
        self._last_snapshot: ProcessSnapshot | None = None

    @Slot()
    def connect_device(self) -> None:
        try:
            self.client.connect()
            self._sync_q0_0()
            self.last_message = "通信已连接"
            self.status_changed.emit(self.last_message)
        except Exception as exc:
            self.last_message = f"连接失败：{exc}"
            self.status_changed.emit(self.last_message)

    @Slot()
    def disconnect_device(self) -> None:
        self.stop()
        self.client.disconnect()
        self.last_message = "通信已断开"
        self.status_changed.emit(self.last_message)

    @Slot()
    def start(self) -> None:
        if not self.client.is_connected():
            self.connect_device()
        interval_ms = int(max(self.params.sample_time_s, 0.05) * 1000)
        self.timer.start(interval_ms)
        self.logger.start()
        self._running = True
        self.running_changed.emit(True)
        self.status_changed.emit("控制循环运行中")

    @Slot()
    def stop(self) -> None:
        self.timer.stop()
        image_path = self.auto_recorder.finish_if_active(self._last_snapshot, self.params)
        if image_path:
            self.response_image_saved.emit(image_path)
            self.status_changed.emit(f"自动模式响应曲线已保存：{image_path}")
        self.logger.stop()
        self._running = False
        self.running_changed.emit(False)
        self.status_changed.emit("控制循环已停止")

    def is_running(self) -> bool:
        return self._running

    def latest_snapshot(self) -> ProcessSnapshot | None:
        return self._last_snapshot

    def set_auto_response_context(self, initial_output_percent: float, setpoint_l_min: float) -> None:
        self.auto_recorder.set_step_context(initial_output_percent, setpoint_l_min)

    def set_mode(self, mode: ControlMode) -> None:
        if mode == self.mode:
            return
        if mode == ControlMode.AUTO:
            self.pid.track_manual_output(self.last_out, self.sp, self.last_pv)
        else:
            self.manual_output = self.last_out
        self.mode = mode
        self.status_changed.emit("自动模式" if mode == ControlMode.AUTO else "手动模式")

    def set_setpoint(self, value: float) -> None:
        self.sp = float(value)
        self.settings.pid.setpoint = self.sp

    def set_manual_output(self, value: float) -> None:
        self.manual_output = self._clamp(float(value), self.params.output_min, self.params.output_max)
        self.settings.pid.manual_output = self.manual_output

    def set_pid_params(self, params: PidParams) -> None:
        self.params = params
        self.pid.update_params(params)
        self.settings.pid.kp = float(params.kp)
        self.settings.pid.ki = float(params.ki)
        self.settings.pid.kd = float(params.kd)
        self.settings.pid.sample_time_s = float(params.sample_time_s)
        self.settings.pid.integral_separation_threshold = float(params.integral_separation_threshold)
        self.settings.pid.output_min = float(params.output_min)
        self.settings.pid.output_max = float(params.output_max)
        save_settings(self.settings, self.config_path)
        interval_ms = int(max(params.sample_time_s, 0.05) * 1000)
        if self.timer.isActive():
            self.timer.setInterval(interval_ms)
        self.pid_params_changed.emit(self.params)
        self._emit_current_snapshot("PID参数已更新")

    def set_pid_input_filter(self, enabled: bool, alpha: float) -> None:
        alpha = max(0.001, min(1.0, float(alpha)))
        was_enabled = bool(self.settings.pid.input_filter_enabled)
        self.settings.pid.input_filter_enabled = bool(enabled)
        self.settings.pid.input_filter_alpha = alpha
        self.pid_input_filter.set_alpha(alpha)
        if (not enabled) or (enabled and not was_enabled):
            self.pid_input_filter.reset(self.last_pv)
        save_settings(self.settings, self.config_path)
        self._emit_current_snapshot(f"PID输入低通滤波{'启用' if enabled else '禁用'}，alpha={alpha:.3f}")

    def set_alarm_limits(self, low: float, high: float) -> None:
        self.alarm_manager.update_limits(float(low), float(high))
        save_settings(self.settings, self.config_path)

    def toggle_q0_0(self) -> None:
        try:
            if not self.client.is_connected():
                self.client.connect()
            new_value = not self.q0_0
            self.client.write_q0_0(new_value)
            self.q0_0 = new_value
            self.status_changed.emit(f"Q0.0 已切换为 {'ON' if self.q0_0 else 'OFF'}")
            self._emit_current_snapshot("Q0.0 状态已切换")
        except Exception as exc:
            self.status_changed.emit(f"Q0.0 切换失败：{exc}")

    def set_pv_offset(self, offset: int) -> None:
        self.settings.registers.pv_vd_offset = int(offset)
        self.status_changed.emit(f"PV 寄存器切换为 VD{offset}")

    def update_conversion_ranges(
        self,
        flow_low: float,
        flow_high: float,
        level_low: float,
        level_high: float,
    ) -> None:
        if flow_low > flow_high:
            flow_low, flow_high = flow_high, flow_low
        if level_low > level_high:
            level_low, level_high = level_high, level_low
        self.settings.range.flow_l_min = (float(flow_low), float(flow_high))
        self.settings.range.electric_valve_flow_l_min = self.settings.range.flow_l_min
        self.settings.range.level_cm = (float(level_low), float(level_high))
        save_settings(self.settings, self.config_path)
        self.flow_filter.reset()
        self.level_filter.reset()
        self.flow_filter.spike_threshold = self._flow_spike_threshold_ma()
        self.level_filter.spike_threshold = self._level_spike_threshold_ma()
        self.last_pv = ma_to_engineering(self.last_flow_raw_ma, flow_low, flow_high)
        self.last_level = ma_to_engineering(self.last_level_raw_ma, level_low, level_high)
        self.ranges_changed.emit()
        snapshot = ProcessSnapshot(
            timestamp=datetime.now(),
            sp=self.sp,
            pv=self.last_pv,
            out=self.last_out,
            mode=self.mode,
            connected=self.client.is_connected(),
            message="转换量程已更新",
            flow_raw_ma=self.last_flow_raw_ma,
            level_raw_ma=self.last_level_raw_ma,
            level=self.last_level,
            q0_0=self.q0_0,
        )
        self._enrich_snapshot(snapshot)
        active_alarms = self.alarm_manager.evaluate(snapshot, self.params.output_min, self.params.output_max)
        self.snapshot_changed.emit(snapshot)
        self.alarms_changed.emit(active_alarms)
        self.status_changed.emit("流量/液位转换量程已保存并生效")

    def acknowledge_alarms(self) -> None:
        self.alarm_manager.acknowledge_all()
        self.alarms_changed.emit(list(self.alarm_manager.active.values()))

    def _tick(self) -> None:
        connected = self.client.is_connected()
        message = self.last_message
        try:
            if not connected:
                self.client.connect()
                connected = self.client.is_connected()
            raw = self.client.read_measurements()
            self._sync_q0_0()
            flow_raw_ma = self._filter_flow_raw(raw.flow_ma)
            level_raw_ma = self._filter_level_raw(raw.level_ma)
            self.last_flow_raw_ma = flow_raw_ma
            self.last_level_raw_ma = level_raw_ma
            pv = ma_to_engineering(flow_raw_ma, *self.settings.range.flow_l_min)
            level = ma_to_engineering(level_raw_ma, *self.settings.range.level_cm)
            self.last_pv = pv
            self.last_level = level
            pid_input_pv = self._filter_pid_input_pv(pv)

            if self.mode == ControlMode.AUTO:
                out = self.pid.compute(self.sp, pid_input_pv)
            else:
                out = self.manual_output
                self.pid.track_manual_output(out, self.sp, pid_input_pv)

            out = self._clamp(out, self.params.output_min, self.params.output_max)
            self.client.write_output(out)
            self.last_out = out
            message = "正常"
            self.last_message = message
        except Exception as exc:
            connected = False
            pv = self.last_pv
            level = self.last_level
            out = self.last_out
            message = f"通信/控制错误：{exc}"
            self.last_message = message
            self.status_changed.emit(message)

        snapshot = ProcessSnapshot(
            timestamp=datetime.now(),
            sp=self.sp,
            pv=pv,
            out=out,
            mode=self.mode,
            connected=connected,
            message=message,
            flow_raw_ma=self.last_flow_raw_ma,
            level_raw_ma=self.last_level_raw_ma,
            level=level,
            q0_0=self.q0_0,
        )
        self._enrich_snapshot(snapshot)
        self._last_snapshot = snapshot
        active_alarms: list[AlarmEvent] = self.alarm_manager.evaluate(
            snapshot,
            self.params.output_min,
            self.params.output_max,
        )
        self.logger.write(snapshot)
        image_path = self.auto_recorder.update(snapshot, self.params)
        self.snapshot_changed.emit(snapshot)
        self.alarms_changed.emit(active_alarms)
        if image_path:
            self.response_image_saved.emit(image_path)
            self.status_changed.emit(f"自动模式响应曲线已保存：{image_path}")

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        if low > high:
            low, high = high, low
        return max(low, min(high, value))

    def _sync_q0_0(self) -> None:
        try:
            self.q0_0 = bool(self.client.read_q0_0())
        except Exception:
            pass

    def _make_filter(self, threshold: float) -> SpikeRejectingEmaFilter:
        return SpikeRejectingEmaFilter(
            window=self.settings.filtering.median_window,
            alpha=self.settings.filtering.ema_alpha,
            spike_threshold=threshold,
        )

    def _filter_flow_raw(self, value: float) -> float:
        if not self.settings.filtering.enabled:
            return float(value)
        self.flow_filter.spike_threshold = self._flow_spike_threshold_ma()
        return self.flow_filter.update(value)

    def _filter_level_raw(self, value: float) -> float:
        if not self.settings.filtering.enabled:
            return float(value)
        self.level_filter.spike_threshold = self._level_spike_threshold_ma()
        return self.level_filter.update(value)

    def _filter_pid_input_pv(self, pv: float) -> float:
        self.pid_input_filter.set_alpha(self.settings.pid.input_filter_alpha)
        if not self.settings.pid.input_filter_enabled:
            self.pid_input_filter.reset(pv)
            return float(pv)
        return self.pid_input_filter.update(pv)

    def _flow_spike_threshold_ma(self) -> float:
        return self._engineering_delta_to_ma(
            self.settings.filtering.flow_spike_threshold_l_min,
            *self.settings.range.flow_l_min,
        )

    def _level_spike_threshold_ma(self) -> float:
        return self._engineering_delta_to_ma(
            self.settings.filtering.level_spike_threshold_cm,
            *self.settings.range.level_cm,
        )

    @staticmethod
    def _engineering_delta_to_ma(delta: float, range_low: float, range_high: float) -> float:
        span = abs(float(range_high) - float(range_low))
        if span <= 1e-9:
            return 0.05
        return max(0.02, abs(float(delta)) / span * 16.0)

    def _emit_current_snapshot(self, message: str) -> None:
        snapshot = ProcessSnapshot(
            timestamp=datetime.now(),
            sp=self.sp,
            pv=self.last_pv,
            out=self.last_out,
            mode=self.mode,
            connected=self.client.is_connected(),
            message=message,
            flow_raw_ma=self.last_flow_raw_ma,
            level_raw_ma=self.last_level_raw_ma,
            level=self.last_level,
            q0_0=self.q0_0,
        )
        self._enrich_snapshot(snapshot)
        self.snapshot_changed.emit(snapshot)

    def _enrich_snapshot(self, snapshot: ProcessSnapshot) -> None:
        snapshot.control_error = float(snapshot.sp) - float(snapshot.pv)
        snapshot.integral_active = bool(self.pid.state.integral_active)
        metrics = self.auto_recorder.current_metrics()
        if metrics is not None:
            snapshot.settling_time_s = metrics.settling_time_s
            snapshot.overshoot_l_min = metrics.overshoot_value
            snapshot.overshoot_percent = metrics.overshoot_percent
