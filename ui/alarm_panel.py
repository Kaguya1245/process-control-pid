from __future__ import annotations

from app.models import AlarmEvent
from app.qt_compat import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    Qt,
    QVBoxLayout,
    QWidget,
)
from control.controller_service import ControllerService


class AlarmPanel(QWidget):
    def __init__(self, service: ControllerService) -> None:
        super().__init__()
        self.service = service
        self.seen: set[str] = set()
        self.history: list[AlarmEvent] = []
        self.setObjectName("pageRoot")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(12)

        header_card = QFrame()
        header_card.setObjectName("toolbarCard")
        header = QHBoxLayout(header_card)
        header.setContentsMargins(14, 10, 14, 10)
        self.summary_icon = QLabel("●")
        self.summary_icon.setObjectName("okText")
        self.summary = QLabel("当前无报警")
        self.summary.setObjectName("sectionTitle")
        self.ack_btn = QPushButton("确认报警")
        self.ack_btn.setObjectName("primaryButton")
        header.addWidget(self.summary_icon)
        header.addWidget(self.summary)
        header.addStretch()
        header.addWidget(self.ack_btn)
        layout.addWidget(header_card)

        layout.addWidget(self._table_card("当前报警", "active"), stretch=1)
        layout.addWidget(self._table_card("报警历史", "history"), stretch=1)
        self.ack_btn.clicked.connect(self.service.acknowledge_alarms)

    def _table_card(self, title: str, name: str) -> QFrame:
        card = QFrame()
        card.setObjectName("infoCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["报警时间", "报警类型", "报警数值", "确认状态"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setAlternatingRowColors(True)
        table.setObjectName("alarmTable")
        layout.addWidget(label)
        layout.addWidget(table, stretch=1)
        setattr(self, f"{name}_table", table)
        return card

    def update_alarms(self, alarms: list[AlarmEvent]) -> None:
        sorted_active = sorted(alarms, key=lambda item: item.timestamp, reverse=True)
        self._fill_table(self.active_table, sorted_active, empty_text="当前无报警")
        if not sorted_active:
            self.summary_icon.setText("●")
            self.summary_icon.setStyleSheet("color: #00B42A;")
            self.summary.setText("当前无报警")
        else:
            self.summary_icon.setText("●")
            self.summary_icon.setStyleSheet("color: #F53F3F;")
            self.summary.setText(f"当前报警 {len(sorted_active)} 条")

        for alarm in sorted_active:
            key = f"{alarm.timestamp.isoformat()}-{alarm.source}-{alarm.message}"
            if key not in self.seen:
                self.seen.add(key)
                self.history.insert(0, alarm)
        self._fill_table(self.history_table, self.history, empty_text="暂无报警历史")

    def _fill_table(self, table: QTableWidget, alarms: list[AlarmEvent], empty_text: str) -> None:
        if not alarms:
            table.setRowCount(1)
            table.setSpan(0, 0, 1, 4)
            item = QTableWidgetItem(empty_text)
            item.setTextAlignment(Qt.AlignCenter)
            item.setForeground(Qt.gray)
            table.setItem(0, 0, item)
            return

        table.clearSpans()
        table.setRowCount(len(alarms))
        for row, alarm in enumerate(alarms):
            ack = "已确认" if alarm.acknowledged else "未确认"
            values = [
                f"{alarm.timestamp:%Y-%m-%d %H:%M:%S}",
                alarm.level,
                f"{alarm.source} {alarm.message}",
                ack,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter if col != 2 else Qt.AlignLeft | Qt.AlignVCenter)
                if alarm.acknowledged:
                    item.setForeground(Qt.gray)
                table.setItem(row, col, item)
            if not alarm.acknowledged:
                for col in range(4):
                    table.item(row, col).setBackground(Qt.red)
                    table.item(row, col).setForeground(Qt.white)
