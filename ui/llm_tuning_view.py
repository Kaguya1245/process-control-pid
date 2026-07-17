from __future__ import annotations

import json
import time
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.models import AppSettings, ControlMode, PidParams, ProcessSnapshot
from app.settings import save_settings
from app.qt_compat import (
    QAbstractItemView,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPixmap,
    QPushButton,
    QTimer,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    Qt,
    QVBoxLayout,
    QWidget,
    Signal,
)
from control.controller_service import ControllerService
from data.pid_tuning_llm import (
    ResponseJudgement,
    TuningResult,
    judge_response_satisfaction,
    latest_response_image,
    tune_pid_from_image,
)
from data.response_memory import load_response_memory


@dataclass
class TuningTableRecord:
    time: str
    image_path: Path
    old_params: PidParams
    new_params: PidParams | None = None
    raw_text: str = ""
    reason: str = ""


class LlmTuningView(QWidget):
    tuning_finished = Signal(object)
    tuning_failed = Signal(str)
    agent_iteration_finished = Signal(object)
    agent_failed = Signal(str)
    AGENT_STABLE_SECONDS = 2.0
    AGENT_STABLE_THRESHOLD = 0.01
    AGENT_STABLE_MAX_PV = 3.25
    AGENT_STABLE_WINDOW_MARGIN = 0.75
    AGENT_OUTPUT_HOLD_SECONDS = 10.0
    AGENT_OUTPUT_HOLD_TOLERANCE = 0.2
    MANUAL_TUNING_STRATEGIES = [
        (
            "1. 保守调参",
            "手动调参策略：保守调参。请小幅调整 Kp、Ki、Kd 和积分分离阈值，优先保证闭环稳定，避免输出突变、振荡和过大的参数跳变。",
        ),
        (
            "2. 快速响应",
            "手动调参策略：快速响应。请优先缩短上升时间和调节时间，在不过度振荡的前提下提高响应速度。",
        ),
        (
            "3. 低超调",
            "手动调参策略：低超调。请优先降低或消除超调，允许响应速度适当变慢，避免 PV 明显越过 SP。",
        ),
        (
            "4. 低输出波动",
            "手动调参策略：低输出波动。请优先降低 OUT 曲线波动和阀门频繁动作，保持控制输出平滑，同时兼顾稳态误差。",
        ),
    ]

    def __init__(self, service: ControllerService, settings: AppSettings) -> None:
        super().__init__()
        self.service = service
        self.settings = settings
        self.results: list[TuningResult] = []
        self.result_times: list[str] = []
        self.records: list[TuningTableRecord] = []
        self.pending_result: TuningResult | None = None
        self.history_path = Path.cwd() / "llm_workspace" / self.settings.device.mode.lower() / "pid_tuning_history.json"
        self.latest_snapshot: ProcessSnapshot | None = None
        self.agent_active = False
        self.agent_iteration = 0
        self.agent_max_iterations = max(1, int(getattr(self.settings.llm, "agent_max_iterations", 5)))
        self.agent_phase = ""
        self.agent_samples: list[tuple[float, float]] = []
        self.agent_response_started_at = 0.0
        self.agent_wait_image_started_at = 0.0
        self.agent_last_stability_status_at = 0.0
        self.agent_output_hold_started_at = 0.0
        self.agent_timer = QTimer(self)
        self.agent_timer.setInterval(250)
        self.agent_timer.timeout.connect(self._agent_tick)

        self.setObjectName("pageRoot")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top_card = QFrame()
        top_card.setObjectName("infoCard")
        top_card_layout = QHBoxLayout(top_card)
        top_card_layout.setContentsMargins(14, 12, 14, 12)
        self.current_label = QLabel()
        self.current_label.hide()
        self.pid_value_labels: dict[str, QLabel] = {}
        top_card_layout.addWidget(self._current_params_card(), stretch=1)
        self.refresh_button = QPushButton("刷新最新图片")
        self.refresh_button.setObjectName("secondaryButton")
        self.tune_button = QPushButton("调用大模型调优")
        self.tune_button.setObjectName("primaryButton")
        self.agent_button = QPushButton("Agent自动调参")
        self.agent_button.setObjectName("secondaryButton")
        self.apply_button = QPushButton("应用选中参数")
        self.apply_button.setObjectName("secondaryButton")
        self.apply_button.setEnabled(False)
        top.addStretch()
        top.addWidget(self.refresh_button)
        top.addWidget(self.tune_button)
        top.addWidget(self.agent_button)
        top.addWidget(self.apply_button)
        top_card_layout.addLayout(top)
        layout.addWidget(top_card)

        target_card = QFrame()
        target_card.setObjectName("targetCard")
        target_layout = QVBoxLayout(target_card)
        target_layout.setContentsMargins(14, 10, 14, 10)
        self.requirement_text = QTextEdit()
        self.requirement_text.setPlaceholderText("输入调参要求，例如：尽量减小超调；100s 内稳定；稳态误差小于 2%；避免输出剧烈振荡。")
        self.requirement_text.setPlainText("目标：100s 内稳定，稳态误差小于 2%，尽量减小超调并避免控制输出剧烈振荡。")
        self.requirement_text.setMaximumHeight(90)
        target_title = QLabel("调参目标")
        target_title.setObjectName("sectionTitle")
        target_layout.addWidget(target_title)
        target_layout.addWidget(self.requirement_text)
        target_layout.addWidget(self._agent_step_config_card())
        layout.addWidget(target_card)

        middle = QHBoxLayout()
        self.image_label = QLabel("尚未选择图片")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumSize(520, 360)
        self.image_label.setObjectName("imagePreview")
        self.output_text = QTextEdit()
        self.output_text.setReadOnly(True)
        self.output_text.setObjectName("pathInfo")
        self.output_text.setPlaceholderText("大模型输出会显示在这里")
        middle.addWidget(self.image_label, stretch=2)
        middle.addWidget(self.output_text, stretch=1)
        layout.addLayout(middle, stretch=1)

        self.table = QTableWidget(0, 13)
        self.table.setHorizontalHeaderLabels(
            [
                "时间",
                "图片",
                "旧Kp",
                "旧Ki",
                "旧Kd",
                "旧T",
                "旧阈值",
                "新Kp",
                "新Ki",
                "新Kd",
                "新T",
                "新阈值",
                "说明",
            ]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        self.table.setObjectName("tuningTable")
        layout.addWidget(self.table, stretch=1)

        self.refresh_button.clicked.connect(self.refresh_latest_image)
        self.tune_button.clicked.connect(self.start_tuning)
        self.agent_button.clicked.connect(self.toggle_agent_tuning)
        self.apply_button.clicked.connect(self.apply_selected)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.tuning_finished.connect(self._on_tuning_finished)
        self.tuning_failed.connect(self._on_tuning_failed)
        self.agent_iteration_finished.connect(self._on_agent_iteration_finished)
        self.agent_failed.connect(self._on_agent_failed)
        self.service.snapshot_changed.connect(self._on_snapshot)
        self.service.pid_params_changed.connect(lambda _params: self.refresh_current_params())
        self.service.response_image_saved.connect(self._on_response_image_saved)
        self.refresh_current_params()
        self._load_history()
        self.refresh_latest_image()

    def _current_params_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("inlineParams")
        grid = QGridLayout(card)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        items = [
            ("kp", "Kp"),
            ("ki", "Ki"),
            ("kd", "Kd"),
            ("t", "T"),
            ("sep", "积分分离阈值"),
        ]
        for col, (key, title) in enumerate(items):
            box = QFrame()
            box.setObjectName("miniParamCard")
            v = QVBoxLayout(box)
            v.setContentsMargins(10, 6, 10, 6)
            name = QLabel(title)
            name.setObjectName("fieldName")
            value = QLabel("--")
            value.setObjectName("metricValue")
            self.pid_value_labels[key] = value
            v.addWidget(name)
            v.addWidget(value)
            grid.addWidget(box, 0, col)
        return card

    def _agent_step_config_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("miniParamCard")
        grid = QGridLayout(card)
        grid.setContentsMargins(10, 8, 10, 8)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)

        title = QLabel("Agent阶跃参数")
        title.setObjectName("sectionTitle")
        self.agent_initial_output = QDoubleSpinBox()
        self.agent_initial_output.setRange(0.0, 100.0)
        self.agent_initial_output.setDecimals(1)
        self.agent_initial_output.setSingleStep(1.0)
        self.agent_initial_output.setSuffix(" %")
        self.agent_initial_output.setValue(self._clamp_float(self.settings.llm.agent_initial_output_percent, 0.0, 100.0))
        self.agent_initial_output.setAlignment(Qt.AlignRight)
        self.agent_initial_output.setObjectName("numericInput")

        flow_low, flow_high = self.settings.range.flow_l_min
        self.agent_step_sp = QDoubleSpinBox()
        self.agent_step_sp.setRange(float(flow_low), float(flow_high))
        self.agent_step_sp.setDecimals(2)
        self.agent_step_sp.setSingleStep(0.1)
        self.agent_step_sp.setSuffix(" L/min")
        self.agent_step_sp.setValue(
            self._clamp_float(self.settings.llm.agent_step_setpoint_l_min, float(flow_low), float(flow_high))
        )
        self.agent_step_sp.setAlignment(Qt.AlignRight)
        self.agent_step_sp.setObjectName("numericInput")

        self.agent_stable_max_pv = QDoubleSpinBox()
        self.agent_stable_max_pv.setRange(0.0, 100.0)
        self.agent_stable_max_pv.setDecimals(3)
        self.agent_stable_max_pv.setSingleStep(0.05)
        self.agent_stable_max_pv.setSuffix(" L/min")
        self.agent_stable_max_pv.setValue(
            self._clamp_float(self.settings.llm.agent_stable_max_pv_l_min, 0.0, 100.0)
        )
        self.agent_stable_max_pv.setAlignment(Qt.AlignRight)
        self.agent_stable_max_pv.setObjectName("numericInput")

        self.agent_stable_delta = QDoubleSpinBox()
        self.agent_stable_delta.setRange(0.0, 10.0)
        self.agent_stable_delta.setDecimals(3)
        self.agent_stable_delta.setSingleStep(0.005)
        self.agent_stable_delta.setSuffix(" L/min")
        self.agent_stable_delta.setValue(
            self._clamp_float(self.settings.llm.agent_stable_delta_l_min, 0.0, 10.0)
        )
        self.agent_stable_delta.setAlignment(Qt.AlignRight)
        self.agent_stable_delta.setObjectName("numericInput")

        grid.addWidget(title, 0, 0, 1, 4)
        grid.addWidget(QLabel("响应前阀门开度"), 1, 0)
        grid.addWidget(self.agent_initial_output, 1, 1)
        grid.addWidget(QLabel("阶跃设定值 SP"), 1, 2)
        grid.addWidget(self.agent_step_sp, 1, 3)
        grid.addWidget(QLabel("稳定PV上限"), 2, 0)
        grid.addWidget(self.agent_stable_max_pv, 2, 1)
        grid.addWidget(QLabel("2s波动上限"), 2, 2)
        grid.addWidget(self.agent_stable_delta, 2, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        self.agent_initial_output.valueChanged.connect(lambda _value: self._save_agent_step_config())
        self.agent_step_sp.valueChanged.connect(lambda _value: self._save_agent_step_config())
        self.agent_stable_max_pv.valueChanged.connect(lambda _value: self._save_agent_step_config())
        self.agent_stable_delta.valueChanged.connect(lambda _value: self._save_agent_step_config())
        return card

    def _set_agent_step_inputs_enabled(self, enabled: bool) -> None:
        if hasattr(self, "agent_initial_output"):
            self.agent_initial_output.setEnabled(enabled)
            self.agent_step_sp.setEnabled(enabled)
            self.agent_stable_max_pv.setEnabled(enabled)
            self.agent_stable_delta.setEnabled(enabled)

    def _agent_stable_max_pv(self) -> float:
        if hasattr(self, "agent_stable_max_pv"):
            return float(self.agent_stable_max_pv.value())
        return float(self.AGENT_STABLE_MAX_PV)

    def _agent_stable_delta(self) -> float:
        if hasattr(self, "agent_stable_delta"):
            return float(self.agent_stable_delta.value())
        return float(self.AGENT_STABLE_THRESHOLD)

    def _save_agent_step_config(self) -> None:
        self.settings.llm.agent_initial_output_percent = float(self.agent_initial_output.value())
        self.settings.llm.agent_step_setpoint_l_min = float(self.agent_step_sp.value())
        self.settings.llm.agent_stable_max_pv_l_min = float(self.agent_stable_max_pv.value())
        self.settings.llm.agent_stable_delta_l_min = float(self.agent_stable_delta.value())
        save_settings(self.settings, self.service.config_path)

    @staticmethod
    def _clamp_float(value: float, low: float, high: float) -> float:
        if low > high:
            low, high = high, low
        return max(low, min(high, float(value)))

    def refresh_current_params(self) -> None:
        p = self.service.params
        self.current_label.setText(
            f"当前PID：Kp={p.kp:.4g}, Ki={p.ki:.4g}, Kd={p.kd:.4g}, "
            f"T={p.sample_time_s:.4g}s, 积分分离阈值={p.integral_separation_threshold:.4g}"
        )
        if hasattr(self, "pid_value_labels"):
            values = {
                "kp": f"{p.kp:.4g}",
                "ki": f"{p.ki:.4g}",
                "kd": f"{p.kd:.4g}",
                "t": f"{p.sample_time_s:.4g}s",
                "sep": f"{p.integral_separation_threshold:.4g}",
            }
            for key, value in values.items():
                self.pid_value_labels[key].setText(value)

    def refresh_latest_image(self) -> None:
        try:
            path = latest_response_image(self.settings.device.mode)
            self._show_image(path)
            self.output_text.setPlainText(f"最新图片：{path}")
        except Exception as exc:
            self.image_label.setText(str(exc))
            self.output_text.setPlainText(str(exc))

    def start_tuning(self) -> None:
        try:
            image_path = latest_response_image(self.settings.device.mode)
        except Exception as exc:
            self.output_text.setPlainText(str(exc))
            return
        strategy_requirement = self._select_manual_tuning_strategy()
        if strategy_requirement is None:
            return

        current = PidParams(
            kp=self.service.params.kp,
            ki=self.service.params.ki,
            kd=self.service.params.kd,
            sample_time_s=self.service.params.sample_time_s,
            integral_separation_threshold=self.service.params.integral_separation_threshold,
            output_min=self.service.params.output_min,
            output_max=self.service.params.output_max,
        )
        self.tune_button.setEnabled(False)
        self.output_text.setPlainText("正在调用大模型调优，请等待...")
        self._show_image(image_path)
        extra_requirement = self._build_manual_tuning_requirement(
            self.requirement_text.toPlainText(),
            strategy_requirement,
        )
        response_memory = load_response_memory(self.settings.device.mode)

        def worker() -> None:
            try:
                result = tune_pid_from_image(image_path, current, extra_requirement, response_memory)
                self.tuning_finished.emit(result)
            except Exception as exc:
                self.tuning_failed.emit(str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _select_manual_tuning_strategy(self) -> str | None:
        dialog = QDialog(self)
        dialog.setWindowTitle("选择大模型调参策略")
        dialog.setModal(True)
        selected: dict[str, str | None] = {"requirement": None}
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        title = QLabel("请选择本次手动大模型调参策略")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        hint = QLabel("所选策略会追加到本次提示词中；Agent自动调参不使用该弹窗。")
        hint.setObjectName("fieldName")
        layout.addWidget(hint)

        def choose(requirement: str) -> None:
            selected["requirement"] = requirement
            dialog.accept()

        for label, requirement in self.MANUAL_TUNING_STRATEGIES:
            button = QPushButton(label)
            button.setObjectName("secondaryButton")
            button.setMinimumHeight(36)
            button.clicked.connect(lambda _checked=False, req=requirement: choose(req))
            layout.addWidget(button)

        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.clicked.connect(dialog.reject)
        layout.addWidget(cancel_button)

        result = dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()
        if result != QDialog.Accepted:
            return None
        return selected["requirement"]

    @staticmethod
    def _build_manual_tuning_requirement(base_requirement: str, strategy_requirement: str) -> str:
        parts = [base_requirement.strip(), strategy_requirement.strip()]
        return "\n\n".join(part for part in parts if part)

    def apply_selected(self) -> None:
        result = self._selected_result()
        if result is None:
            return
        self.service.set_pid_params(result.new_params)
        self.refresh_current_params()
        source = "新 PID 参数" if self._selected_record_has_new_params() else "旧 PID 参数"
        self.output_text.append(f"\n已应用选中行的{source}。")

    def toggle_agent_tuning(self) -> None:
        if self.agent_active:
            self._finish_agent("Agent自动调参已手动停止。")
            return
        self.start_agent_tuning()

    def start_agent_tuning(self) -> None:
        initial_output = self.agent_initial_output.value()
        step_sp = self.agent_step_sp.value()
        stable_max_pv = self._agent_stable_max_pv()
        stable_delta = self._agent_stable_delta()
        self.agent_active = True
        self.agent_iteration = 0
        self.agent_button.setText("停止Agent自动调参")
        self.refresh_button.setEnabled(False)
        self.tune_button.setEnabled(False)
        self.apply_button.setEnabled(False)
        self._set_agent_step_inputs_enabled(False)
        self.output_text.setPlainText(
            f"Agent自动调参启动，最大循环次数：{self.agent_max_iterations}。\n"
            f"步骤：阀门开度重置为{initial_output:.1f}%，等待PV低于{stable_max_pv:.3f} L/min且稳定；"
            f"稳定判据为{self.AGENT_STABLE_SECONDS:.0f}s内PV波动<{stable_delta:.3f} L/min；"
            f"阀门实际开度需在设定值±{self.AGENT_OUTPUT_HOLD_TOLERANCE:.1f}%内连续保持"
            f"{self.AGENT_OUTPUT_HOLD_SECONDS:.0f}s；"
            f"SP设为{step_sp:.2f} L/min；自动模式运行101s；"
            "调用大模型判断并按需调参。"
        )
        try:
            if not self.service.is_running():
                self.service.start()
        except Exception as exc:
            self._finish_agent(f"Agent自动调参启动失败：{exc}")
            return
        self._start_agent_iteration()

    def _start_agent_iteration(self) -> None:
        if not self.agent_active:
            return
        if self.agent_iteration >= self.agent_max_iterations:
            self._finish_agent("Agent自动调参达到最大循环次数，流程结束。")
            return
        self.agent_iteration += 1
        self.agent_phase = "stabilizing"
        self.agent_samples = []
        self.agent_response_started_at = 0.0
        self.agent_wait_image_started_at = 0.0
        self.agent_last_stability_status_at = 0.0
        self.agent_output_hold_started_at = 0.0
        initial_output = self.agent_initial_output.value()
        stable_max_pv = self._agent_stable_max_pv()
        stable_delta = self._agent_stable_delta()
        self.service.set_mode(ControlMode.MANUAL)
        self.service.set_manual_output(initial_output)
        self.output_text.append(
            f"\n第 {self.agent_iteration}/{self.agent_max_iterations} 轮："
            f"阀门开度已设为{initial_output:.1f}%，正在等待PV低于{stable_max_pv:.3f} L/min且稳定"
            f"（{self.AGENT_STABLE_SECONDS:.0f}s内变化<{stable_delta:.3f} L/min），"
            f"且阀门开度连续保持{self.AGENT_OUTPUT_HOLD_SECONDS:.0f}s。"
        )
        self.agent_timer.start()

    def _agent_tick(self) -> None:
        if not self.agent_active:
            self.agent_timer.stop()
            return
        snapshot = self.latest_snapshot or self.service.latest_snapshot()
        if snapshot is None:
            return
        now = time.time()
        if self.agent_phase == "stabilizing":
            self._update_agent_output_hold(now, snapshot)
            self.agent_samples.append((now, float(snapshot.pv)))
            keep_seconds = self.AGENT_STABLE_SECONDS + self.AGENT_STABLE_WINDOW_MARGIN
            self.agent_samples = [(ts, pv) for ts, pv in self.agent_samples if now - ts <= keep_seconds]
            if self._is_agent_pv_stable():
                initial_output = self.agent_initial_output.value()
                step_sp = self.agent_step_sp.value()
                self.service.set_auto_response_context(initial_output, step_sp)
                self.service.set_setpoint(step_sp)
                self.service.set_mode(ControlMode.AUTO)
                self.agent_phase = "response"
                self.agent_response_started_at = time.time()
                self.output_text.append(f"PV已稳定，SP设为{step_sp:.2f} L/min，自动模式已开启，开始采集101s阶跃响应。")
            elif now - self.agent_last_stability_status_at >= 2.0:
                self.agent_last_stability_status_at = now
                duration, delta, latest_pv = self._agent_stability_state()
                hold_duration = self._agent_output_hold_duration(now)
                output_error = abs(float(snapshot.out) - float(self.agent_initial_output.value()))
                self.output_text.append(
                    f"等待稳定中：当前PV {latest_pv:.3f} L/min，采样窗口 {duration:.1f}s，"
                    f"PV波动 {delta:.3f} L/min（要求PV < {self._agent_stable_max_pv():.3f} L/min，"
                    f"{self.AGENT_STABLE_SECONDS:.0f}s 内波动 < {self._agent_stable_delta():.3f} L/min）；"
                    f"阀门保持 {hold_duration:.1f}/{self.AGENT_OUTPUT_HOLD_SECONDS:.0f}s，"
                    f"偏差 {output_error:.2f}%（要求≤{self.AGENT_OUTPUT_HOLD_TOLERANCE:.1f}%）。"
                )
            return

        if self.agent_phase == "response":
            if now - self.agent_response_started_at >= 101.0:
                self.service.set_mode(ControlMode.MANUAL)
                self.agent_phase = "waiting_image"
                self.agent_wait_image_started_at = now
                self.output_text.append("101s采集完成，自动模式已关闭，正在等待响应曲线图片保存。")
            return

        if self.agent_phase == "waiting_image":
            image_path = self._latest_agent_image()
            if image_path is not None:
                self.agent_timer.stop()
                self._show_image(image_path)
                self.output_text.append(f"已获取阶跃响应图片：{image_path}")
                self._start_agent_llm_worker(image_path)
            elif now - self.agent_wait_image_started_at > 12.0:
                self._finish_agent("等待响应曲线图片保存超时，Agent自动调参停止。")

    def _is_agent_pv_stable(self) -> bool:
        duration, delta, latest_pv = self._agent_stability_state()
        return (
            latest_pv < self._agent_stable_max_pv()
            and duration >= self.AGENT_STABLE_SECONDS
            and delta < self._agent_stable_delta()
            and self._agent_output_hold_duration(time.time()) >= self.AGENT_OUTPUT_HOLD_SECONDS
        )

    def _update_agent_output_hold(self, now: float, snapshot: ProcessSnapshot) -> None:
        target_output = float(self.agent_initial_output.value())
        current_output = float(snapshot.out)
        if abs(current_output - target_output) <= self.AGENT_OUTPUT_HOLD_TOLERANCE:
            if self.agent_output_hold_started_at <= 0.0:
                self.agent_output_hold_started_at = now
            return
        self.agent_output_hold_started_at = 0.0

    def _agent_output_hold_duration(self, now: float) -> float:
        if self.agent_output_hold_started_at <= 0.0:
            return 0.0
        return max(0.0, now - self.agent_output_hold_started_at)

    def _agent_stability_state(self) -> tuple[float, float, float]:
        if len(self.agent_samples) < 2:
            latest_pv = self.agent_samples[-1][1] if self.agent_samples else 0.0
            return 0.0, 0.0, latest_pv
        duration = self.agent_samples[-1][0] - self.agent_samples[0][0]
        values = [pv for _ts, pv in self.agent_samples]
        return duration, max(values) - min(values), values[-1]

    def _latest_agent_image(self) -> Path | None:
        try:
            image_path = latest_response_image(self.settings.device.mode)
        except Exception:
            return None
        if image_path.stat().st_mtime >= self.agent_response_started_at:
            return image_path
        return None

    def _start_agent_llm_worker(self, image_path: Path) -> None:
        current = self._current_params()
        requirement = self.requirement_text.toPlainText()
        response_memory = load_response_memory(self.settings.device.mode)
        iteration = self.agent_iteration
        max_iterations = self.agent_max_iterations
        self.output_text.append("正在调用大模型判断当前曲线是否满足调参要求...")

        def worker() -> None:
            try:
                judgement = judge_response_satisfaction(image_path, current, requirement, response_memory)
                payload: dict[str, object] = {"judgement": judgement, "tuning_result": None}
                if (not judgement.satisfied) and iteration < max_iterations:
                    improvement = judgement.improvement.strip()
                    combined_requirement = (
                        f"{requirement.strip()}\n\n"
                        f"上一轮曲线判断结果：不满足。\n"
                        f"改进要求：{improvement}"
                    ).strip()
                    payload["tuning_result"] = tune_pid_from_image(
                        image_path,
                        current,
                        combined_requirement,
                        response_memory,
                    )
                self.agent_iteration_finished.emit(payload)
            except Exception as exc:
                self.agent_failed.emit(str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_agent_iteration_finished(self, payload: dict) -> None:
        if not self.agent_active:
            return
        judgement = payload.get("judgement")
        if not isinstance(judgement, ResponseJudgement):
            self._finish_agent("大模型判断结果格式异常，Agent自动调参停止。")
            return
        self.output_text.append("\n曲线判断结果：")
        self.output_text.append(judgement.raw_text)
        if judgement.satisfied:
            self._finish_agent("当前响应曲线已满足调参要求，Agent自动调参结束。")
            return
        if self.agent_iteration >= self.agent_max_iterations:
            self._finish_agent("当前响应曲线仍不满足要求，但已达到最大循环次数，Agent自动调参结束。")
            return

        tuning_result = payload.get("tuning_result")
        if not isinstance(tuning_result, TuningResult):
            self._finish_agent("大模型未返回可应用的PID参数，Agent自动调参停止。")
            return
        self._record_tuning_result(tuning_result)
        self.service.set_pid_params(tuning_result.new_params)
        self.refresh_current_params()
        self.output_text.append("已自动应用新PID参数，准备进入下一轮阶跃响应采集。")
        self._start_agent_iteration()

    def _on_agent_failed(self, message: str) -> None:
        self._finish_agent(f"Agent自动调参失败：{message}")

    def _finish_agent(self, message: str) -> None:
        self.agent_timer.stop()
        self.agent_active = False
        self.agent_phase = ""
        self.service.set_mode(ControlMode.MANUAL)
        self.agent_button.setText("Agent自动调参")
        self.refresh_button.setEnabled(True)
        self.tune_button.setEnabled(True)
        self.apply_button.setEnabled(self._selected_result() is not None)
        self._set_agent_step_inputs_enabled(True)
        self.output_text.append(f"\n{message}")

    def _on_snapshot(self, snapshot: ProcessSnapshot) -> None:
        self.latest_snapshot = snapshot

    def _current_params(self) -> PidParams:
        return PidParams(
            kp=self.service.params.kp,
            ki=self.service.params.ki,
            kd=self.service.params.kd,
            sample_time_s=self.service.params.sample_time_s,
            integral_separation_threshold=self.service.params.integral_separation_threshold,
            output_min=self.service.params.output_min,
            output_max=self.service.params.output_max,
        )

    def _on_tuning_finished(self, result: TuningResult) -> None:
        self.tune_button.setEnabled(True)
        self._record_tuning_result(result)

    def _record_tuning_result(self, result: TuningResult) -> None:
        record_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.results.append(result)
        self.result_times.append(record_time)
        self.pending_result = result
        record = TuningTableRecord(
            time=record_time,
            image_path=result.image_path,
            old_params=result.old_params,
            new_params=result.new_params,
            raw_text=result.raw_text,
            reason=result.reason or self._extract_reason(result.raw_text),
        )
        existing_row = self._find_image_record_index(result.image_path, only_without_params=True)
        if existing_row is None:
            self.records.append(record)
            self._append_row(record)
            row_to_select = len(self.records) - 1
        else:
            self.records[existing_row] = record
            self._set_row_record(existing_row, record)
            row_to_select = existing_row
        self._save_history()
        self.output_text.setPlainText(result.raw_text)
        self._show_image(result.image_path)
        self.table.selectRow(row_to_select)
        self.apply_button.setEnabled(True)

    def _on_tuning_failed(self, message: str) -> None:
        self.tune_button.setEnabled(True)
        self.output_text.setPlainText(f"调优失败：{message}")

    def _append_row(self, record: TuningTableRecord) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._set_row_record(row, record)

    def _set_row_record(self, row: int, record: TuningTableRecord) -> None:
        for col, value in enumerate(self._row_values(record)):
            item = self.table.item(row, col)
            if item is None:
                item = QTableWidgetItem()
                self.table.setItem(row, col, item)
            item.setText(value)
            item.setData(Qt.UserRole, row)

    @staticmethod
    def _row_values(record: TuningTableRecord) -> list[str]:
        new_params = record.new_params
        return [
            record.time,
            str(record.image_path.name),
            f"{record.old_params.kp:.4g}",
            f"{record.old_params.ki:.4g}",
            f"{record.old_params.kd:.4g}",
            f"{record.old_params.sample_time_s:.4g}",
            f"{record.old_params.integral_separation_threshold:.4g}",
            "" if new_params is None else f"{new_params.kp:.4g}",
            "" if new_params is None else f"{new_params.ki:.4g}",
            "" if new_params is None else f"{new_params.kd:.4g}",
            "" if new_params is None else f"{new_params.sample_time_s:.4g}",
            "" if new_params is None else f"{new_params.integral_separation_threshold:.4g}",
            record.reason if new_params is not None else "",
        ]

    def _selection_changed(self) -> None:
        result = self._selected_result()
        self.apply_button.setEnabled(result is not None)
        selected = self.table.selectedItems()
        if selected:
            row = selected[0].row()
            if 0 <= row < len(self.records):
                self._show_image(self.records[row].image_path)
                self.output_text.setPlainText(self.records[row].raw_text)
                return
        if result is not None:
            self._show_image(result.image_path)
            self.output_text.setPlainText(result.raw_text)

    def _selected_result(self) -> TuningResult | None:
        selected = self.table.selectedItems()
        if not selected:
            return self.pending_result
        row = selected[0].row()
        if 0 <= row < len(self.records):
            record = self.records[row]
            return TuningResult(
                image_path=record.image_path,
                old_params=record.old_params,
                new_params=record.new_params or record.old_params,
                raw_text=record.raw_text,
                reason=record.reason,
            )
        return None

    def _selected_record_has_new_params(self) -> bool:
        selected = self.table.selectedItems()
        if not selected:
            return True
        row = selected[0].row()
        return 0 <= row < len(self.records) and self.records[row].new_params is not None

    def _on_response_image_saved(self, image_path: object) -> None:
        path = Path(str(image_path))
        if self._find_image_record_index(path) is not None:
            return
        record = TuningTableRecord(
            time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            image_path=path,
            old_params=self._current_params(),
            new_params=None,
            raw_text=f"自动模式响应曲线已保存：{path}",
            reason="",
        )
        self.records.append(record)
        self._append_row(record)
        self._save_history()

    def _find_image_record_index(self, image_path: Path, only_without_params: bool = False) -> int | None:
        target = self._normalized_path(image_path)
        for index, record in enumerate(self.records):
            if only_without_params and record.new_params is not None:
                continue
            if self._normalized_path(record.image_path) == target:
                return index
        return None

    @staticmethod
    def _normalized_path(path: Path) -> Path:
        return Path(path).resolve(strict=False)

    def _show_image(self, path: Path) -> None:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self.image_label.setText(f"无法加载图片：{path}")
            return
        scaled = pixmap.scaled(self.image_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.image_label.setPixmap(scaled)

    def _load_history(self) -> None:
        if not self.history_path.exists():
            return
        try:
            raw = json.loads(self.history_path.read_text(encoding="utf-8"))
        except Exception as exc:
            self.output_text.setPlainText(f"调参历史读取失败：{exc}")
            return
        for item in raw:
            try:
                new_params = None
                if item.get("new_params"):
                    new_params = self._params_from_dict(item["new_params"])
                record = TuningTableRecord(
                    time=item.get("time", ""),
                    image_path=Path(item["image_path"]),
                    old_params=self._params_from_dict(item["old_params"]),
                    new_params=new_params,
                    raw_text=item.get("raw_text", ""),
                    reason=item.get("reason", "") or self._extract_reason(item.get("raw_text", "")),
                )
                self.records.append(record)
                self._append_row(record)
                if new_params is not None:
                    result = TuningResult(
                        image_path=record.image_path,
                        old_params=record.old_params,
                        new_params=new_params,
                        raw_text=record.raw_text,
                        reason=record.reason,
                    )
                    self.results.append(result)
                    self.result_times.append(record.time)
            except Exception:
                continue
        if self.records:
            self.table.selectRow(len(self.records) - 1)
            self.apply_button.setEnabled(self._selected_result() is not None)
        if self.results:
            self.pending_result = self.results[-1]
            self.apply_button.setEnabled(self._selected_result() is not None)

    def _save_history(self) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        data = []
        for record in self.records:
            data.append(
                {
                    "time": record.time,
                    "image_path": str(record.image_path),
                    "old_params": self._params_to_dict(record.old_params),
                    "new_params": None if record.new_params is None else self._params_to_dict(record.new_params),
                    "raw_text": record.raw_text,
                    "reason": record.reason,
                }
            )
        self.history_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _extract_reason(raw_text: str) -> str:
        if "Reason:" in raw_text:
            return raw_text.split("Reason:", 1)[1].strip().splitlines()[0]
        if "原因：" in raw_text:
            return raw_text.split("原因：", 1)[1].strip().splitlines()[0]
        return ""

    @staticmethod
    def _params_to_dict(params: PidParams) -> dict[str, float]:
        return {
            "kp": params.kp,
            "ki": params.ki,
            "kd": params.kd,
            "sample_time_s": params.sample_time_s,
            "integral_separation_threshold": params.integral_separation_threshold,
            "output_min": params.output_min,
            "output_max": params.output_max,
        }

    @staticmethod
    def _params_from_dict(data: dict) -> PidParams:
        return PidParams(
            kp=float(data["kp"]),
            ki=float(data["ki"]),
            kd=float(data["kd"]),
            sample_time_s=float(data["sample_time_s"]),
            integral_separation_threshold=float(data["integral_separation_threshold"]),
            output_min=float(data.get("output_min", 0.0)),
            output_max=float(data.get("output_max", 100.0)),
        )
