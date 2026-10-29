import unittest

from classic_tracking import ClassicTargetTracker


def candidate(x, y=100, area=100):
    return {"center": (x, y), "measurement_point": (x, y + 5), "area": area}


class ClassicTrackingTests(unittest.TestCase):
    def acquire(self, tracker):
        self.assertIsNone(tracker.update([candidate(100)], 0))
        self.assertIsNone(tracker.update([candidate(102)], .05))
        self.assertIsNotNone(tracker.update([candidate(104)], .1))

    def test_requires_stable_unambiguous_start(self):
        tracker = ClassicTargetTracker()
        for time in (0, .05, .1):
            self.assertIsNone(tracker.update([candidate(100), candidate(200)], time))
        self.assertEqual(tracker.status, "searching")
        self.assertEqual(tracker.reason, "ambiguous_start")

    def test_follows_nearby_target_instead_of_larger_distractor(self):
        tracker = ClassicTargetTracker()
        self.acquire(tracker)
        distractor, target = candidate(200, area=200), candidate(106)
        self.assertIs(tracker.update([distractor, target], .15), target)
        self.assertEqual(tracker.track_id, 1)

    def test_short_gap_does_not_create_measurement(self):
        tracker = ClassicTargetTracker()
        self.acquire(tracker)
        self.assertIsNone(tracker.update([], .15))
        self.assertEqual(tracker.status, "missing")
        self.assertIsNotNone(tracker.update([candidate(108)], .2))
        self.assertEqual(tracker.track_id, 1)

    def test_ambiguous_candidates_suspend_measurement(self):
        tracker = ClassicTargetTracker()
        self.acquire(tracker)
        self.assertIsNone(tracker.update([candidate(104), candidate(105)], .15))
        self.assertEqual(tracker.reason, "ambiguous_candidates")

    def test_long_loss_requires_explicit_restart_with_new_identity(self):
        tracker = ClassicTargetTracker()
        self.acquire(tracker)
        self.assertIsNone(tracker.update([candidate(104)], .5))
        self.assertEqual(tracker.status, "lost")
        self.assertIsNone(tracker.update([candidate(104)], .55))
        tracker.reset()
        self.acquire(tracker)
        self.assertEqual(tracker.track_id, 2)

    def test_large_jump_and_area_change_are_rejected(self):
        for target in (candidate(200), candidate(104, area=1000)):
            with self.subTest(target=target):
                tracker = ClassicTargetTracker()
                self.acquire(tracker)
                self.assertIsNone(tracker.update([target], .15))

    def test_gates_use_video_time_at_different_frame_rates(self):
        for fps in (24, 60):
            with self.subTest(fps=fps):
                tracker = ClassicTargetTracker()
                for index in range(fps // 2 + 1):
                    time = index / fps
                    measurement = tracker.update([candidate(100 + 40 * time)], time)
                self.assertEqual(measurement["center"], (120, 100))
                self.assertEqual(tracker.track_id, 1)

    def test_clock_regression_and_nan_are_rejected(self):
        tracker = ClassicTargetTracker()
        tracker.update([], 1)
        for time in (1, .5, float("nan")):
            with self.subTest(time=time), self.assertRaises(ValueError):
                tracker.update([], time)


if __name__ == "__main__":
    unittest.main()
