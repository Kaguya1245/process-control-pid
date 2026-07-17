from __future__ import annotations

import math

from app.models import AppSettings, ProcessSnapshot
from app.qt_compat import (
    QBrush,
    QColor,
    QFont,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QPainter,
    QPen,
    QPoint,
    QPolygon,
    QRadialGradient,
    QPushButton,
    Qt,
    QTimer,
    QVBoxLayout,
    QWidget,
)
from control.controller_service import ControllerService
from control.engineering import range_percent


PRIMARY = "#165DFF"
BG = "#F5F7FA"
TEXT = "#1D2129"
SUB_TEXT = "#4E5969"
MUTED = "#86909C"
OK = "#00B42A"
ALARM = "#F53F3F"
OFFLINE = "#C9CDD4"


class ProcessDiagram(QWidget):
    def __init__(self, settings: AppSettings, minimum_height: int = 500, compact: bool = False) -> None:
        super().__init__()
        self.settings = settings
        self.compact = compact
        self.snapshot: ProcessSnapshot | None = None
        self.wave_phase = 0.0
        self.pipe_flow_offset = 0.0
        self.displayed_out = float(settings.pid.manual_output)
        self.setMinimumHeight(minimum_height)
        self.setObjectName("diagramCard")
        self.animation_timer = QTimer(self)
        self.animation_timer.setInterval(50)
        self.animation_timer.timeout.connect(self._advance_animation)
        self.animation_timer.start()

    def set_snapshot(self, snapshot: ProcessSnapshot) -> None:
        self.snapshot = snapshot
        self.update()

    def _advance_animation(self) -> None:
        self.wave_phase = (self.wave_phase + 0.22) % (math.pi * 2.0)
        if self.snapshot is not None:
            target = float(self.snapshot.out)
            self.displayed_out += (target - self.displayed_out) * 0.18
            flow_low, flow_high = self.settings.range.flow_l_min
            span = max(abs(float(flow_high) - float(flow_low)), 1e-6)
            flow_ratio = max(0.0, min(1.0, (float(self.snapshot.pv) - float(flow_low)) / span))
            step = 0.35 + 12.0 * flow_ratio if flow_ratio > 0.01 else 0.0
            self.pipe_flow_offset = (self.pipe_flow_offset + step) % 240.0
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#FFFFFF"))
        w = self.width()
        h = self.height()

        self._draw_topology(p)

        scale = max(0.82 if self.compact else 1.0, min(1.16 if self.compact else 1.25, w / 1180.0, h / 500.0))
        y = int(h * (0.49 if self.compact else 0.54))
        pump_x = 90
        valve_x = int(w * 0.34)
        meter_x = int(w * 0.55)
        tank_w = int((126 if self.compact else 150) * scale)
        tank_h = int((168 if self.compact else 220) * scale)
        info_w = int((222 if self.compact else 240) * scale)
        tank_x = w - tank_w - info_w - int(52 * scale)
        tank_y = max(88 if self.compact else 120, min(y - tank_h // 2, h - tank_h - (18 if self.compact else 28)))

        self._draw_pipe(p, pump_x + 95, y, tank_x, y, scale)

        self._draw_pump(p, pump_x, y)
        self._draw_valve(p, valve_x, y)
        self._draw_meter(p, meter_x, y)
        self._draw_tank(p, tank_x, tank_y, tank_w, tank_h)

        if self.snapshot:
            self._draw_data_card(p, valve_x - 68, y + 62, "调节阀开度", f"{self.snapshot.out:.1f}", "%", "VD708 输出")
            self._draw_data_card(
                p,
                meter_x - 108,
                y + 62,
                "流量计",
                f"{self.snapshot.pv:.2f}",
                "L/min",
                f"{self.snapshot.pv * 0.06:.3f} m3/h | {self.snapshot.flow_raw_ma:.2f} mA",
                card_w=224,
                card_h=96,
            )
            level_low, level_high = self.settings.range.level_cm
            percent = range_percent(self.snapshot.level, level_low, level_high)
            self._draw_level_info(p, tank_x + tank_w + int(12 * scale), tank_y + 6, percent, level_high, scale)

    def _draw_topology(self, p: QPainter) -> None:
        connected = bool(self.snapshot.connected) if self.snapshot else False
        color = QColor(OK if connected else ALARM)
        p.setFont(QFont("Microsoft YaHei", 12, QFont.Bold))
        p.setPen(QPen(QColor("#D9E2F3"), 1))
        p.setBrush(QColor("#F7FAFF"))
        p.drawRoundedRect(24, 18, 150, 54, 6, 6)
        p.drawRoundedRect(238, 18, 150, 54, 6, 6)
        p.setPen(QPen(QColor(SUB_TEXT), 1))
        p.drawText(52, 51, "PC 上位机")
        p.drawText(260, 51, "S7-200 PLC")
        p.setPen(QPen(QColor(PRIMARY if connected else OFFLINE), 3, Qt.SolidLine))
        p.drawLine(174, 45, 238, 45)
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(414, 35, 14, 14)
        p.setPen(QPen(color, 1))
        p.drawText(436, 50, "通信正常" if connected else "通信异常")

    def _draw_pipe(self, p: QPainter, x1: int, y1: int, x2: int, y2: int, scale: float) -> None:
        pipe_w = max(10, int(13 * scale))
        p.setPen(QPen(QColor("#8A9AAF"), pipe_w + 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(x1, y1 + 2, x2, y2 + 2)
        p.setPen(QPen(QColor("#C8D2DE"), pipe_w + 1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(x1, y1, x2, y2)
        p.setPen(QPen(QColor("#7FA8D8"), pipe_w - 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(x1, y1, x2, y2)
        p.setPen(QPen(QColor("#EAF6FF"), max(2, int(3 * scale)), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(x1 + 8, y1 - pipe_w // 4, x2 - 8, y2 - pipe_w // 4)
        self._draw_flow_arrows(p, x1, y1, x2, scale)
        for flange_x in (x1, x2):
            self._draw_pipe_flange(p, flange_x, y1, scale)

    def _draw_flow_arrows(self, p: QPainter, x1: int, y: int, x2: int, scale: float) -> None:
        usable_start = x1 + int(36 * scale)
        usable_end = x2 - int(32 * scale)
        if usable_end <= usable_start:
            return
        spacing = max(78, int(118 * scale))
        offset = self.pipe_flow_offset % spacing
        arrow_w = int(24 * scale)
        arrow_h = int(12 * scale)
        arrow_x = usable_start - spacing + int(offset)
        while arrow_x < usable_end:
            if usable_start <= arrow_x <= usable_end - arrow_w:
                glow = QColor("#66C7FF")
                glow.setAlpha(90)
                p.setPen(QPen(glow, max(8, int(11 * scale)), Qt.SolidLine, Qt.RoundCap))
                p.drawLine(arrow_x - int(10 * scale), y, arrow_x + arrow_w, y)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#0A7CFF"))
                p.drawPolygon(
                    QPolygon(
                        [
                            QPoint(arrow_x, y - arrow_h),
                            QPoint(arrow_x + arrow_w, y),
                            QPoint(arrow_x, y + arrow_h),
                        ]
                    )
                )
                p.setBrush(QColor("#DFF6FF"))
                p.drawPolygon(
                    QPolygon(
                        [
                            QPoint(arrow_x + int(5 * scale), y - int(5 * scale)),
                            QPoint(arrow_x + int(14 * scale), y),
                            QPoint(arrow_x + int(5 * scale), y + int(5 * scale)),
                        ]
                    )
                )
            arrow_x += spacing

    def _draw_pipe_flange(self, p: QPainter, x: int, y: int, scale: float) -> None:
        fw = max(10, int(12 * scale))
        fh = max(30, int(42 * scale))
        grad = QLinearGradient(x - fw // 2, y - fh // 2, x + fw // 2, y + fh // 2)
        grad.setColorAt(0.0, QColor("#F6F8FA"))
        grad.setColorAt(0.45, QColor("#AEBACC"))
        grad.setColorAt(1.0, QColor("#68798E"))
        p.setPen(QPen(QColor("#5E6D80"), 1))
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(x - fw // 2, y - fh // 2, fw, fh, 3, 3)
        p.setBrush(QColor("#44566B"))
        p.setPen(Qt.NoPen)
        bolt_r = max(2, int(2.4 * scale))
        for dy in (-fh // 3, fh // 3):
            p.drawEllipse(x - bolt_r, y + dy - bolt_r, bolt_r * 2, bolt_r * 2)

    def _draw_pump(self, p: QPainter, x: int, y: int) -> None:
        self._draw_shadow(p, x - 4, y - 48, 118, 116, 18)

        body = QRadialGradient(x + 38, y - 18, 60)
        body.setColorAt(0.0, QColor("#FFFFFF"))
        body.setColorAt(0.45, QColor("#D9E6F3"))
        body.setColorAt(1.0, QColor("#6D849B"))
        p.setPen(QPen(QColor("#51677D"), 2))
        p.setBrush(QBrush(body))
        p.drawEllipse(x, y - 46, 88, 88)

        nozzle = QLinearGradient(x + 56, y - 24, x + 110, y + 24)
        nozzle.setColorAt(0.0, QColor("#EEF5FB"))
        nozzle.setColorAt(0.45, QColor("#A9B8C8"))
        nozzle.setColorAt(1.0, QColor("#62778C"))
        p.setBrush(QBrush(nozzle))
        p.drawRoundedRect(x + 57, y - 23, 52, 46, 6, 6)
        self._draw_pipe_flange(p, x + 105, y, 0.95)

        hub = QRadialGradient(x + 42, y, 26)
        hub.setColorAt(0.0, QColor("#DFF2FF"))
        hub.setColorAt(1.0, QColor(PRIMARY))
        p.setPen(QPen(QColor("#275E9E"), 1))
        p.setBrush(QBrush(hub))
        p.drawEllipse(x + 24, y - 18, 36, 36)
        p.setBrush(QColor("#EAF6FF"))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygon([QPoint(x + 43, y), QPoint(x + 61, y - 9), QPoint(x + 55, y + 6)]))
        p.drawPolygon(QPolygon([QPoint(x + 43, y), QPoint(x + 27, y + 13), QPoint(x + 31, y - 5)]))

        base = QLinearGradient(x + 6, y + 42, x + 84, y + 66)
        base.setColorAt(0.0, QColor("#DDE6EF"))
        base.setColorAt(1.0, QColor("#8798AA"))
        p.setPen(QPen(QColor("#6B7C8F"), 1))
        p.setBrush(QBrush(base))
        p.drawRoundedRect(x + 12, y + 36, 72, 18, 4, 4)
        p.drawRoundedRect(x + 2, y + 52, 92, 12, 3, 3)

        p.setPen(QPen(QColor(TEXT), 1))
        p.setFont(QFont("Microsoft YaHei", 12, QFont.Bold))
        p.drawText(x + 18, y + 65, "水泵")

    def _draw_valve(self, p: QPainter, x: int, y: int) -> None:
        self._draw_shadow(p, x - 56, y - 72, 112, 116, 16)
        self._draw_pipe_flange(p, x - 46, y, 0.9)
        self._draw_pipe_flange(p, x + 46, y, 0.9)

        metal = QLinearGradient(x - 48, y - 30, x + 48, y + 30)
        metal.setColorAt(0.0, QColor("#F8FBFD"))
        metal.setColorAt(0.35, QColor("#AFC0D1"))
        metal.setColorAt(0.65, QColor("#EEF5FA"))
        metal.setColorAt(1.0, QColor("#6C7E91"))
        p.setPen(QPen(QColor("#51677D"), 2))
        p.setBrush(QBrush(metal))
        p.drawPolygon(QPolygon([QPoint(x - 48, y - 30), QPoint(x - 5, y), QPoint(x - 48, y + 30)]))
        p.drawPolygon(QPolygon([QPoint(x + 48, y - 30), QPoint(x + 5, y), QPoint(x + 48, y + 30)]))

        opening = max(0.0, min(1.0, self.displayed_out / 100.0))
        channel_w = 76
        channel_h = 30
        p.setPen(QPen(QColor("#304255"), 2))
        p.setBrush(QColor("#ECF4FB"))
        p.drawRoundedRect(x - channel_w // 2, y - channel_h // 2, channel_w, channel_h, 9, 9)

        aperture_w = int(7 + 65 * opening)
        aperture = QLinearGradient(x - aperture_w // 2, y - 13, x + aperture_w // 2, y + 13)
        aperture.setColorAt(0.0, QColor("#0A7CFF"))
        aperture.setColorAt(0.55, QColor("#67C8FF"))
        aperture.setColorAt(1.0, QColor("#00B42A" if opening > 0.65 else PRIMARY))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(aperture))
        p.drawRoundedRect(x - aperture_w // 2, y - 13, aperture_w, 26, 8, 8)
        if aperture_w > 18:
            pulse_color = QColor("#FFFFFF")
            pulse_color.setAlpha(155)
            p.setPen(QPen(pulse_color, 3, Qt.SolidLine, Qt.RoundCap))
            pulse_shift = int((self.wave_phase / (math.pi * 2.0)) * 22)
            for offset in (-20, 2, 24):
                xx = x - aperture_w // 2 + 6 + ((offset + pulse_shift) % max(14, aperture_w - 6))
                p.drawLine(xx, y - 8, xx + 10, y + 8)

        gate_gap = int(7 + 34 * opening)
        gate = QLinearGradient(x - 40, y - 18, x + 40, y + 18)
        gate.setColorAt(0.0, QColor("#5A6D82"))
        gate.setColorAt(0.5, QColor("#D9E2EC"))
        gate.setColorAt(1.0, QColor("#526579"))
        p.setBrush(QBrush(gate))
        p.setPen(QPen(QColor("#2D3D4F"), 1))
        p.drawPolygon(QPolygon([QPoint(x - 38, y - 17), QPoint(x - gate_gap // 2, y), QPoint(x - 38, y + 17)]))
        p.drawPolygon(QPolygon([QPoint(x + 38, y - 17), QPoint(x + gate_gap // 2, y), QPoint(x + 38, y + 17)]))

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#51677D"), 1))
        p.drawEllipse(x - 17, y - 17, 34, 34)
        p.setBrush(QColor(PRIMARY))
        p.setPen(Qt.NoPen)
        p.drawEllipse(x - 5, y - 5, 10, 10)
        p.setPen(QPen(QColor("#1D2129"), 1))
        p.setFont(QFont("Consolas", 8, QFont.Bold))
        p.drawText(x - 14, y + 27, f"{self.displayed_out:.0f}%")

        p.setPen(QPen(QColor("#576A7E"), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(x, y - 18, x, y - 48)
        actuator = QLinearGradient(x - 30, y - 78, x + 30, y - 44)
        actuator.setColorAt(0.0, QColor("#F6F8FA"))
        actuator.setColorAt(0.55, QColor("#9FAFC1"))
        actuator.setColorAt(1.0, QColor("#5F7084"))
        p.setPen(QPen(QColor("#51677D"), 1))
        p.setBrush(QBrush(actuator))
        p.drawRoundedRect(x - 30, y - 78, 60, 30, 6, 6)

        indicator_x = x - 24 + int(48 * opening)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#DDE6EF"))
        p.drawRoundedRect(x - 24, y - 68, 48, 8, 4, 4)
        p.setBrush(QColor("#00B42A" if opening > 0.65 else "#FF7D00" if opening > 0.25 else "#C9CDD4"))
        p.drawEllipse(indicator_x - 5, y - 69, 10, 10)

        p.setPen(QPen(QColor(TEXT), 1))
        p.setFont(QFont("Microsoft YaHei", 12, QFont.Bold))
        p.drawText(x - 30, y - 106, "调节阀")

    def _draw_meter(self, p: QPainter, x: int, y: int) -> None:
        self._draw_shadow(p, x - 54, y - 48, 108, 104, 16)
        housing = QLinearGradient(x - 50, y - 42, x + 50, y + 42)
        housing.setColorAt(0.0, QColor("#FFFFFF"))
        housing.setColorAt(0.42, QColor("#D0DDEB"))
        housing.setColorAt(1.0, QColor("#6E8094"))
        p.setPen(QPen(QColor("#536B82"), 2))
        p.setBrush(QBrush(housing))
        p.drawRoundedRect(x - 50, y - 44, 100, 88, 12, 12)

        face = QRadialGradient(x, y - 1, 33)
        face.setColorAt(0.0, QColor("#FFFFFF"))
        face.setColorAt(0.7, QColor("#E8F3FF"))
        face.setColorAt(1.0, QColor("#B8D7F7"))
        p.setBrush(QBrush(face))
        p.drawEllipse(x - 28, y - 28, 56, 56)
        p.setPen(QPen(QColor("#86909C"), 1))
        for i in range(5):
            tx = x - 18 + i * 9
            p.drawLine(tx, y - 24, tx + 3, y - 18)
        p.setPen(QPen(QColor("#F53F3F"), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(x, y, x + 20, y - 12)
        p.setBrush(QColor("#2B5D91"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(x - 4, y - 4, 8, 8)

        p.setPen(QPen(QColor("#536B82"), 2))
        p.setBrush(QColor("#DDE7F1"))
        p.drawRoundedRect(x - 22, y - 66, 44, 22, 5, 5)
        p.drawLine(x, y - 44, x, y - 66)

        p.setPen(QPen(QColor(TEXT), 1))
        p.setFont(QFont("Microsoft YaHei", 12, QFont.Bold))
        p.drawText(x - 30, y - 78, "流量计")

    def _draw_tank(self, p: QPainter, x: int, y: int, width: int, height: int) -> None:
        self._draw_shadow(p, x - 8, y - 6, width + 16, height + 20, 20)
        shell = QLinearGradient(x, y, x + width, y)
        shell.setColorAt(0.0, QColor("#E9F3FB"))
        shell.setColorAt(0.18, QColor("#FFFFFF"))
        shell.setColorAt(0.55, QColor("#CFE0EF"))
        shell.setColorAt(1.0, QColor("#7D8FA3"))
        p.setPen(QPen(QColor("#536B82"), 2))
        p.setBrush(QBrush(shell))
        p.drawRoundedRect(x, y, width, height, 14, 14)

        percent = 0.0
        if self.snapshot:
            percent = range_percent(self.snapshot.level, *self.settings.range.level_cm)
        fill_h = int((height - 12) * percent / 100.0)
        if fill_h > 0:
            water_top = y + height - 6 - fill_h
            water_bottom = y + height - 6
            amplitude = min(8, max(2, int(fill_h * 0.08)))
            wave_points = []
            left = x + 7
            right = x + width - 7
            wave_steps = max(8, min(18, width // 8))
            for index in range(wave_steps + 1):
                xx = left + int((right - left) * index / wave_steps)
                yy = int(water_top + math.sin(self.wave_phase + index * 0.85) * amplitude)
                yy = max(y + 7, min(water_bottom, yy))
                wave_points.append(QPoint(xx, yy))
            water_points = [*wave_points, QPoint(right, water_bottom), QPoint(left, water_bottom)]

            p.setPen(Qt.NoPen)
            water = QLinearGradient(x, water_top, x, water_bottom)
            water.setColorAt(0.0, QColor("#BDEBFF"))
            water.setColorAt(0.45, QColor("#46B9FF"))
            water.setColorAt(1.0, QColor("#165DFF"))
            p.setBrush(QBrush(water))
            p.drawPolygon(QPolygon(water_points))

            surface = QColor("#FFFFFF")
            surface.setAlpha(160)
            p.setPen(QPen(surface, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(QPolygon(wave_points))

            shimmer = QColor("#D6F4FF")
            shimmer.setAlpha(105)
            p.setPen(QPen(shimmer, 1))
            offset = max(8, int(height * 0.07))
            for line_y in range(max(y + 16, water_top + offset), water_bottom - 4, offset):
                p.drawLine(x + 14, line_y, x + width - 18, line_y - 3)

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#D6F0FF"), 2))
        p.drawLine(x + 14, y + 14, x + 14, y + height - 18)
        p.setPen(QPen(QColor("#FFFFFF"), 1))
        p.drawLine(x + 24, y + 18, x + 24, y + height - 22)

        p.setPen(QPen(QColor("#536B82"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(x, y, width, height, 14, 14)
        rim = QLinearGradient(x, y - 5, x, y + 12)
        rim.setColorAt(0.0, QColor("#F8FBFD"))
        rim.setColorAt(1.0, QColor("#8A9AAF"))
        p.setBrush(QBrush(rim))
        p.drawEllipse(x + 6, y - 7, width - 12, 16)
        p.drawEllipse(x + 6, y + height - 9, width - 12, 18)

        p.setPen(QPen(QColor("#536B82"), 3))
        p.drawLine(x + width // 2, y + height + 1, x + width // 2, y + height + 16)
        p.drawLine(x + 12, y + height + 16, x + width - 12, y + height + 16)

        p.setPen(QPen(QColor(TEXT), 1))
        p.setFont(QFont("Microsoft YaHei", 12, QFont.Bold))
        p.drawText(x + 48, y - 14, "水箱")

    def _draw_shadow(self, p: QPainter, x: int, y: int, width: int, height: int, radius: int) -> None:
        shadow = QColor("#000000")
        shadow.setAlpha(28)
        p.setPen(Qt.NoPen)
        p.setBrush(shadow)
        p.drawRoundedRect(x + 5, y + 7, width, height, radius, radius)

    def _draw_data_card(
        self,
        p: QPainter,
        x: int,
        y: int,
        title: str,
        value: str,
        unit: str,
        sub: str,
        card_w: int = 190,
        card_h: int = 90,
    ) -> None:
        p.setPen(QPen(QColor("#E5E6EB"), 1))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(x, y, card_w, card_h, 6, 6)
        p.setPen(QColor(MUTED))
        p.setFont(QFont("Microsoft YaHei", 10))
        p.drawText(x + 12, y + 22, title)
        p.setPen(QColor(TEXT))
        p.setFont(QFont("Consolas", 20, QFont.Bold))
        p.drawText(x + 12, y + 56, value)
        p.setPen(QColor(SUB_TEXT))
        p.setFont(QFont("Microsoft YaHei", 10))
        p.drawText(x + 112, y + 56, unit)
        p.setPen(QColor(MUTED))
        p.setFont(QFont("Consolas", 8 if len(sub) > 18 else 9))
        p.drawText(x + 12, y + card_h - 14, sub)

    def _draw_level_info(self, p: QPainter, x: int, y: int, percent: float, level_high: float, scale: float = 1.0) -> None:
        if not self.snapshot:
            return
        rows = [
            ("液位高度", f"{self.snapshot.level:.2f} cm"),
            ("原始电流", f"{self.snapshot.level_raw_ma:.2f} mA"),
            ("填充占比", f"{percent:.1f}% / {level_high:.1f} cm"),
        ]
        for idx, (name, value) in enumerate(rows):
            row_gap = max(56 if self.compact else 68, int((56 if self.compact else 68) * scale))
            row_h = max(46 if self.compact else 54, int((46 if self.compact else 54) * scale))
            row_w = max(210 if self.compact else 230, int((210 if self.compact else 230) * scale))
            yy = y + idx * row_gap
            p.setPen(QPen(QColor("#E5E6EB"), 1))
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(x, yy, row_w, row_h, 6, 6)
            p.setPen(QColor(MUTED))
            p.setFont(QFont("Microsoft YaHei", 8 if self.compact else 10))
            p.drawText(x + 8, yy + int(15 * scale), name)
            p.setPen(QColor(TEXT))
            p.setFont(QFont("Consolas", 12 if self.compact else 15, QFont.Bold))
            p.drawText(x + 8, yy + row_h - 12, value)


class ProcessView(QWidget):
    def __init__(self, settings: AppSettings, service: ControllerService, compact: bool = False) -> None:
        super().__init__()
        self.service = service
        self.settings = settings
        self.compact = compact
        self.diagram = ProcessDiagram(settings, minimum_height=310 if compact else 500, compact=compact)
        self.labels: dict[str, QLabel] = {}
        self.setObjectName("pageRoot")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0 if compact else 14, 0 if compact else 12, 0 if compact else 14, 0 if compact else 10)
        layout.setSpacing(2 if compact else 8)

        if not compact:
            title_box = QFrame()
            title_box.setObjectName("titlePanel")
            title_layout = QGridLayout(title_box)
            title = QLabel(settings.project.title)
            title.setAlignment(Qt.AlignCenter)
            title.setFont(QFont("Microsoft YaHei", 20, QFont.Bold))
            title.setObjectName("mainTitle")
            info = QLabel(f"设计者：{settings.project.student_name}    班级：{settings.project.class_name}")
            info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            info.setObjectName("subTitle")
            line = QFrame()
            line.setFrameShape(QFrame.HLine)
            line.setObjectName("separator")
            title_layout.addWidget(title, 0, 0, 1, 2)
            title_layout.addWidget(info, 1, 1)
            title_layout.addWidget(line, 2, 0, 1, 2)
            layout.addWidget(title_box, stretch=0)

        layout.addWidget(self.diagram, stretch=4 if compact else 5)

        bottom = QGridLayout()
        bottom.setHorizontalSpacing(10 if compact else 12)
        bottom.setVerticalSpacing(4 if compact else 12)
        bottom.addWidget(self._card_group("设定值与过程值", [("sp", "SP"), ("pv", "PV"), ("pv_m3_h", "PV(m3/h)"), ("flow_raw", "流量原始")]), 0, 0)
        bottom.addWidget(self._card_group("PID参数", [("kp", "Kp"), ("ki", "Ki"), ("kd", "Kd"), ("pid_t", "T"), ("pid_sep", "积分分离")]), 0, 1)
        status_group = self._card_group(
            "控制输出与系统状态",
            [("out", "OUT"), ("mode", "模式"), ("connected", "通信"), ("level", "液位"), ("level_raw", "液位原始"), ("message", "状态")],
        )
        bottom.addWidget(status_group, 0, 2)
        bottom.addWidget(
            self._card_group(
                "阶跃响应过程参数",
                [
                    ("ctrl_error", "实时误差"),
                    ("integral_state", "积分项"),
                    ("settling_time", "调节时间"),
                    ("overshoot", "超调量"),
                ],
            ),
            0,
            3,
        )
        for col in range(4):
            bottom.setColumnStretch(col, 1)
        layout.addLayout(bottom, stretch=2 if compact else 4)

        if not compact:
            q0_row = QHBoxLayout()
            self.q0_button = QPushButton("Q0.0 OFF")
            self.q0_button.setObjectName("switchOff")
            self.q0_button.setMinimumHeight(34)
            self.q0_button.clicked.connect(self.service.toggle_q0_0)
            q0_row.addStretch()
            q0_row.addWidget(QLabel("数字输出控制"))
            q0_row.addWidget(self.q0_button)
            layout.addLayout(q0_row)

    def _card_group(self, title: str, items: list[tuple[str, str]]) -> QFrame:
        frame = QFrame()
        frame.setObjectName("infoCard")
        layout = QGridLayout(frame)
        layout.setContentsMargins(10 if self.compact else 16, 8 if self.compact else 14, 10 if self.compact else 16, 8 if self.compact else 14)
        layout.setHorizontalSpacing(8 if self.compact else 14)
        layout.setVerticalSpacing(4 if self.compact else 10)
        header = QLabel(title)
        header.setObjectName("sectionTitle")
        layout.addWidget(header, 0, 0, 1, 2)
        for row, (key, text) in enumerate(items, start=1):
            name = QLabel(text)
            name.setObjectName("fieldName")
            label = QLabel("--")
            label.setObjectName("metricValue")
            label.setMinimumWidth(142 if self.compact else 190)
            self.labels[key] = label
            layout.addWidget(name, row, 0)
            layout.addWidget(label, row, 1)
        layout.setColumnStretch(1, 1)
        return frame

    def update_snapshot(self, snapshot: ProcessSnapshot) -> None:
        self.diagram.set_snapshot(snapshot)
        flow_m3_h = snapshot.pv * 0.06
        self.labels["sp"].setText(f"{snapshot.sp:.2f} L/min")
        self.labels["pv"].setText(f"{snapshot.pv:.2f} L/min")
        self.labels["pv_m3_h"].setText(f"{flow_m3_h:.3f} m3/h")
        self.labels["flow_raw"].setText(f"{snapshot.flow_raw_ma:.2f} mA")
        self.labels["level"].setText(f"{snapshot.level:.2f} cm")
        self.labels["level_raw"].setText(f"{snapshot.level_raw_ma:.2f} mA")
        self.labels["out"].setText(f"{snapshot.out:.2f} %")
        self.labels["mode"].setText("自动" if snapshot.mode.value == "auto" else "手动")
        self.labels["connected"].setText("正常" if snapshot.connected else "异常")
        self.labels["connected"].setStyleSheet(f"color: {OK if snapshot.connected else ALARM};")
        self.labels["kp"].setText(f"{self.service.params.kp:.3f}")
        self.labels["ki"].setText(f"{self.service.params.ki:.3f}")
        self.labels["kd"].setText(f"{self.service.params.kd:.3f}")
        self.labels["pid_t"].setText(f"{self.service.params.sample_time_s:.3f} s")
        self.labels["pid_sep"].setText(f"{self.service.params.integral_separation_threshold:.3f} L/min")
        self.labels["ctrl_error"].setText(f"{snapshot.control_error:.3f} L/min")
        self.labels["integral_state"].setText("介入" if snapshot.integral_active else "分离")
        self.labels["integral_state"].setStyleSheet(f"color: {OK if snapshot.integral_active else MUTED};")
        settling = "--" if snapshot.settling_time_s is None else f"{snapshot.settling_time_s:.2f} s"
        self.labels["settling_time"].setText(settling)
        self.labels["overshoot"].setText(f"{snapshot.overshoot_l_min:.3f} L/min ({snapshot.overshoot_percent:.2f}%)")
        self.labels["message"].setText(snapshot.message)
        if hasattr(self, "q0_button"):
            self.q0_button.setText(f"Q0.0 {'ON' if snapshot.q0_0 else 'OFF'}")
            self.q0_button.setObjectName("switchOn" if snapshot.q0_0 else "switchOff")
            self.q0_button.setStyleSheet(
                f"background: {OK if snapshot.q0_0 else OFFLINE}; color: #FFFFFF; border-radius: 15px; "
                "font-weight: 700; padding: 4px 18px;"
            )
