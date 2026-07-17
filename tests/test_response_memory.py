import tempfile
import unittest
import json
from pathlib import Path

from app.models import PidParams
from data.response_memory import (
    append_response_memory,
    load_response_memory_from_path,
    make_response_memory_entry,
)


class DummyMetrics:
    overshoot_value = 1.2
    overshoot_percent = 24.0
    settling_time_s = 18.5


class TestResponseMemory(unittest.TestCase):
    def test_keeps_latest_five_entries(self):
        params = PidParams(1.0, 0.1, 0.0, 0.5, 2.0, 0.0, 100.0)
        with tempfile.TemporaryDirectory() as tmp:
            memory_path = Path(tmp) / "memery.json"
            for index in range(7):
                entry = make_response_memory_entry(
                    Path(tmp) / f"response_{index}.png",
                    params,
                    DummyMetrics(),
                    reason=f"run_{index}",
                )
                append_response_memory(memory_path, entry)

            rows = load_response_memory_from_path(memory_path)

        self.assertEqual(len(rows), 5)
        self.assertEqual([row["reason"] for row in rows], ["run_2", "run_3", "run_4", "run_5", "run_6"])
        self.assertEqual(rows[-1]["pid"]["kp"], 1.0)
        self.assertEqual(rows[-1]["step"]["initial_output_percent"], 30.0)
        self.assertEqual(rows[-1]["step"]["setpoint_l_min"], 5.0)
        self.assertEqual(rows[-1]["performance"]["settling_time_s"], 18.5)

    def test_backfills_step_context_for_old_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            memory_path = Path(tmp) / "memery.json"
            memory_path.write_text(
                json.dumps([{"reason": "old", "pid": {"kp": 1.0}, "performance": {}}]),
                encoding="utf-8",
            )

            rows = load_response_memory_from_path(memory_path)

        self.assertEqual(rows[0]["step"]["initial_output_percent"], 30.0)
        self.assertEqual(rows[0]["step"]["setpoint_l_min"], 5.0)

    def test_entry_accepts_custom_step_context(self):
        params = PidParams(1.0, 0.1, 0.0, 0.5, 2.0, 0.0, 100.0)
        entry = make_response_memory_entry(
            Path("response.png"),
            params,
            DummyMetrics(),
            reason="custom",
            initial_output_percent=42.0,
            setpoint_l_min=6.5,
        )

        self.assertEqual(entry["step"]["initial_output_percent"], 42.0)
        self.assertEqual(entry["step"]["setpoint_l_min"], 6.5)


if __name__ == "__main__":
    unittest.main()
