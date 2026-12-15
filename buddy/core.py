"""Device-independent interaction rules, used by the Pi, desktop demo and tests."""
import sqlite3
from .games import Games
from .learning import DEFAULT, Preferences, decide
from .relay import StoryRelay
from .stories import STORIES, valid_story

class Controller:
    def __init__(self,worker,preferences=None,settings=None,relay=None):
        self.worker=worker
        self.preferences=preferences or Preferences()
        self.settings=settings or DEFAULT
        self.game=Games()
        self.relay=relay or StoryRelay()
        self.camera=self.face_ok=False
        self.face="idle"
        self.cue="absent"
        self.face_at=float("-inf")
        self.neutral_start=None
        self.last_frame=float("-inf")
        self.recent_frame=False
        self.message="Hello, I am Buddy."
        self.story_source=""
        self.story_token=0
        self.pending=None
        self.last_story=None
        self.can_vote=False
        self.effects=[]

    def emit(self,kind,value):
        self.effects.append((kind,value))

    def drain(self):
        effects,self.effects=self.effects,[]
        return effects

    def say(self,text):
        self.message=text
        self.emit("say",text)

    def cancel_story(self):
        self.story_token+=1
        self.pending=None
        self.emit("silence",None)

    def stop(self,reason="visitor"):
        self.cancel_story()
        self.game.stop()
        self.relay.clear()
        self.emit("halt",reason)
        self.message="Paused. Choose a story or a new game."
        self.face="idle"

    def finish_story(self,theme,text,source):
        self.pending=None
        self.last_story=theme,text
        self.story_source=source
        self.can_vote=True
        self.face="idle"
        self.emit("story",{"theme":theme,"source":source})
        self.say(text)

    def start_story(self,theme,now):
        if theme is None:
            theme=self.preferences.choose()
        if theme not in STORIES:
            return
        if self.game.name or self.relay.phase:
            self.stop("story_selected")
        self.cancel_story()
        self.can_vote=False
        self.story_source="waiting"
        self.message="Thinking of a "+theme+" story…"
        self.face="listening"
        self.pending=(self.story_token,theme,now+4.0)
        if not self.worker.start(self.story_token,theme):
            self.finish_story(theme,STORIES[theme],"local")

    def start_game(self,name,now):
        if name=="relay":
            self.stop("stationary_relay")
            self.can_vote=False
            self.game_events(self.relay.start(now),now)
            return
        if name in ("simon","freeze"):
            if self.game.name or self.relay.phase:
                self.stop("new_game")
            self.cancel_story()
            self.face="idle"
            self.game_events(self.game.start(name,now,camera=self.camera),now)
            if self.camera:
                # A pose held before the invitation must never trigger a physical step.
                self.game.released=False

    def game_events(self,events,now):
        for kind,value in events:
            if kind=="stop":
                self.stop(value)
            elif kind in ("prompt","complete"):
                self.say(value)
            elif kind=="pulse":
                self.emit("pulse",value)
            elif kind in ("freeze_window","freeze_sample","relay_attempt"):
                self.emit(kind,value)
            elif kind=="text":
                self.message=value
            elif kind=="beat":
                self.message=value
                self.emit("chime",value)
            elif kind=="reward":
                self.emit("reward",value)

    def handle(self,action,value,now):
        if action=="stop":
            self.stop()
        elif action=="story":
            self.start_story(value,now)
        elif action=="relay_next" and self.relay.phase and (value is None or value==self.relay.phase):
            self.game_events(self.relay.next(now),now)
        elif action=="relay_pick" and self.relay.phase and isinstance(value,str):
            self.game_events(self.relay.pick(value,now),now)
        elif action=="repeat" and self.relay.phase:
            if self.relay.phase=="listen":
                self.say(" ".join(self.relay.lines))
        elif action=="repeat" and self.last_story:
            if self.game.name:
                self.stop("repeat")
            self.cancel_story()
            self.say(self.last_story[1])
        elif action=="wake":
            if self.relay.phase:
                return
            self.face,self.face_at="listening",now
            self.say("Hello! Choose a story or a game.")
        elif action=="game":
            self.start_game(value,now)
        elif action=="gesture" and value in ("palm","thumb","release"):
            if self.relay.phase:
                if value=="palm":
                    self.stop("palm")
            else:
                self.game_events(self.game.input(value,now),now)
        elif action=="camera" and type(value) is bool:
            if value and not self.camera and (self.game.name or self.relay.phase):
                self.stop("camera_changed")
            self.camera=value
            if not value:
                self.face_ok=False
                self.recent_frame=False
                self.face,self.cue="idle","absent"
                self.stop("camera_off")
        elif action=="face_opt" and type(value) is bool:
            self.face_ok=value and self.camera
            if not self.face_ok:
                self.face,self.cue="idle","opt_out"
                self.neutral_start=None
        elif action=="vote" and type(value) is bool and self.can_vote and self.last_story:
            try:
                self.preferences.vote(self.last_story[0],value)
            except (OSError,sqlite3.Error):
                self.message="I could not save that vote."
            else:
                self.can_vote=False
                self.message="Thank you. I saved your story preference."

    def frame(self,sample,now,arrived=None):
        if not self.camera:
            return
        self.last_frame=now
        self.recent_frame=True
        if self.face_ok:
            cue=decide(sample["smile"],sample["surprise"],sample["faces"]==1,self.settings)
            if cue=="neutral":
                if self.neutral_start is None:
                    self.neutral_start=now
                if now-self.neutral_start<.16:
                    cue="abstain"
            else:
                self.neutral_start=None
            self.cue=cue
            self.face={"smile":"happy","surprise":"curious"}.get(self.cue,"idle")
            self.face_at=now
        gesture=sample.get("gesture")
        if self.relay.phase:
            if gesture=="palm":
                self.stop("palm")
            else:
                received=now if arrived is None else arrived
                self.game_events(self.relay.camera(sample.get("relay_gesture"),now,received),received)
        elif gesture in ("palm","thumb","release"):
            self.game_events(self.game.input(gesture,now,arrived,origin="camera"),now)

    def tick(self,now):
        for token,text in self.worker.poll():
            if self.pending and token==self.pending[0]:
                _,theme,deadline=self.pending
                if now<=deadline and valid_story(text,theme):
                    self.finish_story(theme,text,"generated")
                else:
                    self.finish_story(theme,STORIES[theme],"local")
        if self.pending and now>=self.pending[2]:
            theme=self.pending[1]
            self.finish_story(theme,STORIES[theme],"local")
        if self.camera and self.recent_frame and now-self.last_frame>.65:
            self.recent_frame=False
            self.neutral_start=None
            self.stop("camera_lost")
            self.cue="absent"
        if not self.pending and now-self.face_at>1.1:
            self.face="idle"
        self.game_events(self.relay.tick(now),now)
        self.game_events(self.game.tick(now),now)

    def state(self):
        return {"face":self.face,"cue":self.cue,"message":self.message,
                "camera":self.camera,"face_opt":self.face_ok,"game":"relay" if self.relay.phase else self.game.name,
                "phase":self.relay.phase or self.game.phase,"points":self.game.points,"round":self.game.round,
                "relay":self.relay.status() if self.relay.phase else {},
                "story_source":self.story_source,"can_vote":self.can_vote}
