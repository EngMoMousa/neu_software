"""Conservative single-object association. Predictions are never measurements."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class TrackingConfig:
    max_speed: float = 120.0  # canvas pixels / video second
    position_tolerance: float = 6.0
    max_gap: float = 0.35  # video seconds, not wall-clock time
    area_ratio: float = 2.5
    confirm_seconds: float = 0.08
    confirm_samples: int = 3


class ClassicTargetTracker:
    def __init__(self, config=None):
        self.config = config or TrackingConfig()
        self.next_track_id = 1
        self.reset()

    def reset(self):
        self.status = "searching"
        self.reason = "no_target"
        self.track_id = None
        self.last = None
        self.last_time = None
        self.velocity = (0.0, 0.0)
        self.pending = None
        self.pending_time = None
        self.pending_start = None
        self.pending_count = 0
        self.input_time = None

    def _distance(self, left, right):
        return math.hypot(left[0] - right[0], left[1] - right[1])

    def _compatible(self, candidate, previous, elapsed):
        ratio = candidate["area"] / max(previous["area"], 1e-9)
        distance = self._distance(candidate["center"], previous["center"])
        return (1 / self.config.area_ratio <= ratio <= self.config.area_ratio
                and distance <= self.config.position_tolerance + self.config.max_speed * elapsed)

    def update(self, candidates, video_time):
        if not math.isfinite(video_time):
            raise ValueError("Tracking requires a finite video timestamp")
        if self.input_time is not None and video_time <= self.input_time:
            raise ValueError("Video timestamps must increase; reset tracker at video restart")
        self.input_time = video_time
        # A confirmed identity is never silently replaced after a long loss.
        if self.status == "lost":
            return None
        if self.last is None:
            return self._acquire(candidates, video_time)

        elapsed = video_time - self.last_time
        if elapsed > self.config.max_gap:
            self.status, self.reason = "lost", "gap_timeout"
            return None
        predicted = tuple(p + v * elapsed for p, v in zip(self.last["center"], self.velocity))
        matches = [candidate for candidate in candidates
                   if self._compatible(candidate, self.last, elapsed)]
        matches.sort(key=lambda candidate: self._distance(candidate["center"], predicted))
        if not matches:
            self.status, self.reason = "missing", "no_compatible_candidate"
            return None
        if len(matches) > 1:
            first = self._distance(matches[0]["center"], predicted)
            second = self._distance(matches[1]["center"], predicted)
            if second - first < self.config.position_tolerance:
                self.status, self.reason = "missing", "ambiguous_candidates"
                return None
        candidate = matches[0]
        observed_velocity = tuple((a - b) / elapsed for a, b in zip(candidate["center"], self.last["center"]))
        self.velocity = tuple(0.5 * a + 0.5 * b for a, b in zip(self.velocity, observed_velocity))
        self.last, self.last_time = candidate, video_time
        self.status, self.reason = "tracking", "associated"
        return candidate

    def _acquire(self, candidates, video_time):
        # Multiple initial detections do not provide an unambiguous identity.
        if len(candidates) != 1:
            self.pending = None
            self.pending_count = 0
            self.status = "searching"
            self.reason = "ambiguous_start" if candidates else "no_target"
            return None
        candidate = candidates[0]
        elapsed = video_time - self.pending_time if self.pending is not None else None
        if (self.pending is None or elapsed <= 0 or elapsed > self.config.max_gap
                or not self._compatible(candidate, self.pending, elapsed)):
            self.pending_start, self.pending_count = video_time, 1
        else:
            self.pending_count += 1
        self.pending, self.pending_time = candidate, video_time
        self.status, self.reason = "acquiring", "confirming_target"
        if (self.pending_count >= self.config.confirm_samples
                and video_time - self.pending_start + 1e-9 >= self.config.confirm_seconds):
            self.last, self.last_time = candidate, video_time
            self.track_id = self.next_track_id
            self.next_track_id += 1
            self.status, self.reason = "tracking", "target_confirmed"
            return candidate
        return None
