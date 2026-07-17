import tempfile
import unittest
from pathlib import Path

from app.settings import load_settings, save_settings


class TestSettings(unittest.TestCase):
    def test_llm_agent_step_config_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text(
                """
llm:
  agent_max_iterations: 4
  agent_initial_output_percent: 35.5
  agent_step_setpoint_l_min: 6.25
  agent_stable_max_pv_l_min: 3.1
  agent_stable_delta_l_min: 0.02
""",
                encoding="utf-8",
            )

            settings = load_settings(path)

            self.assertEqual(settings.llm.agent_max_iterations, 4)
            self.assertAlmostEqual(settings.llm.agent_initial_output_percent, 35.5)
            self.assertAlmostEqual(settings.llm.agent_step_setpoint_l_min, 6.25)
            self.assertAlmostEqual(settings.llm.agent_stable_max_pv_l_min, 3.1)
            self.assertAlmostEqual(settings.llm.agent_stable_delta_l_min, 0.02)

            settings.llm.agent_initial_output_percent = 42.0
            save_settings(settings, path)
            reloaded = load_settings(path)

        self.assertAlmostEqual(reloaded.llm.agent_initial_output_percent, 42.0)

    def test_pid_input_filter_config_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text(
                """
pid:
  input_filter_enabled: true
  input_filter_alpha: 0.22
""",
                encoding="utf-8",
            )

            settings = load_settings(path)

            self.assertTrue(settings.pid.input_filter_enabled)
            self.assertAlmostEqual(settings.pid.input_filter_alpha, 0.22)

            settings.pid.input_filter_enabled = False
            settings.pid.input_filter_alpha = 0.44
            save_settings(settings, path)
            reloaded = load_settings(path)

        self.assertFalse(reloaded.pid.input_filter_enabled)
        self.assertAlmostEqual(reloaded.pid.input_filter_alpha, 0.44)


if __name__ == "__main__":
    unittest.main()
