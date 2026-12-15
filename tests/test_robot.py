import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from buddy.core import Controller
from buddy.games import Games
from buddy.learning import Preferences, decide, DEFAULT, train, profile
from buddy.motion import SerialGuard, decision
from buddy.ros_nodes import InputGate
from buddy.runtime import Runtime
from buddy.voice import STORIES, command, hosted_story, valid_story

ROOT=Path(__file__).resolve().parents[1]

class Worker:
    def __init__(self,online=True):
        self.online=online
        self.results=[]
        self.token=None
    def start(self,token,theme):
        self.token=token
        return self.online
    def poll(self):
        out,self.results=self.results,[]
        return out

class Stories(unittest.TestCase):
    def test_local_and_valid(self):
        c=Controller(Worker(False))
        for theme,text in STORIES.items():
            self.assertTrue(valid_story(text,theme))
            c.handle("story",theme,0)
            self.assertEqual(c.message,text)
            self.assertEqual(c.story_source,"local")
    def test_timely(self):
        w=Worker(); c=Controller(w); c.start_story("space",0)
        w.results=[(w.token,STORIES["space"])]
        c.tick(3.9)
        self.assertEqual(c.story_source,"generated")
    def test_timeout_discards_late_result(self):
        w=Worker(); c=Controller(w); c.start_story("ocean",1)
        c.tick(5); self.assertEqual(c.story_source,"local")
        c.drain(); w.results=[(w.token,STORIES["ocean"])]; c.tick(6)
        self.assertEqual(c.drain(),[])
    def test_stop_and_out_of_order(self):
        w=Worker(); c=Controller(w); c.start_story("space",0); old=w.token
        c.start_story("forest",.5); w.results=[(old,STORIES["space"])]; c.tick(1)
        self.assertEqual(c.pending[1],"forest")
        c.stop(); w.results=[(w.token,STORIES["forest"])]; c.tick(1.1)
        self.assertIsNone(c.last_story)
    def test_prompt_and_screened_api(self):
        sdk=MagicMock(); client=sdk.OpenAI.return_value
        client.responses.create.return_value.output_text=STORIES["ocean"]
        client.moderations.create.return_value.results=[type("M",(),{"flagged":False})()]
        with patch.dict("sys.modules",{"openai":sdk}):
            self.assertEqual(hosted_story("ocean"),STORIES["ocean"])
            self.assertEqual(client.responses.create.call_args.kwargs["input"],"ocean")
            self.assertFalse(client.responses.create.call_args.kwargs["store"])
            client.moderations.create.return_value.results[0].flagged=True
            with self.assertRaises(ValueError): hosted_story("ocean")
            with self.assertRaises(ValueError): hosted_story("turn around")
    def test_local_command_scope(self):
        self.assertEqual(command("stop"),("stop",None))
        self.assertEqual(command("Buddy play freeze"),("game","freeze"))
        self.assertEqual(command("Buddy tell me a forest story"),("story","forest"))
        self.assertIsNone(command("send my name to the robot"))

class PerceptionAndGames(unittest.TestCase):
    def test_neutral_requires_a_continuous_pose(self):
        c=Controller(Worker(False))
        c.handle("camera",True,0); c.handle("face_opt",True,0)
        frame={"smile":.03,"surprise":.06,"faces":1,"gesture":None}
        c.frame(frame,0); self.assertEqual(c.cue,"abstain")
        c.frame(frame,.2); self.assertEqual(c.cue,"neutral")
        c.frame({**frame,"faces":0},.3); c.frame(frame,.35)
        self.assertEqual(c.cue,"abstain")
    def test_camera_game_demands_a_release_after_invite(self):
        c=Controller(Worker(False))
        c.handle("camera",True,0); c.handle("game","freeze",0)
        c.handle("gesture","thumb",.05); self.assertEqual(c.game.points,0)
        c.handle("gesture","release",.1); c.handle("gesture","thumb",.2)
        self.assertEqual(c.game.points,1)
    def test_faces(self):
        for s,u,seen,expected in [(.85,.1,True,"smile"),(.1,.85,True,"surprise"),(.1,.1,True,"neutral"),
                (.83,.78,True,"abstain"),(.7,.1,False,"abstain"),(float("nan"),.1,True,"abstain")]:
            with self.subTest(s=s,u=u): self.assertEqual(decide(s,u,seen,DEFAULT),expected)
    def test_optin_and_two_faces(self):
        c=Controller(Worker(False)); c.handle("camera",True,0)
        f={"smile":.9,"surprise":.1,"faces":1,"gesture":None}
        c.frame(f,0); self.assertEqual(c.face,"idle")
        c.handle("face_opt",True,0); c.frame(f,0); self.assertEqual(c.face,"happy")
        c.frame({**f,"faces":2},.1); self.assertEqual(c.cue,"abstain")
        c.handle("camera",False,.2); self.assertFalse(c.face_ok)
    def test_held_response(self):
        g=Games(); g.start("simon",0)
        self.assertTrue(any(k=="reward" for k,_ in g.input("thumb",.1)))
        self.assertEqual(g.input("thumb",.2),[])
        g.tick(2.1); self.assertEqual(g.phase,"decoy"); self.assertEqual(g.input("thumb",2.2),[])
    def test_decoy(self):
        g=Games(); g.start("simon",0); g.tick(4.1); g.tick(6)
        g.input("release",6.1); effect=g.input("thumb",6.2)
        self.assertEqual(g.points,0); self.assertFalse(any(k=="reward" for k,_ in effect))
    def test_freeze_and_palm(self):
        g=Games(); g.start("freeze",0); effects=g.input("thumb",.1)
        self.assertEqual(sum(k=="pulse" for k,_ in effects),1)
        self.assertEqual(g.input("thumb",.2),[])
        self.assertIn(("stop","palm"),g.input("palm",.3))
        self.assertEqual(g.tick(20),[])
    def test_camera_loss_stops_round(self):
        c=Controller(Worker(False)); c.handle("camera",True,0)
        c.frame({"faces":0,"smile":0,"surprise":0,"gesture":None},0)
        c.start_game("freeze",.05); c.tick(.7)
        self.assertEqual(c.game.name,""); self.assertIn(("halt","camera_lost"),c.drain())

