import unittest
from datetime import datetime

from app.models import AlarmSettings, ControlMode, ProcessSnapshot
from data.alarm_manager import AlarmManager


class TestAlarmManager(unittest.TestCase):
    def test_pv_high_alarm(self):
        manager = AlarmManager(AlarmSettings(pv_low=0.0, pv_high=10.0))
        snapshot = ProcessSnapshot(
            timestamp=datetime.now(),
            sp=5.0,
            pv=11.0,
            out=50.0,
            mode=ControlMode.AUTO,
            connected=True,
        )
        alarms = manager.evaluate(snapshot, output_min=0.0, output_max=100.0)
        self.assertTrue(any(alarm.source == "PV" for alarm in alarms))

    def test_alarm_clears(self):
        manager = AlarmManager(AlarmSettings(pv_low=0.0, pv_high=10.0))
        bad = ProcessSnapshot(datetime.now(), 5.0, 11.0, 50.0, ControlMode.AUTO, True)
        ok = ProcessSnapshot(datetime.now(), 5.0, 9.0, 50.0, ControlMode.AUTO, True)
        self.assertTrue(manager.evaluate(bad, 0.0, 100.0))
        self.assertFalse(manager.evaluate(ok, 0.0, 100.0))


if __name__ == "__main__":
    unittest.main()

