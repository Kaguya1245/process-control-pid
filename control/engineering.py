from __future__ import annotations


MA_LOW = 4.0
MA_HIGH = 20.0


def ma_to_engineering(raw_ma: float, range_low: float, range_high: float) -> float:
    ratio = (float(raw_ma) - MA_LOW) / (MA_HIGH - MA_LOW)
    return float(range_low) + ratio * (float(range_high) - float(range_low))


def engineering_to_ma(value: float, range_low: float, range_high: float) -> float:
    if abs(float(range_high) - float(range_low)) < 1e-9:
        return MA_LOW
    ratio = (float(value) - float(range_low)) / (float(range_high) - float(range_low))
    return MA_LOW + ratio * (MA_HIGH - MA_LOW)


def range_percent(value: float, range_low: float, range_high: float) -> float:
    if abs(float(range_high) - float(range_low)) < 1e-9:
        return 0.0
    ratio = (float(value) - float(range_low)) / (float(range_high) - float(range_low))
    return max(0.0, min(100.0, ratio * 100.0))
