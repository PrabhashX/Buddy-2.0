"""Onboard device wiring. The offline desktop panel uses the same controller."""
import json
import os
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from .audio import Microphone, Speaker
from .core import Controller
from .learning import Preferences, profile
from .motion import SerialGuard
from .relay import StoryRelay, hosted_relay, valid_relay
from .vision import VisionWorker
from .voice import StoryWorker
from .stories import hosted_story

class Runtime:
    def __init__(self,devices=False,motion=False,online=False,data=None,record=None):
        self.data=Path(data or os.environ.get("BUDDY_DATA",Path.home()/".local/share/buddy"))
        self.models=Path(os.environ.get("BUDDY_MODELS",self.data/"models"))
        self.session=secrets.token_hex(8)
        self.timing_log=os.environ.get("BUDDY_TIMING_LOG")=="1"
        self.relay_log=os.environ.get("BUDDY_RELAY_LOG")=="1"
        self.observer=record or (lambda kind,payload: None)
        self.outfile=None
        try:
            run_path=self.data/"runs"
            run_path.mkdir(parents=True,exist_ok=True)
            self.outfile=(run_path/(self.session+".jsonl")).open("x",encoding="utf-8",buffering=1)
        except OSError:
            pass
        self.speaker=Speaker(enabled=devices)
        self.guard=SerialGuard(os.environ.get("BUDDY_SERIAL","/dev/ttyUSB0"),enabled=devices and motion)
        cloud=online and bool(os.environ.get("OPENAI_API_KEY"))
        relay=StoryRelay(StoryWorker(hosted_relay if cloud else None,valid_relay),
                        os.environ.get("BUDDY_RELAY_HINT","targeted"))
        self.controller=Controller(StoryWorker(hosted_story if cloud else None),
                                   Preferences(self.data/"preferences.sqlite3"),profile(self.data/"face_profile.json"),relay)
        self.lock=threading.Lock()
        self.queue=deque(maxlen=48)
        self.latest_frame=None
        self.pending_stop=False
        self.generation=0
        self.io_status={"mic":("starting" if os.environ.get("BUDDY_MIC","0")=="1" else "off") if devices else "keyboard","camera":"off",
                        "audio":"ready" if self.speaker.program else "text",
                        "cloud":"configured" if self.controller.worker.generator else "local",
                        "logs":"on" if self.outfile else "unavailable"}
        self.vision=VisionWorker(self.models,os.environ.get("BUDDY_CAMERA","0"),self.enqueue) if devices else None
        self.microphone=Microphone(self.models,self.enqueue,lambda:self.speaker.speaking) if devices and os.environ.get("BUDDY_MIC","0")=="1" else None
        self.operator_at=float("-inf")
        self.sequence=0
        self.last_policy=(False,False)
        self.last_guard=None
        self.last_side="idle"
        self.last_wake_turn=float("-inf")

    def record(self,kind,payload):
        if self.outfile:
            try:
                row={"mono":time.monotonic(),"session":self.session,"type":kind,"payload":payload}
                self.outfile.write(json.dumps(row,allow_nan=False)+"\n")
            except OSError:
                self.outfile.close()
                self.outfile=None
                self.io_status["logs"]="unavailable"
        self.observer(kind,payload)

    def enqueue(self,kind,value,stamp):
        with self.lock:
            if kind=="speech" and value[0]=="stop":
                self.pending_stop=True
            elif kind=="frame":
                generation,sample=value
                if sample["gesture"]=="palm":
                    self.queue.append(("palm_frame",generation,stamp))
                self.latest_frame=kind,value,stamp
            else:
                self.queue.append((kind,value,stamp))

    def act(self,action,value=None,now=None):
        now=time.monotonic() if now is None else now
        if action=="stop":
            with self.lock:
                self.queue.clear()
                self.latest_frame=None
        self.controller.handle(action,value,now)
        self.apply(now)

    def apply(self,now):
        c=self.controller
        policy=(c.camera,c.face_ok)
        if policy!=self.last_policy:
            self.last_policy=policy
            if self.vision:
                self.generation=self.vision.configure(*policy)
            self.io_status["camera"]="opening" if c.camera else "off"
        for kind,value in c.drain():
            if kind=="relay_attempt" and not self.relay_log:
                continue
            if kind in ("freeze_window","freeze_sample") and not self.timing_log:
                continue
            if kind=="halt":
                self.guard.stop()
            elif kind=="silence":
                self.speaker.stop()
            elif kind=="say":
                self.speaker.say(value)
            elif kind=="chime":
                self.speaker.say("Dance!")
            elif kind=="pulse":
                fresh_operator=0 <= now-self.operator_at <= .40
                fresh_frame=not c.camera or (c.recent_frame and 0 <= now-c.last_frame<=.30)
                sent=fresh_operator and fresh_frame and self.guard.pulse(value.captured,value.expires)
                self.record("motion_request",{"sent":bool(sent),"action":"forward_pulse"})
            if kind not in ("say","silence","pulse"):
                self.record(kind,value)

    def tick(self):
        now=time.monotonic()
        with self.lock:
            stop=self.pending_stop
            items=list(self.queue)
            if self.latest_frame:
                items.append(self.latest_frame)
            self.queue.clear()
            self.pending_stop=False
            self.latest_frame=None
        c=self.controller
        palm=any(k=="palm_frame" and v==self.generation and c.camera and 0<=now-s<=.65 for k,v,s in items)
        if stop or palm:
            self.act("stop",now=now)
            # Drop concurrent commands so this tick cannot reopen the stopped turn.
            items=[]
        for kind,value,stamp in items:
            if not 0<=now-stamp<1.0:
                continue
            if kind=="speech":
                self.io_status["mic"]="ready"
                self.record("voice_intent",{"intent":value[0],"value":value[1]})
                self.act(*value,now=now)
            elif kind=="speaker_direction" and isinstance(value,dict):
                side=value.get("side")
                if side not in ("left","centre","right","uncertain") or now-stamp>.22:
                    continue
                self.io_status["mic"]="ready"
                self.last_side=side
                sent=False
                if (side in ("left","right") and not c.relay.phase and not c.game.name
                        and c.pending is None and not self.speaker.speaking
                        and now-self.last_wake_turn>=1.2 and 0<=now-self.operator_at<=.40):
                    self.last_wake_turn=now
                    sent=self.guard.pulse(stamp,stamp+.22,side)
                self.record("speaker_direction",{**value,"sent":bool(sent),"age_ms":round(1000*(now-stamp))})
            elif kind=="mic_fault":
                self.last_side="unavailable"
                self.io_status["mic"]="keyboard ("+value+")"
            elif kind=="frame" and value[0]==self.generation and now-stamp<=.40:
                self.io_status["camera"]="live"
                before=(c.cue,c.face)
                c.frame(value[1],stamp,now)
                if c.face_ok and before!=(c.cue,c.face):
                    self.record("face_state",{"cue":c.cue,"display":c.face,"opt_in":True})
            elif kind=="camera_fault" and value[0]==self.generation and c.camera:
                if self.io_status["camera"]!="camera unavailable":
                    c.stop("camera_unavailable")
                self.io_status["camera"]="camera unavailable"
        if self.guard.enabled and c.relay.phase:
            # Keep relay stationary even if a second operator presses the arm key.
            if self.guard.serial is not None:
                self.guard.stop()
                self.guard.tick()
        elif self.guard.enabled and now-self.operator_at>.40:
            if self.guard.status["armed"] or self.guard.status["enabled"]:
                self.guard.stop()
            # No heartbeat while the local operator panel is lost; the MCU disarms.
            if self.guard.serial is not None:
                self.guard.close()
        else:
            self.guard.tick()
        c.tick(now)
        self.apply(now)
        if self.guard.status!=self.last_guard:
            self.last_guard=dict(self.guard.status)
            self.record("safety_status",self.last_guard)

    def state(self):
        state={**self.controller.state(),"session":self.session,"motion_requested":self.guard.enabled,
                  "safety":dict(self.guard.status),"io":self.io_status.copy(),"speaker_side":self.last_side}
        window=self.controller.game.window
        if self.timing_log and window:
            state["study_clock"]={"opened":window.opened,"closed":window.closed}
        return state

    def close(self):
        self.guard.close()
        self.speaker.stop()
        if self.vision:
            self.vision.close()
        if self.microphone:
            self.microphone.close()
        if self.outfile:
            self.outfile.close()
