"""Two short games sharing a release latch, explicit turns and an immediate pause."""
from math import isfinite
from .freeze_timing import FreezeWindow, MotionRequest, SCORE_GRACE_MS

class Games:
    def __init__(self, grace_ms=SCORE_GRACE_MS):
        self.grace_ms = grace_ms
        self.camera_timed = False
        self.window = None
        self.last_capture = float("-inf")
        self.name = ""
        self.phase = "idle"
        self.round = self.points = 0
        self.released = False
        self.until = 0.0

    def stop(self):
        self.__init__(self.grace_ms)

    def start(self, name, now, camera=False):
        self.stop()
        self.name = name
        self.camera_timed = camera and name == "freeze"
        self.released = True
        return self.prompt(now)

    def prompt(self, now):
        self.round += 1
        self.phase = "decoy" if self.name=="simon" and self.round%2==0 else "invite"
        self.until = now + 4.0
        if self.camera_timed:
            self.window = FreezeWindow(now, self.grace_ms)
            self.released = False
            self.last_capture = float("-inf")
            return [("freeze_window", {"turn": self.window.id, "round": self.round, "opened": now}),
                    ("prompt", "Show a thumbs-up to dance!")]
        if self.name=="simon":
            message = "Thumbs up!" if self.phase=="decoy" else "Simon says thumbs up!"
        else:
            message = "Show a thumbs-up to dance!"
        return [("prompt",message)]

    def input(self, gesture, now, arrived=None, origin="panel"):
        if gesture=="palm":
            self.stop()
            return [("stop","palm")]
        if self.window and gesture in ("release", "thumb"):
            return self.camera_input(gesture, now, now if arrived is None else arrived, origin)
        if gesture=="release":
            self.released=True
            return []
        if gesture!="thumb" or not self.name:
            return []
        available, self.released = self.released, False
        if not available or self.phase not in ("invite","decoy") or now >= self.until:
            return []
        if self.phase=="decoy":
            self.phase,self.until="rest",now+1.8
            return [("prompt","That was a trick. Wait for Simon says.")]
        self.points += 1
        if self.name=="freeze":
            self.phase,self.until="beat",now+1.1
            return [("beat","Dance!"),("reward","One beat!"),("pulse",MotionRequest(now))]
        self.phase,self.until="rest",now+1.8
        return [("reward","One point!"),("prompt","Good listening!")]

    def camera_input(self, gesture, captured, arrived, origin):
        if not (isfinite(captured) and isfinite(arrived)):
            return []
        window = self.window
        verdict = window.classify(captured, arrived)
        outcome = "ignored"
        effects = []
        if (self.phase in ("invite", "settle") and verdict != "reject"
                and captured >= self.last_capture):
            self.last_capture = captured
            if gesture == "release":
                self.released = True
                outcome = "released"
            elif self.released:
                self.released = False
                self.points += 1
                outcome = verdict
                if verdict == "request":
                    self.phase, self.until = "beat", arrived + 1.1
                    effects = [("beat", "Dance!"), ("reward", "One beat!"), ("pulse", window.request(captured))]
                else:
                    self.phase, self.until = "rest", arrived + 1.8
                    effects = [("reward", "One point!"), ("prompt", "You got the point! I'll stay still this beat.")]
        observed, processed = window.offsets(captured, arrived)
        entry = {"turn": window.id, "gesture": gesture, "origin": origin, "outcome": outcome,
                 "capture_ms": observed / 1000, "arrival_ms": processed / 1000}
        return [("freeze_sample", entry), *effects]

    def tick(self, now):
        if not self.name or now < self.until:
            return []
        if self.window and self.phase == "invite" and now < self.window.settled:
            self.phase, self.until = "settle", self.window.settled
            return [("prompt", "Time!")]
        if self.phase=="beat":
            self.phase,self.until="rest",now+2
            return [("prompt","Freeze!")]
        if self.phase in ("invite","decoy","settle"):
            decoy = self.phase=="decoy"
            self.phase,self.until="rest",now+1.5
            if decoy:
                self.points += 1
            return [("prompt","Well spotted!" if decoy else "Try the next round.")]
        if self.round >= 3:
            points=self.points
            self.stop()
            return [("complete",f"Game finished with {points} points.")]
        return self.prompt(now)
