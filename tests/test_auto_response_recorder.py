import tempfile
import unittest
import json
from datetime import datetime, timedelta
from pathlib import Path

from app.models import ControlMode, PidParams, ProcessSnapshot
from data.auto_response_recorder import AutoResponseRecorder, calculate_response_metrics


class TestAutoResponseRecorder(unittest.TestCase):
    def test_calculate_overshoot_and_settling_time(self):
        times = [0.0, 1.0, 2.0, 3.0, 4.0]
        sp_values = [10.0, 10.0, 10.0, 10.0, 10.0]
        pv_values = [0.0, 12.0, 10.4, 10.2, 10.0]

        metrics = calculate_response_metrics(times, sp_values, pv_values)

        self.assertAlmostEqual(metrics.overshoot_value, 2.0)
        self.assertAlmostEqual(metrics.overshoot_percent, 20.0)
        self.assertAlmostEqual(metrics.band_low, 9.5)
        self.assertAlmostEqual(metrics.band_high, 10.5)
        self.assertAlmostEqual(metrics.settling_time_s, 2.0)

    def test_save_after_target_seconds(self):
        params = PidParams(
            kp=1.0,
            ki=0.1,
            kd=0.0,
            sample_time_s=0.5,
            integral_separation_threshold=2.0,
            output_min=0.0,
            output_max=100.0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            recorder = AutoResponseRecorder("simulator", root_dir=Path(tmp), target_seconds=1.0)
            t0 = datetime(2026, 7, 4, 10, 0, 0)
            first = ProcessSnapshot(t0, sp=10.0, pv=0.0, out=30.0, mode=ControlMode.AUTO, connected=True)
            second = ProcessSnapshot(
                t0 + timedelta(seconds=1.0),
                sp=10.0,
                pv=8.0,
                out=35.0,
                mode=ControlMode.AUTO,
                connected=True,
            )
            self.assertIsNone(recorder.update(first, params))
            path = recorder.update(second, params)
            self.assertIsNotNone(path)
            self.assertTrue(path.exists())
            self.assertEqual(path.parent.name, "simulator")

    def test_memory_records_step_context(self):
        params = PidParams(
            kp=1.0,
            ki=0.1,
            kd=0.0,
            sample_time_s=0.5,
            integral_separation_threshold=2.0,
            output_min=0.0,
            output_max=100.0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            recorder = AutoResponseRecorder("simulator", root_dir=Path(tmp), target_seconds=1.0)
            recorder.set_step_context(initial_output_percent=42.0, setpoint_l_min=6.5)
            t0 = datetime(2026, 7, 4, 10, 0, 0)
            first = ProcessSnapshot(t0, sp=6.5, pv=0.0, out=31.0, mode=ControlMode.AUTO, connected=True)
            second = ProcessSnapshot(
                t0 + timedelta(seconds=1.0),
                sp=6.5,
                pv=5.0,
                out=45.0,
                mode=ControlMode.AUTO,
                connected=True,
            )
            recorder.update(first, params)
            recorder.update(second, params)
            memory_path = Path(tmp) / "simulator" / "memery.json"
            rows = json.loads(memory_path.read_text(encoding="utf-8"))

        self.assertEqual(rows[-1]["step"]["initial_output_percent"], 42.0)
        self.assertEqual(rows[-1]["step"]["setpoint_l_min"], 6.5)


if __name__ == "__main__":
    unittest.main()
