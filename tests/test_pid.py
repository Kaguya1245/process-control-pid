import unittest

from app.models import PidParams
from control.integral_separation_pid import IntegralSeparationPid


class TestIntegralSeparationPid(unittest.TestCase):
    def test_integral_disabled_when_error_is_large(self):
        params = PidParams(
            kp=1.0,
            ki=1.0,
            kd=0.0,
            sample_time_s=1.0,
            integral_separation_threshold=2.0,
            output_min=0.0,
            output_max=100.0,
        )
        pid = IntegralSeparationPid(params)
        out = pid.compute(sp=10.0, pv=0.0)
        self.assertAlmostEqual(out, 10.0)
        self.assertAlmostEqual(pid.state.integral, 0.0)
        self.assertFalse(pid.state.integral_active)

    def test_integral_enabled_when_error_is_inside_threshold(self):
        params = PidParams(
            kp=1.0,
            ki=1.0,
            kd=0.0,
            sample_time_s=1.0,
            integral_separation_threshold=2.0,
            output_min=-100.0,
            output_max=100.0,
        )
        pid = IntegralSeparationPid(params)
        out = pid.compute(sp=1.0, pv=0.0)
        self.assertAlmostEqual(out, 2.0)
        self.assertAlmostEqual(pid.state.integral, 1.0)
        self.assertTrue(pid.state.integral_active)

    def test_manual_tracking_prevents_large_bump(self):
        params = PidParams(
            kp=2.0,
            ki=0.5,
            kd=0.0,
            sample_time_s=1.0,
            integral_separation_threshold=10.0,
            output_min=0.0,
            output_max=100.0,
        )
        pid = IntegralSeparationPid(params)
        pid.track_manual_output(manual_output=30.0, sp=10.0, pv=8.0)
        out = pid.compute(sp=10.0, pv=8.0)
        self.assertGreaterEqual(out, 29.0)
        self.assertLessEqual(out, 31.0)


if __name__ == "__main__":
    unittest.main()
