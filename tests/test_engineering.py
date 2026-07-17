import unittest

from control.engineering import engineering_to_ma, ma_to_engineering, range_percent


class TestEngineeringConversion(unittest.TestCase):
    def test_ma_to_engineering_uses_standard_4_20_formula(self):
        self.assertAlmostEqual(ma_to_engineering(4.0, 0.0, 33.33), 0.0)
        self.assertAlmostEqual(ma_to_engineering(20.0, 0.0, 33.33), 33.33)
        self.assertAlmostEqual(ma_to_engineering(12.0, 0.0, 50.0), 25.0)

    def test_engineering_to_ma_is_inverse(self):
        self.assertAlmostEqual(engineering_to_ma(0.0, 0.0, 33.33), 4.0)
        self.assertAlmostEqual(engineering_to_ma(33.33, 0.0, 33.33), 20.0)
        self.assertAlmostEqual(engineering_to_ma(25.0, 0.0, 50.0), 12.0)

    def test_range_percent_is_clamped_for_visualization(self):
        self.assertAlmostEqual(range_percent(25.0, 0.0, 50.0), 50.0)
        self.assertAlmostEqual(range_percent(-5.0, 0.0, 50.0), 0.0)
        self.assertAlmostEqual(range_percent(55.0, 0.0, 50.0), 100.0)


if __name__ == "__main__":
    unittest.main()
