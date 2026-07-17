import unittest

from control.signal_filter import FirstOrderLowPassFilter, SpikeRejectingEmaFilter


class TestSignalFilter(unittest.TestCase):
    def test_rejects_single_spike(self):
        signal_filter = SpikeRejectingEmaFilter(window=5, alpha=0.5, spike_threshold=0.5)
        values = [10.0, 10.1, 9.9]
        for value in values:
            filtered = signal_filter.update(value)

        before_spike = filtered
        after_spike = signal_filter.update(14.0)

        self.assertAlmostEqual(after_spike, before_spike)

    def test_tracks_normal_change_with_ema(self):
        signal_filter = SpikeRejectingEmaFilter(window=5, alpha=0.5, spike_threshold=10.0)
        signal_filter.update(10.0)

        filtered = signal_filter.update(12.0)

        self.assertAlmostEqual(filtered, 11.0)

    def test_first_order_low_pass_filter(self):
        signal_filter = FirstOrderLowPassFilter(alpha=0.25)
        self.assertAlmostEqual(signal_filter.update(10.0), 10.0)
        self.assertAlmostEqual(signal_filter.update(14.0), 11.0)

        signal_filter.set_alpha(0.5)
        self.assertAlmostEqual(signal_filter.update(15.0), 13.0)


if __name__ == "__main__":
    unittest.main()