class Learning(unittest.TestCase):
    def test_persistent_votes_once_and_across_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"votes.db"
            p,q=Preferences(f),Preferences(f)
            c=Controller(Worker(False),p); c.start_story("forest",0)
            c.handle("vote",True,1); c.handle("vote",True,2)
            q.vote("forest",True)
            self.assertEqual(Preferences(f).counts["forest"],[2,0])
            self.assertEqual(p.choose(),"forest")
    def test_calibration_promotes_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"profile.json"
            csvfile=ROOT/"examples/calibration_synthetic.csv"
            self.assertTrue(train(csvfile,target)["promoted"])
            data=target.read_bytes()
            self.assertFalse(train(csvfile,target)["promoted"])
            self.assertEqual(target.read_bytes(),data)
            self.assertLess(profile(target)["threshold"],.65)
    def test_split_leak_rejected_without_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"bad.csv"; dst=Path(tmp)/"unchanged.json"
            f.write_text((ROOT/"examples/calibration_synthetic.csv").read_text().replace("heldout_B","practice_A"))
            with self.assertRaises(ValueError): train(f,dst)
            self.assertFalse(dst.exists())

class Port:
    def __init__(self):
        self.rx=bytearray(); self.writes=[]; self.closed=False
    @property
    def in_waiting(self): return len(self.rx)
    def read(self,n):
        data=self.rx[:n]; del self.rx[:n]; return bytes(data)
    def write(self,data): self.writes.append(data.decode().strip()); return len(data)
    def close(self): self.closed=True

class Motion(unittest.TestCase):
    def test_decisions(self):
        for value,ra,ha,expected in [(42,150,300,"would_pulse"),(30,20,20,"stop"),(31,151,20,"stop"),
                                     (31,10,301,"stop"),(None,10,50,"stop")]:
            self.assertEqual(decision(value,ra,ha),expected)
        for kw in ({"armed":False},{"estop":True},{"new":False},{"permit_fresh":False}):
            self.assertEqual(decision(40,1,1,**kw),"stop")
    def test_link_handshake_expiry_and_stop(self):
        t=[4.0]; port=Port(); b=SerialGuard("MOCK",True,lambda *a,**k:port,lambda:t[0])
        b.tick(); self.assertTrue(port.writes[0].startswith("N "))
        sid=b.session
        port.rx.extend(f"Q {sid} 5\nT {sid} 1 0 52 armed\n".encode()); b.tick()
        self.assertIn(f"H {sid} 5",port.writes); self.assertTrue(b.pulse(4.0))
        self.assertFalse(b.pulse(4.0))
        t[0]=4.2; port.rx.extend(f"Q {sid} 6\n".encode()); b.tick()
        self.assertFalse(b.pulse(3.8))
        b.stop(); self.assertFalse(b.pulse(4.2)); self.assertEqual(port.writes[-1],"S")
        t[0]=5.0; b.tick(); self.assertTrue(port.closed)
    def test_stationary_port_never_opens(self):
        factory=MagicMock(); b=SerialGuard("unused",False,factory)
        b.tick(); self.assertFalse(b.pulse(0)); b.close(); factory.assert_not_called()
    def test_ros_gate(self):
        gate=InputGate("one")
        def cmd(action,t,seq,source="panel"):
            return {"v":1,"source":source,"session":"one","seq":seq,"stamp":t,
                    "payload":{"action":action,"value":None}}
        self.assertIsNone(gate.accept(cmd("game",1,0),1))
        self.assertEqual(gate.accept(cmd("operator",1,1),1),("operator",None))
        self.assertIsNone(gate.accept(cmd("operator",1,1),1))
        self.assertIsNone(gate.accept(cmd("game",.1,2),1))
        self.assertEqual(gate.accept(cmd("stop",.01,0),1),("stop",None))
        self.assertIsNone(gate.accept(cmd("game",.99,3),1.01))
        self.assertIsNone(gate.accept(cmd("operator",1.1,4,"other"),1.1))
    def test_stationary_runtime(self):
        with tempfile.TemporaryDirectory() as d:
            r=Runtime(data=d)
            try:
                r.act("story","space"); r.act("vote",True)
                r.act("game","freeze"); r.act("gesture","thumb"); r.tick()
                self.assertFalse(r.state()["safety"]["enabled"])
                r.act("stop"); self.assertEqual(r.state()["game"],"")
            finally:
                r.close()
            text=next((Path(d)/"runs").glob("*.jsonl")).read_text()
            self.assertIn("motion_request",text); self.assertNotIn(STORIES["space"],text)

if __name__=="__main__":
    unittest.main()
