"""Time limits for scoring a camera turn and issuing a physical request."""
from dataclasses import dataclass
from math import isfinite

TURN_SECONDS = 4.0
SCORE_GRACE_MS = 250
MAX_SCORE_AGE_MS = 350
MAX_DRIVE_AGE_MS = 150


@dataclass(frozen=True)
class MotionRequest:
    captured: float
    expires: float | None = None


class FreezeWindow:
    def __init__(self, opened, grace_ms=SCORE_GRACE_MS):
        self.opened = opened
        self.closed = opened + TURN_SECONDS
        self.grace_ms = grace_ms
        self.settled = self.closed + grace_ms / 1000
        self.id = round(opened * 1_000_000)

    def offsets(self, captured, arrived):
        return (round((captured - self.opened) * 1_000_000),
                round((arrived - self.opened) * 1_000_000))

    def classify(self, captured, arrived):
        """Return 'reject', 'score_only' or 'request'. All cutoffs use the same Pi clock."""
        if not (isfinite(captured) and isfinite(arrived)):
            return "reject"
        observed, processed = self.offsets(captured, arrived)
        close = round(TURN_SECONDS * 1_000_000)
        age = processed - observed
        if not 0 <= observed < close or not 0 <= age <= MAX_SCORE_AGE_MS * 1000:
            return "reject"
        if processed >= close + self.grace_ms * 1000:
            return "reject"
        if processed < close and age < MAX_DRIVE_AGE_MS * 1000:
            return "request"
        return "score_only"

    def request(self, captured):
        return MotionRequest(captured, min(self.closed, captured + MAX_DRIVE_AGE_MS / 1000))
