import argparse
import csv
import importlib.util
import json
import os
import platform
import shutil
import sys
import time
from pathlib import Path

def data_root():
    return Path(os.environ.get("BUDDY_DATA",Path.home()/".local/share/buddy"))

def relay_demo():
    from .core import Controller
    from .voice import StoryWorker
    c=Controller(StoryWorker())
    timepoint=0
    def act(action,value=None):
        nonlocal timepoint
        timepoint+=1
        c.handle(action,value,timepoint)
        effects=c.drain()
        if any(kind=="pulse" for kind,_ in effects):
            raise RuntimeError("Unexpected wheel request")
        return c.state()["message"]
    print("Secret Story Relay | offline example with two simulated players")
    act("game","relay")
    for pick in ("thumb","victory","fist"):
        act("relay_pick",pick)
    print("Sender:",c.state()["message"])
    act("relay_next")
    print("Story:",act("relay_next"))
    act("relay_next")
    for pick in ("thumb","fist","fist"):
        act("relay_pick",pick)
    print("One wrong sign:",c.state()["message"])
    act("relay_next")
    for pick in ("thumb","victory","fist"):
        act("relay_pick",pick)
    print("Receiver:",c.state()["message"])
    if not c.state()["relay"]["solved"]:
        raise RuntimeError("Expected a correctly decoded secret")

def demo():
    from .core import Controller
    from .motion import decision
    from .voice import STORIES
    class ExampleService:
        def __init__(self):
            self.ready=[]
        def start(self,token,theme):
            if theme=="space":
                self.ready.append((token,"One space pup found a little star. The star lit the way back to its moon."))
            return True
        def poll(self):
            results,self.ready=self.ready,[]
            return results
    c=Controller(ExampleService())
    def check(title,actual,expected):
        if actual!=expected:
            raise RuntimeError(f"{title}: expected {expected!r}, got {actual!r}")
        print(f"PASS  {title}: {actual}")
    c.handle("story","space",0); c.tick(.7)
    check("A simulated model reply",c.story_source,"generated")
    c.handle("story","forest",1); c.tick(5.01)
    check("A deadline fallback",c.message,STORIES["forest"])
    c.handle("vote",True,5.1)
    check("Learning from a forest-story vote",c.preferences.choose(),"forest")
    c.handle("camera",True,5.2); c.handle("face_opt",True,5.2)
    c.frame({"smile":.84,"surprise":.1,"faces":1,"gesture":None},5.2)
    check("B clear smile",c.face,"happy")
    c.frame({"smile":.84,"surprise":.78,"faces":1,"gesture":None},5.3)
    check("B uncertain cue",c.face,"idle")
    c.handle("camera",False,5.4)
    c.handle("game","simon",6); c.handle("gesture","thumb",6.1); c.handle("gesture","thumb",6.2)
    check("C held gesture counted once",c.game.points,1)
    c.handle("game","freeze",7); c.handle("gesture","thumb",7.1)
    check("C requests one simulated pulse",sum(k=="pulse" for k,_ in c.drain()),1)
    check("D simulated clear lane",decision(50,20,30),"would_pulse")
    check("D simulated obstacle",decision(19,20,30),"stop")
    check("D simulated stale heartbeat",decision(50,20,350),"stop")
    c.handle("gesture","palm",7.2)
    check("Integrated palm stop",c.game.name,"")
    print("Offline demonstration complete. All requests stayed in software.")

def doctor(live):
    results={"python_3_12":sys.version_info[:2]==(3,12),"linux_arm64":sys.platform.startswith("linux") and platform.machine() in ("aarch64","arm64")}
    for pkg in ("rclpy","std_msgs","mediapipe","cv2","vosk","sounddevice","serial","openai","tkinter"):
        results[pkg]=importlib.util.find_spec(pkg) is not None
    models=Path(os.getenv("BUDDY_MODELS",data_root()/"models"))
    for f in ("face_landmarker.task","gesture_recognizer.task","vosk-model-small-en-us-0.15/am/final.mdl"):
        results[f]=(models/f).is_file()
    results["espeak-ng"]=bool(shutil.which("espeak-ng"))
    for name,ok in results.items():
        print(f"{'OK' if ok else 'MISSING':8} {name}")
    print("Cloud key:", "configured" if os.getenv("OPENAI_API_KEY") else "offline stories selected")
    print("Motor device:",os.getenv("BUDDY_SERIAL","/dev/ttyUSB0"),"requested" if os.getenv("BUDDY_MOTION")=="1" else "stationary")
    return int(live and not all(results.values()))

