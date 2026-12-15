import itertools
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from buddy.core import Controller
from buddy.relay import OBJECTS, SCENES, StoryRelay, hosted_relay, story_lines
from buddy.ros_nodes import InputGate
from buddy.runtime import Runtime
from buddy.vision import RelayPose
from buddy.voice import StoryWorker, command

CODE = ("thumb","victory","fist")


def perform(r, code=CODE):
    r.start(0)
    for i, symbol in enumerate(code, 1):
        r.pick(symbol, i)
    r.next(4)
    r.next(5)
    r.next(6)


class FakeService:
    def __init__(self):
        self.token = None
        self.replies = []
    def start(self, token, code):
        self.token = token
        return True
    def poll(self):
        pending, self.replies = self.replies, []
        return pending


class RelayTests(unittest.TestCase):
    def test_all_twenty_seven_secrets_round_trip(self):
        for code in itertools.product(OBJECTS, repeat=3):
            with self.subTest(code=code):
                r=StoryRelay()
                perform(r,code)
                self.assertEqual(story_lines(" ".join(r.lines),code), r.lines)
                for i,symbol in enumerate(code,7):
                    effects=r.pick(symbol,i)
                self.assertTrue(r.solved)
                self.assertEqual(effects[0][1]["attempt"],1)
                self.assertFalse(any(k=="pulse" for k,_ in effects))

    def test_hint_targets_first_mismatch_includes_same_line(self):
        for mode in ("full","targeted"):
            for slot in range(3):
                r=StoryRelay(hint=mode)
                perform(r)
                wrong=list(CODE)
                wrong[slot]=CODE[(slot+1)%3]
                for i,symbol in enumerate(wrong,7):
                    effects=r.pick(symbol,i)
                hint=effects[-1][1]
                self.assertIn(r.lines[slot],hint)
                self.assertEqual(sum(line in hint for line in r.lines), 3 if mode=="full" else 1)
                r.next(11)
                for i,symbol in enumerate(CODE,12):
                    effects=r.pick(symbol,i)
                self.assertTrue(r.solved)
                self.assertEqual(effects[0][1]["attempt"],2)

    def test_second_miss_and_condition_order(self):
        for order, expected in [("targeted-first",["targeted","full"]),("full-first",["full","targeted"])]:
            r=StoryRelay(hint=order)
            for mode in expected:
                perform(r)
                self.assertEqual(r.hint,mode)
                for attempt in (0,1):
                    for i in range(3):
                        r.pick("fist",10+attempt*5+i)
                    if attempt==0:
                        r.next(13)
                self.assertFalse(r.solved)
                self.assertEqual(r.phase,"finished")
                self.assertEqual(r.pick("victory",30),[])

    def test_camera_requires_new_presence_and_rejects_old_frames(self):
        pose=RelayPose()
        self.assertIsNone(pose.read("Victory",True,0))
        self.assertEqual(pose.read("Victory",True,.2),"victory")
        self.assertIsNone(pose.read(None,True,.4))
        self.assertIsNone(pose.read(None,True,.6))
        self.assertIsNone(pose.read(None,False,.8))
        self.assertEqual(pose.read(None,False,1.0),"release")
        r=StoryRelay()
        r.start(2)
        r.camera("release",1.9,2.1)
        r.camera("thumb",2.01,2.1)
        self.assertEqual(r.code,[])
        r.camera("release",2.02,2.1)
        r.camera("thumb",2.03,2.1)
        r.camera("thumb",2.04,2.1)
        r.camera("release",2.1,2.7)
        r.camera("victory",2.72,2.75)
        self.assertEqual(r.code,["thumb"])

    def test_late_or_cancelled_ai_reply_cannot_overwrite_a_clue(self):
        worker=FakeService()
        r=StoryRelay(worker)
        perform(r)
        self.assertEqual(r.phase,"waiting")
        old=worker.token
        r.tick(8.01)
        self.assertEqual((r.source,r.phase),("local","listen"))
        lines=r.lines
        worker.replies=[(old,"A lantern softly glowed. A rabbit hopped away. A pebble rolled away.")]
        r.tick(8.1)
        self.assertEqual(r.lines,lines)
        r.clear()
        worker.replies=[(old,"A lantern softly glowed. A rabbit hopped away. A pebble rolled away.")]
        r.tick(10)
        self.assertEqual((r.phase,r.lines),("",()))

    def test_hosted_clue_must_be_decodable_and_moderated(self):
        good="A lantern softly glowed. A rabbit hopped away. A pebble rolled away."
        for invalid in (good.replace("rabbit","lantern"),good+" Another sentence.",
                        good.replace("softly","thumbs"),good.replace("rabbit","rabbit and pebble")):
            self.assertFalse(story_lines(invalid,CODE))
        api=MagicMock()
        client=api.OpenAI.return_value
        client.responses.create.return_value.output_text=good
        client.moderations.create.return_value.results=[type("M",(),{"flagged":False})()]
        with patch.dict("sys.modules",{"openai":api}):
            self.assertEqual(hosted_relay(CODE),good)
            self.assertEqual(client.responses.create.call_args.kwargs["input"],"lantern, rabbit, pebble")
            client.moderations.create.return_value.results[0].flagged=True
            with self.assertRaises(ValueError):
                hosted_relay(CODE)
        worker=FakeService()
        r=StoryRelay(worker)
        perform(r)
        worker.replies=[(worker.token,good)]
        r.tick(7)
        self.assertEqual((r.source,r.phase),("hosted","listen"))

    def test_handoff_hides_code_and_stop_clears_memory(self):
        c=Controller(StoryWorker())
        c.handle("game","relay",0)
        for i,symbol in enumerate(CODE,1):
            c.handle("relay_pick",symbol,i)
        self.assertIn("V sign",c.message)
        c.handle("relay_next","review",4)
        c.handle("relay_next","review",4.1)
        self.assertEqual(c.state()["relay"]["phase"],"handover")
        public=json.dumps(c.state())
        self.assertNotIn("thumbs-up",public)
        self.assertNotIn("victory",public)
        c.handle("gesture","palm",4.1)
        self.assertEqual(c.relay.code,[])
        self.assertEqual(c.state()["game"],"")
        self.assertFalse(any(k=="pulse" for k,_ in c.drain()))

    def test_existing_panel_and_ros_inputs_share_the_same_game(self):
        self.assertEqual(command("Buddy play secret story relay"),("game","relay"))
        gate=InputGate("r")
        def msg(action,value,seq):
            return {"v":1,"session":"r","source":"panel","seq":seq,"stamp":2,"payload":{"action":action,"value":value}}
        gate.accept(msg("operator",None,1),2)
        self.assertEqual(gate.accept(msg("relay_pick","thumb",2),2),("relay_pick","thumb"))
        self.assertEqual(gate.accept(msg("relay_next",None,3),2),("relay_next",None))
        self.assertIsNone(gate.accept(msg("relay_pick",{},4),2))

    def test_optional_evidence_omits_secret_and_separates_attempts(self):
        for enabled in ("0","1"):
            with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,{"BUDDY_RELAY_LOG":enabled}):
                r=Runtime(data=td)
                try:
                    r.act("game","relay")
                    for s in CODE: r.act("relay_pick",s)
                    for _ in range(3): r.act("relay_next")
                    for s in ("fist","fist","fist"): r.act("relay_pick",s)
                    r.act("relay_next")
                    for s in CODE: r.act("relay_pick",s)
                    self.assertTrue(r.state()["relay"]["solved"])
                finally:
                    r.close()
                rows=[json.loads(l) for l in next((Path(td)/"runs").glob("*.jsonl")).read_text().splitlines()]
                attempts=[row["payload"] for row in rows if row["type"]=="relay_attempt"]
                self.assertEqual([v["attempt"] for v in attempts],[1,2] if enabled=="1" else [])
                self.assertFalse(any(("thumb" in str(v) or "lantern" in str(v)) for v in attempts))
                self.assertFalse(any(row["type"]=="motion_request" for row in rows))
