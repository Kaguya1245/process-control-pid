from __future__ import annotations

import os

QT_API = "PySide6"

try:
    from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal, Slot
    from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPolygon, QRadialGradient
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QDoubleSpinBox,
        QFormLayout,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QMainWindow,
        QPushButton,
        QHeaderView,
        QScrollArea,
        QSlider,
        QStatusBar,
        QTabWidget,
        QTableWidget,
        QTableWidgetItem,
        QTextEdit,
        QVBoxLayout,
        QWidget,
    )
except Exception:
    QT_API = "PyQt5"
    from PyQt5.QtCore import QObject, QPoint, Qt, QTimer, pyqtSignal as Signal, pyqtSlot as Slot
    from PyQt5.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPolygon, QRadialGradient
    from PyQt5.QtGui import QPixmap
    from PyQt5.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QDoubleSpinBox,
        QFormLayout,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QMainWindow,
        QPushButton,
        QHeaderView,
        QScrollArea,
        QSlider,
        QStatusBar,
        QTabWidget,
        QTableWidget,
        QTableWidgetItem,
        QTextEdit,
        QVBoxLayout,
        QWidget,
    )

os.environ["PYQTGRAPH_QT_LIB"] = QT_API


def exec_app(app: QApplication) -> int:
    if hasattr(app, "exec"):
        return app.exec()
    return app.exec_()
