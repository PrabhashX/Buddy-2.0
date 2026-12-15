import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from buddy.direction import WakeDirection, estimate, sample_pair
from buddy.learning import DEFAULT, train
from buddy.ros_nodes import InputGate
from buddy.runtime import Runtime
from buddy.study import manifest, read, audio, faces, relay, motion


class Study(unittest.TestCase):
    def test_no_overwrite_and_balanced_protocols(self):
        with tempfile.TemporaryDirectory() as td:
            manifest(td)
            a,b,c=[read(Path(td)/(s+".csv")) for s in "ABC"]
            self.assertEqual((len(a),len(b),len(c)),(48,60,12))
            self.assertEqual(sum(r["target"]=="none" for r in a),12)
            self.assertEqual(sum(r["hint"]=="full" and r["round"]=="1" for r in c),3)
            with self.assertRaises(FileExistsError):
                manifest(td)

    def test_abstentions_and_misses_stay_in_denominators(self):
        rows=[dict(trial="1",condition="quiet",target="left",wake="1",single_window="right",gate="uncertain",delay_ms=""),
              dict(trial="2",condition="noise",target="right",wake="0",single_window="miss",gate="miss",delay_ms=""),
              dict(trial="3",condition="noise",target="none",wake="1",single_window="left",gate="left",delay_ms="12")]
        out=audio(rows)
        self.assertEqual(out["single_window"]["wrong_side"]["rate"],.5)
        self.assertEqual(out["gate"]["control_turn"]["rate"],1)
        self.assertIsNone(out["gate"]["correct_accepted"]["rate"])
        with self.assertRaises(ValueError):
            audio(rows+rows)

    def test_disjoint_groups(self):
        test=[dict(split="test",label="neutral",visible="1",smile=".52",surprise=".49",group="V1")]
        with self.assertRaises(ValueError):
            faces(test,[dict(group="V1")],DEFAULT)
        out=faces(test,[],DEFAULT)
        self.assertEqual(out["strongest"]["wrong_expressive"]["count"],1)
        self.assertEqual(out["gate"]["visible_coverage"]["count"],0)

    def test_first_miss_without_retry(self):
        x=relay([dict(pair="X",round="1",first="miss",retry="none",hint="full"),
                 dict(pair="X",round="2",first="correct",retry="",hint="targeted")])
        self.assertEqual(x["full"]["recovered"]["rate"],0)
        self.assertIsNone(x["targeted"]["recovered"]["rate"])

    def test_unmatched_simulation(self):
        with self.assertRaises(ValueError):
            motion([dict(source="simulated",case="left",repeat="1",policy="guard",cm="60",expected="1",permit="1")])

    def test_silent_channel_and_discontinuous_audio(self):
        left,right=sample_pair(4)
        self.assertEqual(estimate(left,[0]*len(left),16000).baseline,"uncertain")
        w=WakeDirection()
        for t in (0,.05,.23):
            w.observe(estimate(left,right,16000),t,False)
        self.assertEqual(w.on_words(["buddy"],True,.24)["side"],"uncertain")

    def test_no_queued_turn_after_operator_stop(self):
        with tempfile.TemporaryDirectory() as td:
            r=Runtime(data=td)
            try:
                import time
                t=time.monotonic()
                r.guard.pulse=Mock()
                r.operator_at=t
                r.enqueue("speaker_direction",{"side":"left"},t)
                r.act("stop")
                r.tick()
                r.guard.pulse.assert_not_called()
            finally:
                r.close()

    def test_camera_requires_explicit_boolean(self):
        gate=InputGate("ok")
        m=dict(v=1,session="ok",source="x",seq=1,stamp=10,payload={"action":"operator"})
        gate.accept(m,10)
        m.update(seq=2,payload={"action":"camera","value":"yes"})
        self.assertIsNone(gate.accept(m,10))


if __name__=="__main__":
    unittest.main()
