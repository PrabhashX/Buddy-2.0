"""Run a simulated full robot turn against the compiled, unchanged ESP32 sketch."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from buddy.motion import SerialGuard
from buddy.runtime import Runtime


class BenchPort:
    def __init__(self, bridge):
        self.bridge = bridge
        self.incoming = bytearray()
        self.drive = self.armed = False
        self.pulse_writes = 0

    def exchange(self, line):
        self.bridge.stdin.write(line + "\n")
        self.bridge.stdin.flush()
        for reply in self.bridge.stdout:
            if reply.startswith("END "):
                _, drive, armed = reply.split()
                self.drive, self.armed = drive == "1", armed == "1"
                return
            self.incoming.extend(reply.encode("ascii"))
        raise RuntimeError("The compiled sketch bridge exited early.")

    @property
    def in_waiting(self):
        return len(self.incoming)

    def read(self, n):
        reply = bytes(self.incoming[:n])
        del self.incoming[:n]
        return reply

    def write(self, data):
        self.pulse_writes += int(data.startswith((b"P ",b"L ",b"R ")))
        self.exchange("WIRE " + data.decode("ascii").strip())
        return len(data)

    def close(self):
        pass  # The caller owns the subprocess lifetime.


def run(executable):
    with tempfile.TemporaryDirectory() as temp, subprocess.Popen(
        [str(executable.resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as bridge:
        port = BenchPort(bridge)
        ms = 0
        clock = lambda: ms / 1000.0
        app = Runtime(data=temp)
        app.guard = SerialGuard("bench", True, lambda *a, **kw: port, clock)

        def advance(duration, cm=65, arm=False, stop=False):
            nonlocal ms
            for _ in range(0, duration, 10):
                ms += 10
                port.exchange(f"AT {ms} {cm} {int(arm)} {int(stop)}")
                app.operator_at = clock()
                app.tick()

        def frame(gesture):
            sample = {"faces": 1, "smile": .88, "surprise": .08, "gesture": gesture}
            app.enqueue("frame", (app.generation, sample), clock())
            app.tick()

        def check(ok, label):
            if not ok:
                raise AssertionError(label)
            print("PASS", label)

        try:
            with patch("time.monotonic", clock):
                advance(200)
                port.exchange("HOLD 1")
                check(app.guard.synced and not port.armed, "Pi and firmware exchanged challenges and booted disarmed")
                app.enqueue("speech", ("story", "forest"), clock())
                app.tick()
                app.act("vote", True)
                check(app.state()["story_source"] == "local" and app.controller.preferences.choose() == "forest",
                      "recognised story intent completed and its vote updated the recommendation")
                app.act("camera", True)
                app.act("face_opt", True)
                frame("release")
                check(app.state()["face"] == "happy", "opt-in facial cue reached the screen state")
                advance(60, arm=True)
                advance(70)
                check(port.armed and app.guard.status["armed"], "simulated physical button armed the actual sketch")
                app.act("game", "freeze")
                frame("thumb")
                check(not port.drive, "thumb already held at the invitation could not move the robot")
                frame("release")
                frame("thumb")
                check(port.drive and app.state()["points"] == 1, "fresh game gesture enabled the sketch output")
                advance(90, cm=15)
                check(not port.drive and not port.armed, "near sonar echo cut the motor output and disarmed the guard")
                advance(100)
                check(not port.armed, "restoring a clear echo did not re-arm")
                frame("palm")
                check(app.state()["game"] == "" and not port.drive, "palm stopped play and the drive stayed off")
                advance(70, arm=True)
                advance(100)
                check(port.armed and app.guard.status["armed"], "clear path and a new press armed the timing trial")
                app.act("game", "freeze")
                opened = clock()
                for _ in range(19):
                    advance(200)
                    frame("release")
                advance(320)
                before = port.pulse_writes
                late_hand = {"faces": 1, "smile": .88, "surprise": .08, "gesture": "thumb"}
                app.enqueue("frame", (app.generation, late_hand), opened + 3.92)
                app.tick()
                check(app.state()["points"] == 1 and port.armed and not port.drive and port.pulse_writes == before,
                      "a 3.92 s gesture processed at 4.12 s earned one point and sent zero motor commands")
                app.act("game", "relay")
                check(not port.armed and not port.drive, "entering Secret Story Relay disarmed the compiled sketch")
                for symbol in ("thumb","victory","fist"):
                    app.act("relay_pick", symbol)
                for _ in range(3):
                    app.act("relay_next")
                for symbol in ("thumb","fist","fist"):
                    app.act("relay_pick", symbol)
                app.act("relay_next")
                for symbol in ("thumb","victory","fist"):
                    app.act("relay_pick", symbol)
                check(app.state()["relay"]["solved"] and port.pulse_writes == before and not port.drive,
                      "a complete two-player message, hint and repair issued zero motor commands")
                app.enqueue("speaker_direction",{"side":"left"},clock())
                app.tick()
                check(port.pulse_writes==before and not port.drive,"an accepted sound direction stayed stationary in the relay")
                advance(80,arm=True)
                advance(110)
                check(not port.armed and not port.drive, "re-arm during relay remained inhibited")
                app.act("stop")
                advance(80,arm=True)
                advance(110)
                port.exchange("HOLD 1")
                app.enqueue("speaker_direction",{"side":"left"},clock())
                app.tick()
                check(port.drive and port.pulse_writes==before+1,"a fresh left call reached the held, armed firmware pivot")
                port.exchange("HOLD 0")
                check(not port.drive and not port.armed,"releasing turn permission stopped the active pivot")
        finally:
            app.close()
            bridge.stdin.write("QUIT\n")
            bridge.stdin.close()
            try:
                bridge.wait(timeout=5)
            except subprocess.TimeoutExpired:
                bridge.kill()
                bridge.wait()
                raise
        if bridge.returncode:
            raise RuntimeError("The native sketch ended with an error.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bridge", type=Path, help="The compiled tests/native/sketch_bridge.cpp executable")
    run(parser.parse_args().bridge)
