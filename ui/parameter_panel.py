from __future__ import annotations

from app.qt_compat import (
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    Qt,
    QVBoxLayout,
    QWidget,
)

from app.models import AppSettings, ControlMode, PidParams, ProcessSnapshot
from control.controller_service import ControllerService


class NoWheelDoubleSpinBox(QDoubleSpinBox):
    def wheelEvent(self, event) -> None:
        event.ignore()


class ParameterPanel(QWidget):
    def __init__(self, service: ControllerService, settings: AppSettings, compact: bool = False) -> None:
        super().__init__()
        self.service = service
        self.settings = settings
        self.compact = compact
        self._syncing_manual = False
        self._syncing_pid = False
        self.setObjectName("pageRoot")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0 if compact else 12, 0 if compact else 10, 0 if compact else 12, 0 if compact else 10)
        layout.setSpacing(8 if compact else 10)
        layout.addWidget(self._operation_group(), stretch=0)

        if compact:
            content = QVBoxLayout()
            content.setSpacing(8)
            content.addWidget(self._pid_group())
            content.addWidget(self._separation_group())
            content.addWidget(self._range_alarm_group())
            layout.addLayout(content, stretch=1)
        else:
            content = QGridLayout()
            content.setHorizontalSpacing(10)
            content.setVerticalSpacing(10)
            content.addWidget(self._pid_group(), 0, 0)
            content.addWidget(self._separation_group(), 0, 1)
            content.addWidget(self._range_alarm_group(), 0, 2)
            content.setColumnStretch(0, 1)
            content.setColumnStretch(1, 1)
            content.setColumnStretch(2, 1)
            layout.addLayout(content, stretch=1)
        self.service.pid_params_changed.connect(self.update_pid_params)

    def _operation_group(self) -> QFrame:
        box = self._card("运行控制与流量设定")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10 if self.compact else 14)
        grid.setVerticalSpacing(8 if self.compact else 10)
        self.sp = self._spin(0.0, 100.0, self.settings.pid.setpoint, " L/min")
        self.manual_out = self._spin(0.0, 100.0, self.settings.pid.manual_output, " %")
        self.manual_slider = QSlider(Qt.Horizontal)
        self.manual_slider.setRange(0, 1000)
        self.manual_slider.setValue(int(round(self.settings.pid.manual_output * 10)))
        self.manual_value = QLabel(f"{self.settings.pid.manual_output:.1f} %")
        self.manual_value.setObjectName("metricValue")
        self.manual_value.setMinimumWidth(96)
        self.reset_manual_btn = QPushButton("重置为 30%")
        self.reset_manual_btn.setObjectName("secondaryButton")
        self.auto_mode = QCheckBox("自动模式")
        self.connect_btn = QPushButton("连接设备")
        self.connect_btn.setObjectName("primaryButton")
        self.start_btn = QPushButton("启动控制")
        self.start_btn.setObjectName("secondaryButton")
        self.stop_btn = QPushButton("停止控制")
        self.stop_btn.setObjectName("secondaryButton")

        slider_row = QHBoxLayout()
        slider_row.addWidget(self.manual_slider, stretch=1)
        slider_row.addWidget(self.manual_value)
        slider_row.addWidget(self.reset_manual_btn)
        button_row = QHBoxLayout()
        button_row.addWidget(self.connect_btn)
        button_row.addWidget(self.start_btn)
        button_row.addWidget(self.stop_btn)

        if self.compact:
            grid.addWidget(self._field_label("设定值 SP"), 0, 0)
            grid.addWidget(self.sp, 0, 1)
            grid.addWidget(self._field_label("阀门开度"), 1, 0)
            grid.addWidget(self.manual_out, 1, 1)
            grid.addWidget(self.auto_mode, 2, 0, 1, 2)
            grid.addLayout(slider_row, 3, 0, 1, 2)
            grid.addLayout(button_row, 4, 0, 1, 2)
            grid.setColumnStretch(1, 1)
        else:
            grid.addWidget(self._field_label("设定值 SP"), 0, 0)
            grid.addWidget(self.sp, 0, 1)
            grid.addWidget(self._field_label("阀门开度"), 0, 2)
            grid.addWidget(self.manual_out, 0, 3)
            grid.addWidget(self.auto_mode, 0, 4)
            grid.addLayout(button_row, 0, 5)
            grid.addWidget(self._field_label("连续调节"), 1, 0)
            grid.addLayout(slider_row, 1, 1, 1, 5)
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(3, 1)
            grid.setColumnStretch(5, 2)
        box.layout().addLayout(grid)

        self.sp.valueChanged.connect(self.service.set_setpoint)
        self.manual_out.valueChanged.connect(self._manual_spin_changed)
        self.manual_slider.valueChanged.connect(self._manual_slider_changed)
        self.reset_manual_btn.clicked.connect(lambda: self._set_manual_opening(30.0, user_action=True))
        self.auto_mode.toggled.connect(self._set_mode)
        self.connect_btn.clicked.connect(self.service.connect_device)
        self.start_btn.clicked.connect(self.service.start)
        self.stop_btn.clicked.connect(self.service.stop)
        return box

    def _pid_group(self) -> QFrame:
        box = self._card("PID参数")
        grid = self._card_grid()
        self.kp = self._spin(0.0, 999.0, self.settings.pid.kp)
        self.ki = self._spin(0.0, 999.0, self.settings.pid.ki)
        self.kd = self._spin(0.0, 999.0, self.settings.pid.kd)
        self.sample_time = self._spin(0.05, 10.0, self.settings.pid.sample_time_s, " s")
        self.pid_input_filter_enabled = QCheckBox("启用PID输入低通滤波")
        self.pid_input_filter_enabled.setChecked(bool(self.settings.pid.input_filter_enabled))
        self.pid_input_filter_alpha = self._spin(0.001, 1.0, self.settings.pid.input_filter_alpha)
        self.pid_input_filter_alpha.setSingleStep(0.01)
        self.apply_pid_btn = QPushButton("参数下发")
        self.apply_pid_btn.setObjectName("primaryButton")
        self.read_pid_btn = QPushButton("读取当前参数")
        self.read_pid_btn.setObjectName("secondaryButton")
        self._add_row(grid, 0, "Kp", self.kp)
        self._add_row(grid, 1, "Ki", self.ki)
        self._add_row(grid, 2, "Kd", self.kd)
        self._add_row(grid, 3, "控制周期 T", self.sample_time)
        grid.addWidget(self.pid_input_filter_enabled, 4, 0, 1, 2)
        self._add_row(grid, 5, "输入滤波 alpha", self.pid_input_filter_alpha)
        buttons = QHBoxLayout()
        buttons.addWidget(self.apply_pid_btn)
        buttons.addWidget(self.read_pid_btn)
        grid.addLayout(buttons, 6, 0, 1, 2)
        grid.setRowStretch(7, 1)
        box.layout().addLayout(grid)
        self.apply_pid_btn.clicked.connect(self._apply_pid)
        self.read_pid_btn.clicked.connect(lambda: self.update_pid_params(self.service.params))
        self.pid_input_filter_enabled.toggled.connect(self._apply_pid_input_filter)
        self.pid_input_filter_alpha.valueChanged.connect(lambda _value: self._apply_pid_input_filter())
        return box

    def _separation_group(self) -> QFrame:
        box = self._card("积分分离与输出限制")
        grid = self._card_grid()
        self.sep = self._spin(0.0, 100.0, self.settings.pid.integral_separation_threshold, " L/min")
        self.out_min = self._spin(0.0, 100.0, self.settings.pid.output_min, " %")
        self.out_max = self._spin(0.0, 100.0, self.settings.pid.output_max, " %")
        apply_btn = QPushButton("参数下发")
        apply_btn.setObjectName("primaryButton")
        self._add_row(grid, 0, "积分分离阈值", self.sep)
        self._add_row(grid, 1, "输出下限", self.out_min)
        self._add_row(grid, 2, "输出上限", self.out_max)
        grid.addWidget(apply_btn, 3, 0, 1, 2)
        grid.setRowStretch(4, 1)
        box.layout().addLayout(grid)
        apply_btn.clicked.connect(self._apply_pid)
        self.out_min.valueChanged.connect(self._validate_limits)
        self.out_max.valueChanged.connect(self._validate_limits)
        return box

    def _range_alarm_group(self) -> QFrame:
        box = self._card("量程、报警与通信参数")
        grid = self._card_grid()
        flow_low, flow_high = self.settings.range.flow_l_min
        level_low, level_high = self.settings.range.level_cm
        self.flow_low = self._spin(-9999.0, 9999.0, flow_low, " L/min")
        self.flow_high = self._spin(-9999.0, 9999.0, flow_high, " L/min")
        self.level_low = self._spin(-9999.0, 9999.0, level_low, " cm")
        self.level_high = self._spin(-9999.0, 9999.0, level_high, " cm")
        self.pv_low = self._spin(-100.0, 100.0, self.settings.alarm.pv_low, " L/min")
        self.pv_high = self._spin(-100.0, 100.0, self.settings.alarm.pv_high, " L/min")
        apply_ranges_btn = QPushButton("应用量程")
        apply_ranges_btn.setObjectName("primaryButton")
        apply_alarm_btn = QPushButton("应用报警限")
        apply_alarm_btn.setObjectName("secondaryButton")

        self._add_row(grid, 0, "流量 VD42 4mA", self.flow_low)
        self._add_row(grid, 1, "流量 VD42 20mA", self.flow_high)
        self._add_row(grid, 2, "液位 VD50 4mA", self.level_low)
        self._add_row(grid, 3, "液位 VD50 20mA", self.level_high)
        grid.addWidget(apply_ranges_btn, 4, 0, 1, 2)
        self._add_row(grid, 5, "PV 下限", self.pv_low)
        self._add_row(grid, 6, "PV 上限", self.pv_high)
        grid.addWidget(apply_alarm_btn, 7, 0, 1, 2)
        grid.setRowStretch(8, 1)
        box.layout().addLayout(grid)
        apply_ranges_btn.clicked.connect(self._apply_ranges)
        apply_alarm_btn.clicked.connect(lambda: self.service.set_alarm_limits(self.pv_low.value(), self.pv_high.value()))
        return box

    def _card(self, title: str) -> QFrame:
        box = QFrame()
        box.setObjectName("infoCard")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(12 if self.compact else 18, 10 if self.compact else 16, 12 if self.compact else 18, 10 if self.compact else 16)
        layout.setSpacing(8 if self.compact else 12)
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        layout.addWidget(label)
        return box

    @staticmethod
    def _card_grid() -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(1, 1)
        return grid

    @staticmethod
    def _field_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("fieldName")
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        return label

    def _add_row(self, grid: QGridLayout, row: int, text: str, widget: QWidget) -> None:
        grid.addWidget(self._field_label(text), row, 0)
        grid.addWidget(widget, row, 1)

    def update_snapshot(self, snapshot: ProcessSnapshot) -> None:
        self.auto_mode.blockSignals(True)
        self.auto_mode.setChecked(snapshot.mode == ControlMode.AUTO)
        self.auto_mode.blockSignals(False)
        self._set_manual_opening(snapshot.out, user_action=False)

    def _set_mode(self, checked: bool) -> None:
        self.service.set_mode(ControlMode.AUTO if checked else ControlMode.MANUAL)

    def _manual_slider_changed(self, value: int) -> None:
        self._set_manual_opening(value / 10.0, user_action=True)

    def _manual_spin_changed(self, value: float) -> None:
        self._set_manual_opening(value, user_action=True)

    def _set_manual_opening(self, value: float, user_action: bool) -> None:
        value = max(0.0, min(100.0, float(value)))
        if self._syncing_manual:
            return
        self._syncing_manual = True
        try:
            self.manual_out.blockSignals(True)
            self.manual_slider.blockSignals(True)
            self.manual_out.setValue(value)
            self.manual_slider.setValue(int(round(value * 10)))
            self.manual_value.setText(f"{value:.1f} %")
        finally:
            self.manual_out.blockSignals(False)
            self.manual_slider.blockSignals(False)
            self._syncing_manual = False
        if user_action:
            self.auto_mode.blockSignals(True)
            self.auto_mode.setChecked(False)
            self.auto_mode.blockSignals(False)
            self.service.set_mode(ControlMode.MANUAL)
            self.service.set_manual_output(value)

    def _apply_pid(self) -> None:
        if self._syncing_pid:
            return
        params = PidParams(
            kp=self.kp.value(),
            ki=self.ki.value(),
            kd=self.kd.value(),
            sample_time_s=self.sample_time.value(),
            integral_separation_threshold=self.sep.value(),
            output_min=self.out_min.value(),
            output_max=self.out_max.value(),
        )
        self.service.set_pid_params(params)
        self._apply_pid_input_filter()

    def _apply_pid_input_filter(self) -> None:
        if self._syncing_pid:
            return
        self.service.set_pid_input_filter(
            self.pid_input_filter_enabled.isChecked(),
            self.pid_input_filter_alpha.value(),
        )

    def update_pid_params(self, params: PidParams) -> None:
        self._syncing_pid = True
        try:
            controls = [
                (self.kp, params.kp),
                (self.ki, params.ki),
                (self.kd, params.kd),
                (self.sample_time, params.sample_time_s),
                (self.sep, params.integral_separation_threshold),
                (self.out_min, params.output_min),
                (self.out_max, params.output_max),
            ]
            for spin, value in controls:
                spin.blockSignals(True)
                spin.setValue(float(value))
                spin.blockSignals(False)
            self.pid_input_filter_enabled.blockSignals(True)
            self.pid_input_filter_alpha.blockSignals(True)
            self.pid_input_filter_enabled.setChecked(bool(self.settings.pid.input_filter_enabled))
            self.pid_input_filter_alpha.setValue(float(self.settings.pid.input_filter_alpha))
            self.pid_input_filter_enabled.blockSignals(False)
            self.pid_input_filter_alpha.blockSignals(False)
        finally:
            self._syncing_pid = False
        self._validate_limits()

    def _apply_ranges(self) -> None:
        self.service.update_conversion_ranges(
            self.flow_low.value(),
            self.flow_high.value(),
            self.level_low.value(),
            self.level_high.value(),
        )

    def _validate_limits(self) -> None:
        invalid = self.out_min.value() > self.out_max.value()
        style = "border: 1px solid #F53F3F;" if invalid else ""
        self.out_min.setStyleSheet(style)
        self.out_max.setStyleSheet(style)

    @staticmethod
    def _spin(low: float, high: float, value: float, suffix: str = "") -> QDoubleSpinBox:
        spin = NoWheelDoubleSpinBox()
        spin.setRange(low, high)
        spin.setDecimals(3)
        spin.setSingleStep(0.1)
        spin.setValue(float(value))
        spin.setSuffix(suffix)
        spin.setAlignment(Qt.AlignRight)
        spin.setObjectName("numericInput")
        return spin