def collect(args):
    from .learning import train
    from .vision import Camera
    if args.split=="test" and args.fit_to:
        raise ValueError("Keep evaluation samples outside calibration")
    if not args.consent:
        raise ValueError("Pass --consent only for an authorised, consenting calibration session")
    if not args.group.strip() or not 1<=args.samples<=200:
        raise ValueError("Use a coded group and 1–200 cue windows")
    fields=["split","group","label","visible","smile","surprise"]
    dest=Path(args.csv)
    dest.parent.mkdir(parents=True,exist_ok=True)
    exists=dest.is_file() and dest.stat().st_size>0
    if exists:
        with dest.open(encoding="utf-8-sig",newline="") as fp:
            reader=csv.DictReader(fp)
            if reader.fieldnames!=fields:
                raise ValueError("Unexpected CSV columns")
            if any(r["group"]==args.group and r["split"]!=args.split for r in reader):
                raise ValueError("Keep this participant/group in its original split")
    cam=Camera(os.environ.get("BUDDY_MODELS",data_root()/"models"),os.getenv("BUDDY_CAMERA","0"),True,False)
    try:
        print("Hold the labelled pose. Only scores are saved. Ctrl+C ends the session.")
        with dest.open("a",newline="",encoding="utf-8") as fp:
            writer=csv.DictWriter(fp,fieldnames=fields)
            if not exists:
                writer.writeheader()
            saved=0
            last=time.monotonic()
            while saved<args.samples:
                stamp,v=cam.read()
                if stamp-last<1:
                    continue
                last=stamp
                writer.writerow({"split":args.split,"group":args.group,"label":args.label,
                                 "visible":int(v["faces"]==1),"smile":v["smile"],"surprise":v["surprise"]})
                fp.flush()
                saved+=1
                print(f"{saved}/{args.samples}")
    finally:
        cam.close()
    if args.fit_to:
        print(json.dumps(train(dest,args.fit_to),indent=2))

def main(argv=None):
    p=argparse.ArgumentParser(description="BUDDY entertainment robot")
    sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("demo",help="Run a fully offline, device-free integration example")
    sub.add_parser("relay-demo",help="Play an example Secret Story Relay with two simulated players")
    sub.add_parser("direction-demo",help="Replay left, centre and right calls without hardware")
    panel=sub.add_parser("panel",help="Open the stationary desktop face and games")
    panel.add_argument("--devices",action="store_true",help="Use this computer's sound and opt-in camera")
    panel.add_argument("--online",action="store_true",help="Allow a themed model request when a key is configured")
    panel.add_argument("--data",help="Directory for preferences and local logs")
    d=sub.add_parser("doctor",help="Check device-stack dependencies"); d.add_argument("--pi",action="store_true")
    t=sub.add_parser("train",help="Fit and validate local facial-cue thresholds")
    t.add_argument("--csv",required=True); t.add_argument("--output",required=True)
    c=sub.add_parser("collect",help="Save labelled numeric cue windows locally")
    c.add_argument("--csv",required=True); c.add_argument("--split",choices=("train","validation","test"),required=True)
    c.add_argument("--group",required=True); c.add_argument("--label",choices=("smile","surprise","neutral","absent"),required=True)
    c.add_argument("--samples",type=int,default=4); c.add_argument("--consent",action="store_true")
    c.add_argument("--fit-to",help="Train automatically after this collection and promote only on validation improvement")
    args=p.parse_args(argv)
    try:
        if args.cmd=="demo":
            demo()
        elif args.cmd=="direction-demo":
            from .direction import demo as direction_demo
            direction_demo()
        elif args.cmd=="relay-demo":
            relay_demo()
        elif args.cmd=="panel":
            from .panel import local_panel
            local_panel(args.devices,args.online,args.data)
        elif args.cmd=="doctor":
            return doctor(args.pi)
        elif args.cmd=="train":
            from .learning import train
            print(json.dumps(train(args.csv,args.output),indent=2))
        elif args.cmd=="collect":
            collect(args)
    except (ImportError,OSError,ValueError,KeyError) as e:
        p.exit(2,f"BUDDY: {e}\n")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
