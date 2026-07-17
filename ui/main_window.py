from __future__ import annotations

from datetime import datetime

from app.models import AppSettings, ProcessSnapshot
from app.qt_compat import QLabel, QMainWindow, QStatusBar, QTabWidget, QTimer
from control.controller_service import ControllerService
from ui.alarm_panel import AlarmPanel
from ui.control_overview_page import ControlOverviewPage
from ui.llm_tuning_view import LlmTuningView


class MainWindow(QMainWindow):
    def __init__(self, service: ControllerService, settings: AppSettings) -> None:
        super().__init__()
        self.service = service
        self.settings = settings
        self.setWindowTitle(settings.project.title)
        self.setMinimumSize(1360, 820)

        self.tabs = QTabWidget()
        self.control_page = ControlOverviewPage(settings, service)
        self.process_view = self.control_page.process_view
        self.trend_view = self.control_page.trend_view
        self.parameter_panel = self.control_page.parameter_panel
        self.llm_tuning_view = LlmTuningView(service, settings)
        self.alarm_panel = AlarmPanel(service)

        self.tabs.addTab(self.control_page, "综合监控")
        self.tabs.addTab(self.llm_tuning_view, "大模型调参")
        self.tabs.addTab(self.alarm_panel, "报警记录")
        self.setCentralWidget(self.tabs)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("准备就绪")
        self.started_at = datetime.now()
        self.runtime_label = QLabel("运行时长 00:00:00")
        self.comm_label = QLabel("● 通信未知")
        self.comm_label.setStyleSheet("color: #86909C; font-weight: 700;")
        self.status.addPermanentWidget(self.runtime_label)
        self.status.addPermanentWidget(self.comm_label)
        self.runtime_timer = QTimer(self)
        self.runtime_timer.timeout.connect(self._update_runtime)
        self.runtime_timer.start(1000)
        self._apply_style()
        self._connect_signals()

        QTimer.singleShot(200, self.service.start)

    def _connect_signals(self) -> None:
        self.service.snapshot_changed.connect(self._on_snapshot)
        self.service.alarms_changed.connect(self.alarm_panel.update_alarms)
        self.service.status_changed.connect(self.status.showMessage)
        self.service.ranges_changed.connect(self.trend_view.clear)

    def _on_snapshot(self, snapshot: ProcessSnapshot) -> None:
        self.process_view.update_snapshot(snapshot)
        self.trend_view.update_snapshot(snapshot)
        self.parameter_panel.update_snapshot(snapshot)
        self.llm_tuning_view.refresh_current_params()
        self.comm_label.setText("● 通信正常" if snapshot.connected else "● 通信异常")
        self.comm_label.setStyleSheet(f"color: {'#00B42A' if snapshot.connected else '#F53F3F'}; font-weight: 700;")

    def _update_runtime(self) -> None:
        elapsed = int((datetime.now() - self.started_at).total_seconds())
        h, rem = divmod(elapsed, 3600)
        m, s = divmod(rem, 60)
        self.runtime_label.setText(f"运行时长 {h:02d}:{m:02d}:{s:02d}")

    def closeEvent(self, event) -> None:
        self.service.stop()
        self.service.disconnect_device()
        super().closeEvent(event)

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow { background: #F5F7FA; font-family: "Microsoft YaHei", "Source Han Sans SC"; color: #1D2129; }
            QWidget#pageRoot { background: #F5F7FA; }
            QTabWidget::pane { border: 0; background: #F5F7FA; }
            QTabBar::tab { padding: 9px 18px; min-width: 104px; color: #4E5969; background: #FFFFFF; }
            QTabBar::tab:selected { background: #E8F3FF; color: #165DFF; font-weight: 700; border-bottom: 2px solid #165DFF; }
            QFrame#titlePanel, QFrame#infoCard, QFrame#plotCard, QWidget#toolbarCard, QFrame#targetCard, QFrame#miniParamCard {
                background: #FFFFFF; border: 1px solid #E5E6EB; border-radius: 6px;
            }
            QFrame#targetCard { background: #F7FAFF; }
            QFrame#diagramCard { background: #FFFFFF; border: 1px solid #E5E6EB; border-radius: 6px; }
            QLabel#mainTitle { color: #165DFF; font-weight: 800; }
            QLabel#subTitle, QLabel#fieldName { color: #86909C; }
            QLabel#sectionTitle { color: #1D2129; font-size: 14px; font-weight: 700; }
            QLabel#metricValue, QLabel#timerLabel {
                color: #1D2129; font-family: Consolas, "Microsoft YaHei"; font-size: 14px; font-weight: 700;
            }
            ProcessView QLabel#sectionTitle, ParameterPanel QLabel#sectionTitle {
                font-size: 19px;
            }
            ParameterPanel QLabel, ParameterPanel QCheckBox {
                font-size: 16px;
            }
            ProcessView QLabel#fieldName {
                font-size: 21px;
                font-weight: 700;
            }
            ProcessView QLabel#metricValue {
                font-size: 24px;
            }
            ParameterPanel QDoubleSpinBox#numericInput {
                min-height: 34px;
                font-size: 16px;
            }
            ParameterPanel QPushButton {
                min-height: 34px;
                font-size: 15px;
            }
            ParameterPanel QSlider::groove:horizontal {
                height: 8px;
                background: #E5E6EB;
                border-radius: 4px;
            }
            ParameterPanel QSlider::handle:horizontal {
                width: 18px;
                margin: -6px 0;
                border-radius: 9px;
                background: #165DFF;
            }
            QLabel#okText { color: #00B42A; font-size: 18px; }
            QFrame#separator { color: #E5E6EB; background: #E5E6EB; max-height: 1px; }
            QPushButton {
                min-height: 30px; padding: 5px 14px; border-radius: 4px; border: 1px solid #C9CDD4;
                background: #FFFFFF; color: #1D2129; font-weight: 600;
            }
            QPushButton#primaryButton { background: #165DFF; border: 1px solid #165DFF; color: #FFFFFF; }
            QPushButton#secondaryButton { background: #FFFFFF; border: 1px solid #C9CDD4; color: #4E5969; }
            QPushButton:disabled { background: #C9CDD4; border: 1px solid #C9CDD4; color: #FFFFFF; }
            QDoubleSpinBox#numericInput, QTextEdit, QTableWidget {
                background: #FFFFFF; border: 1px solid #C9CDD4; border-radius: 4px; color: #1D2129;
                font-family: Consolas, "Microsoft YaHei";
            }
            QLabel#imagePreview { border: 1px solid #E5E6EB; background: #F5F7FA; border-radius: 6px; }
            QTextEdit#pathInfo { color: #4E5969; background: #FFFFFF; }
            QTableWidget { gridline-color: #E5E6EB; alternate-background-color: #F5F7FA; }
            QHeaderView::section { background: #1D2129; color: #FFFFFF; padding: 6px; border: 0; font-weight: 700; }
            QStatusBar {
                background: #F2F3F5; color: #4E5969; border-top: 1px solid #E5E6EB;
                font-family: Consolas, "Microsoft YaHei";
            }
            """
        )
