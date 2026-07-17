from __future__ import annotations

from app.models import AppSettings
from app.qt_compat import QFrame, QGridLayout, QScrollArea, QVBoxLayout, QWidget
from control.controller_service import ControllerService
from ui.parameter_panel import ParameterPanel
from ui.process_view import ProcessView
from ui.trend_view import TrendView


class ControlOverviewPage(QWidget):
    def __init__(self, settings: AppSettings, service: ControllerService) -> None:
        super().__init__()
        self.setObjectName("pageRoot")
        self.process_view = ProcessView(settings, service, compact=True)
        self.trend_view = TrendView(compact=True)
        self.parameter_panel = ParameterPanel(service, settings, compact=True)

        layout = QGridLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(10)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)
        left_layout.addWidget(self.process_view, stretch=4)
        left_layout.addWidget(self.trend_view, stretch=5)

        params_scroll = QScrollArea()
        params_scroll.setObjectName("parameterScroll")
        params_scroll.setWidgetResizable(True)
        params_scroll.setFrameShape(QFrame.NoFrame)
        params_scroll.setWidget(self.parameter_panel)

        layout.addWidget(left, 0, 0)
        layout.addWidget(params_scroll, 0, 1)
        layout.setColumnStretch(0, 7)
        layout.setColumnStretch(1, 3)
