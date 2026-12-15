"""Frontal speaker-side estimates from synchronized left and right PCM samples."""
from collections import deque
from dataclasses import dataclass
import math
import random


@dataclass(frozen=True)
class Estimate:
    baseline: str
    side: str
    correlation: float


def estimate(left, right, rate, spacing=.12):
    """Positive lag means the signal arrived at the physical left mic first."""
    unknown = Estimate("uncertain", "uncertain", 0.0)
    if rate < 8000 or len(left) != len(right) or len(left) < 120:
        return unknown
    # Keep a short window and a known sampling rate on the integrated 48 kHz input.
    stride = max(1, round(rate / 16000))
    left, right = list(left[::stride]), list(right[::stride])
    rate = rate / stride
    if len(left) > 400:
        # Use the strongest voiced window, avoiding selection based on its side.
        width = min(320, len(left))
        pos = max(range(0, len(left) - width + 1, width // 2),
                  key=lambda j: sum(abs(a)+abs(b) for a,b in zip(left[j:j+width:4],right[j:j+width:4])))
        left, right = left[pos:pos+width], right[pos:pos+width]
    if left == right or max(right)-min(right)<70 or max(left)-min(left)<70:
        return unknown
    left_mean, right_mean = sum(left)/len(left), sum(right)/len(right)
    left = [x-left_mean for x in left]
    right = [x-right_mean for x in right]
    limit = math.ceil(rate * spacing / 343)
    n = len(left)-2*limit
    if n < 32:
        return unknown
    ref = left[limit:limit+n]
    energy = sum(x*x for x in ref)
    if energy < n*35**2:
        return unknown
    scores = {}
    for lag in range(-limit, limit+1):
        shifted = right[limit+lag:limit+lag+n]
        power = sum(y*y for y in shifted)
        scores[lag] = (sum(x*y for x,y in zip(ref,shifted))/math.sqrt(energy*power)
                       if power >= n*35**2 else 0.0)
    lag = max(scores,key=scores.get)
    side = "centre" if abs(lag) <= max(1, round(rate*spacing/343*.22)) else ("left" if lag>0 else "right")
    peak = scores[lag]
    rival = max((s for offset,s in scores.items() if abs(offset-lag)>1),default=0.0)
    return Estimate(side,side if peak>=.60 and peak-rival>=.07 else "uncertain",round(peak,3))


class WakeDirection:
    """Release one orientation decision per utterance, from three recent blocks."""
    def __init__(self):
        self.windows = deque(maxlen=3)
        self.sent = False
        self.muted_until = float("-inf")

    def observe(self, result, stamp, playback):
        if playback:
            self.muted_until = stamp + .4
        if stamp <= self.muted_until:
            self.windows.clear()
            return
        if self.windows and not 0 <= stamp-self.windows[-1][0] <= .085:
            self.windows.clear()
        self.windows.append((stamp,result))

    def on_words(self, words, final, stamp):
        answer = None
        if "buddy" in words and "stop" not in words and "pause" not in words and not self.sent:
            # A later partial may provide the first complete voiced window.
            if self.windows and stamp>self.muted_until and (len(self.windows)==3 or final):
                self.sent=True
                last=self.windows[-1][1]
                recent=[v.side for t,v in self.windows if 0<=stamp-t<=.26]
                trusted=last.side if len(recent)==3 and len(set(recent))==1 else "uncertain"
                answer={"side":trusted,"single_window":last.baseline,"correlation":last.correlation}
        if final:
            self.sent=False
            self.windows.clear()
        return answer


def sample_pair(lag, seed=9):
    rng=random.Random(seed)
    raw=[rng.randrange(-3500,3501) for _ in range(360)]
    return raw[12:332],[round(.86*x)+rng.randrange(-20,21) for x in raw[12-lag:332-lag]]


def demo():
    for label,lag in (("left",4),("centre",0),("right",-4)):
        gate=WakeDirection()
        for i in range(3):
            a,b=sample_pair(lag,10+i)
            gate.observe(estimate(a,b,16000),i*.05,False)
        out=gate.on_words(["buddy"],True,.11)
        assert out and out["side"]==label
        print(f"Simulated {label} call -> {label}: "+("stay still" if label=="centre" else f"request one {label} pivot"))
    a,b=sample_pair(3)
    assert estimate(a,a,16000).side=="uncertain"
    print("Duplicated mono -> uncertain: stay still. No motor device was opened.")
