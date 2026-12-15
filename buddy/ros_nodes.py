"""ROS 2 Jazzy endpoints with one onboard camera owner and one serial owner."""
import json
import os
import secrets
import sys
import time

def use_installed_python():
    """Colcon launch wrappers can select the system interpreter on some Pi installs."""
    python = os.getenv("BUDDY_PYTHON")
    if python and os.path.abspath(python) != os.path.abspath(sys.executable):
        os.execv(python, [python, *sys.argv])

class InputGate:
    """Require this boot session and recent same-Pi monotonic timestamps. STOP has priority."""
    def __init__(self,session):
        self.session=session
        self.owner=""
        self.last_seq=-1
        self.last_seen=float("-inf")
        self.stop_at=float("-inf")

    def accept(self,msg,now):
        if not isinstance(msg,dict) or msg.get("v")!=1 or msg.get("session")!=self.session:
            return None
        data=msg.get("payload")
        if not isinstance(data,dict):
            return None
        action,value=data.get("action"),data.get("value")
        if action=="stop":
            self.stop_at=now
            return "stop",None
        source,seq,stamp=msg.get("source"),msg.get("seq"),msg.get("stamp")
        if not isinstance(source,str) or len(source)>48 or not source or type(seq)is not int or type(stamp) not in (int,float):
            return None
        if not 0<=now-stamp<=.30 or stamp<=self.stop_at:
            return None
        if source!=self.owner:
            if action!="operator" or now-self.last_seen<=.45:
                return None
            self.owner,self.last_seq=source,-1
        if seq<=self.last_seq:
            return None
        if action in ("camera","face_opt","vote") and type(value) is not bool:
            return None
        if action=="operator":
            self.last_seen=now
        elif now-self.last_seen>.40:
            return None
        if action not in ("operator","game","gesture","story","vote","face_opt","camera","wake","repeat","relay_pick","relay_next"):
            return None
        self.last_seq=seq
        if action in ("game","gesture","story","relay_pick","relay_next") and value is not None and not isinstance(value,str):
            return None
        return action,value

def core_main():
    use_installed_python()
    import rclpy
    from std_msgs.msg import String
    from .runtime import Runtime
    rclpy.init()
    node=rclpy.create_node("buddy_core")
    states=node.create_publisher(String,"/buddy/state",1)
    events=node.create_publisher(String,"/buddy/events",20)
    seq=0
    def record(kind,payload):
        nonlocal seq
        seq+=1
        typ={"reward":"game_event","beat":"game_event","halt":"game_event"}.get(kind,kind)
        src={"voice_intent":"A","speaker_direction":"A","story":"C","relay_attempt":"C","face_state":"B","game_event":"C","motion_request":"C","safety_status":"D"}.get(typ,"core")
        body=payload if isinstance(payload,dict) else {"signal":kind,"value":payload}
        events.publish(String(data=json.dumps({"v":1,"source":src,"session":app.session,"seq":seq,"type":typ,"payload":body})))
    commissioned=(os.getenv("BUDDY_MOTION","0")=="1" and
                  os.getenv("BUDDY_COMMISSIONED")=="stand-checked" and bool(os.getenv("BUDDY_SERIAL")))
    app=Runtime(devices=True,motion=commissioned,online=os.getenv("BUDDY_ONLINE","0")=="1",record=record)
    gate=InputGate(app.session)
    def receive(msg):
        if len(msg.data)>2048:
            return
        try:
            parsed=json.loads(msg.data)
        except (TypeError,ValueError):
            return
        now=time.monotonic()
        result=gate.accept(parsed,now)
        if result:
            action,value=result
            if action=="operator":
                app.operator_at=now
            else:
                app.act(action,value,now)
    node.create_subscription(String,"/buddy/input",receive,12)
    node.create_timer(.035,app.tick)
    node.create_timer(.10,lambda:states.publish(String(data=json.dumps(app.state()))))
    try:
        rclpy.spin(node)
    finally:
        app.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

def panel_main():
    use_installed_python()
    import rclpy
    import tkinter as tk
    from std_msgs.msg import String
    from .panel import Panel
    rclpy.init()
    node=rclpy.create_node("buddy_panel")
    pub=node.create_publisher(String,"/buddy/input",10)
    root=tk.Tk()
    current={}
    source="panel-"+secrets.token_hex(6)
    seq=0
    last_rx=0.0
    last_beat=0.0
    def send(action,value=None):
        nonlocal seq
        if not current.get("session"):
            return
        seq+=1
        msg={"v":1,"source":source,"session":current["session"],"seq":seq,"stamp":time.monotonic(),
             "type":"panel_input","payload":{"action":action,"value":value}}
        pub.publish(String(data=json.dumps(msg)))
    panel=Panel(root,send,fullscreen=os.getenv("BUDDY_FULLSCREEN","0")=="1")
    def receive(msg):
        nonlocal current,last_rx
        try:
            s=json.loads(msg.data)
            if isinstance(s,dict) and isinstance(s.get("session"),str):
                current=s
                last_rx=time.monotonic()
        except ValueError:
            pass
    node.create_subscription(String,"/buddy/state",receive,1)
    def step():
        nonlocal last_beat
        if not rclpy.ok():
            root.destroy()
            return
        rclpy.spin_once(node,timeout_sec=0)
        now=time.monotonic()
        if now-last_rx<.4 and now-last_beat>=.09:
            send("operator")
            last_beat=now
        state=current if now-last_rx<.6 else {"message":"Waiting for the robot controller…","safety":{"reason":"link lost"}}
        panel.update(state)
        root.after(35,step)
    root.protocol("WM_DELETE_WINDOW",lambda:(send("stop"),root.destroy()))
    try:
        step()
        root.mainloop()
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
