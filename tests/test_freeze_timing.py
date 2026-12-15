import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from buddy.core import Controller
from buddy.freeze_timing import FreezeWindow
from buddy.games import Games
from buddy.motion import SerialGuard
from buddy.runtime import Runtime
from buddy.voice import StoryWorker
from scripts.freeze_study import FIELDS, compare, export_run, read_trials, replay


class TimingTests(unittest.TestCase):
    def test_window_boundaries(self):
        window = FreezeWindow(10)
        for seen, arrived, expected in [
                (9.999, 10.01, "reject"), (10.1, 10.099, "reject"), (10.0, 10.01, "request"),
                (11, 11.149, "request"), (11, 11.15, "score_only"), (11, 11.35, "score_only"),
                (11, 11.351, "reject"), (13.9, 14, "score_only"), (13.96, 14.249, "score_only"),
                (13.96, 14.25, "reject"), (14, 14.01, "reject")]:
            with self.subTest(seen=seen, arrived=arrived):
                self.assertEqual(window.classify(seen, arrived), expected)

    def test_identical_inputs_only_proposed_credits_a_delayed_on_time_hand(self):
        events = [("release", 3200, 3250), ("thumb", 3920, 4120)]
        self.assertEqual(replay(events, 0, 0), (0, 0, 0))
        self.assertEqual(replay(events, 250, 0), (1, 0, 0))
        for grace in (0, 250):
            self.assertEqual(replay([("release", 500, 510), ("thumb", 4040, 4070)], grace, 0), (0, 0, 0))
            self.assertEqual(replay([*events, ("stop", 4100, 4100)], grace, 0), (0, 0, 0))
            self.assertEqual(replay([("start", 0, 0), ("thumb", 1500, 1550)], grace, 0), (0, 0, 0))

    def test_acceptance_does_not_depend_on_timer_callback_order(self):
        for ran_timer in (False, True):
            game = Games()
            game.start("freeze", 0, camera=True)
            game.input("release", 2.0, 2.1)
            if ran_timer:
                game.tick(4.02)
            effects = game.input("thumb", 3.92, 4.12)
            self.assertTrue(any(k == "reward" for k, _ in effects))
            self.assertFalse(any(k == "pulse" for k, _ in effects))
            game.input("release", 3.93, 4.13)
            game.input("thumb", 3.95, 4.14)
            self.assertEqual(game.points, 1)

    def test_old_frame_never_reopens_a_stopped_or_new_turn(self):
        c = Controller(StoryWorker())
        c.handle("camera", True, 0)
        c.handle("game", "freeze", 0)
        c.handle("stop", None, 3.94)
        c.handle("game", "freeze", 4.0)
        sample = {"faces": 0, "smile": 0, "surprise": 0, "gesture": "release"}
        c.frame(sample, 4.01, 4.02)
        c.frame({**sample, "gesture":"thumb"}, 3.92, 4.12)
        self.assertEqual(c.game.points, 0)
        c.handle("camera", False, 4.2)
        c.frame({**sample, "gesture":"thumb"}, 4.02, 4.21)
        self.assertEqual(c.game.name, "")

    def test_serial_rechecks_at_dispatch(self):
        clock = [4.0]
        guard = SerialGuard("mock", True, clock=lambda:clock[0])
        guard.serial = MagicMock()
        guard.synced = guard.status["armed"] = True
        guard.ticket = 7
        guard.ticket_time = guard.status_time = 3.99
        req = FreezeWindow(0).request(3.92)
        self.assertFalse(guard.pulse(req.captured, req.expires))
        guard.serial.write.assert_not_called()

    def test_trace_logging_and_export_include_a_missed_turn(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"BUDDY_TIMING_LOG":"1"}):
            r = Runtime(data=directory)
            try:
                r.act("camera", True, 1)
                r.act("game", "freeze", 2)
                first = r.controller.game.window.id
                r.act("stop", now=3)
                r.act("game", "freeze", 4)
                second = r.controller.game.window.id
                vals = {"faces":0, "smile":0, "surprise":0, "gesture":"thumb"}
                r.controller.frame({**vals, "gesture":"release"}, 6.0, 6.05)
                r.controller.frame(vals, 7.92, 8.12)
                r.apply(8.12)
                self.assertEqual(r.controller.game.points, 1)
            finally:
                r.close()
            file = next((Path(directory)/"runs").glob("*.jsonl"))
            rows = export_run(file)
            self.assertEqual([rr[0] for rr in rows if rr[2]=="start"], [f"{r.session}-{first}",f"{r.session}-{second}"])
            self.assertEqual(rows[-1][2:], ("thumb",3920.0,4120.0))
            self.assertTrue(all(rr[1]=="" for rr in rows))

    def test_synthetic_comparison_keeps_denominators(self):
        path = Path(__file__).resolve().parents[1]/"examples/freeze_timing_synthetic.csv"
        trials = read_trials(path)
        rows = compare(trials, [0])
        self.assertEqual(len(rows), 16)
        self.assertEqual(sum(r["points"] for r in rows if r["policy"]=="strict"), 2)
        self.assertEqual(sum(r["points"] for r in rows if r["policy"]=="score_grace"), 4)
        self.assertTrue(all(not r["expired_requests"] for r in rows))
        self.assertEqual(replay([], 250, 0), (0,0,0))

    def test_bad_input_cannot_seed_results(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"trial.csv"
            for event in (["a","","start",0,0], ["a","1","thumb",2,1]):
                with p.open("w",newline="") as f:
                    w=csv.writer(f); w.writerow(FIELDS); w.writerow(event)
                with self.assertRaises(ValueError):
                    read_trials(p)
        game=Games()
        game.start("freeze",0,camera=True)
        self.assertEqual(game.input("thumb",float("nan"),.3),[])


if __name__ == "__main__":
    unittest.main()
