import unittest

from app.models import PidParams
from data.pid_tuning_llm import (
    _judgement_prompt,
    _prompt,
    parse_improvement,
    parse_pid_params,
    parse_satisfaction,
    parse_tuning_reason,
)


class TestPidTuningLlm(unittest.TestCase):
    def test_parse_fixed_format(self):
        fallback = PidParams(1.0, 0.1, 0.0, 0.5, 2.0, 0.0, 100.0)
        text = """
PID_TUNING_RESULT
Kp: 1.8
Ki: 0.25
Kd: 0.03
T: 0.4
IntegralThreshold: 1.5
Reason: 响应偏慢，适当提高比例和积分。
"""
        params = parse_pid_params(text, fallback)
        self.assertAlmostEqual(params.kp, 1.8)
        self.assertAlmostEqual(params.ki, 0.25)
        self.assertAlmostEqual(params.kd, 0.03)
        self.assertAlmostEqual(params.sample_time_s, 0.5)
        self.assertAlmostEqual(params.integral_separation_threshold, 1.5)
        self.assertAlmostEqual(params.output_min, 0.0)
        self.assertAlmostEqual(params.output_max, 100.0)
        self.assertEqual(parse_tuning_reason(text), "响应偏慢，适当提高比例和积分。")

    def test_prompt_contains_extra_requirement(self):
        fallback = PidParams(1.0, 0.1, 0.0, 0.5, 2.0, 0.0, 100.0)
        prompt = _prompt(fallback, "优先减小超调")
        self.assertIn("用户额外调参要求", prompt)
        self.assertIn("优先减小超调", prompt)
        self.assertIn("只给出新的 Kp、Ki、Kd 和 IntegralThreshold", prompt)
        self.assertIn("T=0.5（固定不修改）", prompt)
        self.assertNotIn("T: <number>", prompt)

    def test_tuning_prompt_contains_response_memory(self):
        fallback = PidParams(1.0, 0.1, 0.0, 0.5, 2.0, 0.0, 100.0)
        memory = [
            {
                "pid": {"kp": 1.2, "ki": 0.2, "kd": 0.01, "integral_separation_threshold": 1.5},
                "performance": {"overshoot_l_min": 0.4, "overshoot_percent": 8.0, "settling_time_s": 35.0},
            }
        ]

        prompt = _prompt(fallback, "减少超调", memory)

        self.assertIn("最近最多 5 次历史阶跃响应记忆", prompt)
        self.assertIn('"kp": 1.2', prompt)
        self.assertIn('"settling_time_s": 35.0', prompt)

    def test_parse_agent_judgement(self):
        text = """
AGENT_JUDGEMENT
Satisfied: no
Improvement: 减少调节时间，适当提高比例作用。
Reason: 5%误差带内稳定时间偏长。
"""
        self.assertFalse(parse_satisfaction(text))
        self.assertEqual(parse_improvement(text), "减少调节时间，适当提高比例作用。")

    def test_parse_agent_judgement_chinese_satisfied(self):
        text = """
AGENT_JUDGEMENT
Satisfied: 满足
Improvement: 无需改进
Reason: 超调量和调节时间均满足要求。
"""
        self.assertTrue(parse_satisfaction(text))

    def test_judgement_prompt_contains_response_memory(self):
        fallback = PidParams(1.0, 0.1, 0.0, 0.5, 2.0, 0.0, 100.0)
        memory = [
            {
                "pid": {"kp": 1.2, "ki": 0.2, "kd": 0.01, "integral_separation_threshold": 1.5},
                "performance": {"overshoot_l_min": 0.4, "overshoot_percent": 8.0, "settling_time_s": 35.0},
            }
        ]

        prompt = _judgement_prompt(fallback, "减少超调", memory)

        self.assertIn("最近最多 5 次历史阶跃响应记忆", prompt)
        self.assertIn('"kp": 1.2', prompt)
        self.assertIn('"settling_time_s": 35.0', prompt)


if __name__ == "__main__":
    unittest.main()
