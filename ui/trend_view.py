from __future__ import annotations

from collections import deque
import os

from app.models import ControlMode, ProcessSnapshot
from app.qt_compat import QFrame, QHBoxLayout, QLabel, QPushButton, QT_API, Qt, QVBoxLayout, QWidget

try:
    os.environ["PYQTGRAPH_QT_LIB"] = QT_API
    import pyqtgraph as pg

    PG_IMPORT_ERROR = ""
except Exception as exc:
    pg = None
    PG_IMPORT_ERROR = str(exc)


class TrendView(QWidget):
    def __init__(self, compact: bool = False) -> None:
        super().__init__()
        self.compact = compact
        self.max_seconds = 120.0
        self.paused = False
        self.combined_layout = False
        self.t0 = None
        self.auto_start_time = None
        self.previous_mode = None
        self.times = deque()
        self.sp = deque()
        self.pv = deque()
        self.out = deque()
        self.setObjectName("pageRoot")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0 if compact else 18, 0 if compact else 18, 0 if compact else 18, 0 if compact else 14)
        layout.setSpacing(6 if compact else 12)

        self.layout_button = QPushButton("切换排版")
        self.layout_button.setObjectName("secondaryButton")
        self.pause_button = QPushButton("暂停曲线")
        self.pause_button.setObjectName("secondaryButton")
        self.clear_button = QPushButton("清空曲线")
        self.clear_button.setObjectName("secondaryButton")
        self.auto_timer_label = QLabel("自动计时：-")
        self.auto_timer_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.auto_timer_label.setObjectName("timerLabel")

        self.layout_button.clicked.connect(self._toggle_layout)
        self.pause_button.clicked.connect(self._toggle_pause)
        self.clear_button.clicked.connect(self.clear)

        if pg:
            self.split_cards: list[QFrame] = []
            self.out_plot = pg.PlotWidget()
            self.out_plot.setBackground("w")
            self._style_plot(self.out_plot, "OUT 输出", "OUT", "%")
            self.out_plot.addLegend(offset=(-10, 10), brush=(255, 255, 255, 215), pen=(229, 230, 235, 255))
            self.out_curve = self.out_plot.plot(pen=pg.mkPen("#FF7D00", width=3), name="OUT")

            self.pv_plot = pg.PlotWidget()
            self.pv_plot.setBackground("w")
            self._style_plot(self.pv_plot, "SP/PV 流量", "SP / PV", "L/min")
            self.pv_plot.addLegend(offset=(-10, 10), brush=(255, 255, 255, 215), pen=(229, 230, 235, 255))
            self.sp_curve = self.pv_plot.plot(pen=pg.mkPen("#165DFF", width=3), name="SP")
            self.pv_curve = self.pv_plot.plot(pen=pg.mkPen("#00B42A", width=3), name="PV")

            self.out_card = self._plot_card("OUT 输出曲线", self.out_plot)
            self.pv_card = self._plot_card("SP/PV 流量曲线", self.pv_plot)
            self.split_cards.extend([self.out_card, self.pv_card])
            layout.addWidget(self.out_card, stretch=1)
            layout.addWidget(self.pv_card, stretch=1)

            self.combined_plot = pg.PlotWidget()
            self.combined_plot.setBackground("w")
            self._style_plot(self.combined_plot, "SP/PV/OUT 双纵轴趋势", "SP / PV", "L/min")
            self.combined_plot.showAxis("right")
            self.combined_plot.setLabel("right", "OUT", units="%", color="#FF7D00")
            self.combined_plot.getAxis("right").setPen("#FF7D00")
            self.combined_plot.getAxis("right").setTextPen("#FF7D00")
            self.combined_sp_curve = self.combined_plot.plot(pen=pg.mkPen("#165DFF", width=3), name="SP")
            self.combined_pv_curve = self.combined_plot.plot(pen=pg.mkPen("#00B42A", width=3), name="PV")
            self.out_view = pg.ViewBox()
            self.combined_plot.scene().addItem(self.out_view)
            self.combined_plot.getAxis("right").linkToView(self.out_view)
            self.out_view.setXLink(self.combined_plot)
            self.combined_out_curve = pg.PlotCurveItem(pen=pg.mkPen("#FF7D00", width=3), name="OUT")
            self.out_view.addItem(self.combined_out_curve)
            self.out_view.enableAutoRange(axis=pg.ViewBox.YAxis, enable=True)
            self.combined_plot.getViewBox().sigResized.connect(self._sync_combined_out_view)
            legend = self.combined_plot.addLegend(offset=(-10, 10), brush=(255, 255, 255, 215), pen=(229, 230, 235, 255))
            legend.addItem(self.combined_sp_curve, "SP")
            legend.addItem(self.combined_pv_curve, "PV")
            legend.addItem(self.combined_out_curve, "OUT")
            self.combined_card = self._plot_card("SP/PV/OUT 双纵轴曲线", self.combined_plot)
            self.combined_card.hide()
            layout.addWidget(self.combined_card, stretch=2)
        else:
            self.out_plot = None
            self.pv_plot = None
            self.combined_plot = None
            self.out_view = None
            self.layout_button.setEnabled(False)
            detail = f"\n导入错误：{PG_IMPORT_ERROR}" if PG_IMPORT_ERROR else ""
            self.label = QLabel(f"pyqtgraph 未能加载，无法显示实时曲线。{detail}")
            self.label.setAlignment(Qt.AlignCenter)
            self.label.setWordWrap(True)
            layout.addWidget(self.label, stretch=1)

        controls = QWidget()
        controls.setObjectName("toolbarCard")
        tools = QHBoxLayout(controls)
        tools.setContentsMargins(10 if compact else 14, 6 if compact else 10, 10 if compact else 14, 6 if compact else 10)
        tools.addWidget(self.auto_timer_label)
        tools.addStretch()
        tools.addWidget(self.layout_button)
        tools.addWidget(self.pause_button)
        tools.addWidget(self.clear_button)
        layout.addWidget(controls)

    def _plot_card(self, title: str, plot: QWidget) -> QFrame:
        card = QFrame()
        card.setObjectName("plotCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8 if self.compact else 12, 6 if self.compact else 10, 8 if self.compact else 12, 8 if self.compact else 12)
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        layout.addWidget(label)
        layout.addWidget(plot, stretch=1)
        return card

    @staticmethod
    def _style_plot(plot, title: str, left_label: str, units: str) -> None:
        plot.showGrid(x=True, y=True, alpha=0.22)
        plot.setTitle(title, color="#1D2129", size="11pt")
        plot.setLabel("left", left_label, units=units, color="#4E5969")
        plot.setLabel("bottom", "时间", units="s", color="#4E5969")
        plot.getAxis("left").setPen("#C9CDD4")
        plot.getAxis("bottom").setPen("#C9CDD4")
        plot.getAxis("left").setTextPen("#4E5969")
        plot.getAxis("bottom").setTextPen("#4E5969")

    def update_snapshot(self, snapshot: ProcessSnapshot) -> None:
        self._update_auto_timer(snapshot)
        if self.paused:
            return
        if self.t0 is None:
            self.t0 = snapshot.timestamp
        t = (snapshot.timestamp - self.t0).total_seconds()
        self.times.append(t)
        self.sp.append(snapshot.sp)
        self.pv.append(snapshot.pv)
        self.out.append(snapshot.out)
        while self.times and t - self.times[0] > self.max_seconds:
            self.times.popleft()
            self.sp.popleft()
            self.pv.popleft()
            self.out.popleft()
        if self.out_plot and self.pv_plot:
            x = list(self.times)
            self.sp_curve.setData(x, list(self.sp))
            self.pv_curve.setData(x, list(self.pv))
            self.out_curve.setData(x, list(self.out))
            if self.combined_plot:
                self.combined_sp_curve.setData(x, list(self.sp))
                self.combined_pv_curve.setData(x, list(self.pv))
                self.combined_out_curve.setData(x, list(self.out))
                self._sync_combined_out_view()

    def clear(self) -> None:
        self.t0 = None
        self.times.clear()
        self.sp.clear()
        self.pv.clear()
        self.out.clear()
        if self.out_plot and self.pv_plot:
            self.sp_curve.clear()
            self.pv_curve.clear()
            self.out_curve.clear()
            if self.combined_plot:
                self.combined_sp_curve.clear()
                self.combined_pv_curve.clear()
                self.combined_out_curve.clear()

    def _toggle_pause(self) -> None:
        self.paused = not self.paused
        self.pause_button.setText("继续曲线" if self.paused else "暂停曲线")

    def _toggle_layout(self) -> None:
        if not pg or not self.combined_plot:
            return
        self.combined_layout = not self.combined_layout
        for card in self.split_cards:
            card.setVisible(not self.combined_layout)
        self.combined_card.setVisible(self.combined_layout)
        self.layout_button.setText("上下排版" if self.combined_layout else "切换排版")
        self._sync_combined_out_view()

    def _sync_combined_out_view(self) -> None:
        if not pg or not self.combined_plot or not self.out_view:
            return
        view_box = self.combined_plot.getViewBox()
        self.out_view.setGeometry(view_box.sceneBoundingRect())
        self.out_view.linkedViewChanged(view_box, self.out_view.XAxis)

    def _update_auto_timer(self, snapshot: ProcessSnapshot) -> None:
        if snapshot.mode == ControlMode.AUTO and self.previous_mode != ControlMode.AUTO:
            self.auto_start_time = snapshot.timestamp

        if snapshot.mode == ControlMode.AUTO and self.auto_start_time is not None:
            elapsed = (snapshot.timestamp - self.auto_start_time).total_seconds()
            self.auto_timer_label.setText(f"自动计时：{elapsed:.1f} s")
        else:
            self.auto_start_time = None
            self.auto_timer_label.setText("自动计时：-")

        self.previous_mode = snapshot.mode
