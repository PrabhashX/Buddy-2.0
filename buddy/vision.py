"""One opt-in camera, two MediaPipe tasks. Only numeric cues leave this module."""
import threading
import time
import os
from pathlib import Path

class RelayPose:
    """Require a briefly held pose, then a visible gap with no hand before the next entry."""
    labels={"Thumb_Up":"thumb","Victory":"victory","Closed_Fist":"fist"}
    def __init__(self):
        self.current=None
        self.since=0.0

    def read(self,label,hand_present,captured):
        symbol=self.labels.get(label) if hand_present else "release"
        if symbol!=self.current:
            self.current,self.since=symbol,captured
        if symbol and captured-self.since>=.16:
            return symbol
        return None

class Camera:
    def __init__(self, models, device=0, face=True, hand=True):
        import cv2
        import mediapipe as mp
        self.cv,self.mp=cv2,mp
        self.cap=self.face=self.hand=None
        self.last_stamp=0
        self.width=max(160,min(640,int(os.getenv("BUDDY_VISION_WIDTH","320"))))
        self.neutral_since=None
        self.relay_pose=RelayPose()
        try:
            source=int(device) if str(device).isdigit() else device
            self.cap=cv2.VideoCapture(source)
            if not self.cap.isOpened():
                raise OSError("camera_unavailable")
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,640)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT,480)
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE,1)
            vision=mp.tasks.vision
            def opts(filename):
                return mp.tasks.BaseOptions(model_asset_path=str(Path(models)/filename))
            if face:
                self.face=vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
                    base_options=opts("face_landmarker.task"),running_mode=vision.RunningMode.VIDEO,
                    num_faces=2,output_face_blendshapes=True))
            if hand:
                self.hand=vision.GestureRecognizer.create_from_options(vision.GestureRecognizerOptions(
                    base_options=opts("gesture_recognizer.task"),running_mode=vision.RunningMode.VIDEO,num_hands=1))
        except Exception:
            self.close()
            raise

    def read(self):
        ok,frame=self.cap.read()
        if not ok:
            raise OSError("camera_read_failed")
        captured=time.monotonic()
        stamp=max(self.last_stamp+1,int(captured*1000))
        self.last_stamp=stamp
        if frame.shape[1]>self.width:
            frame=self.cv.resize(frame,(self.width,round(frame.shape[0]*self.width/frame.shape[1])),
                                 interpolation=self.cv.INTER_AREA)
        rgb=self.cv.cvtColor(frame,self.cv.COLOR_BGR2RGB)
        image=self.mp.Image(image_format=self.mp.ImageFormat.SRGB,data=rgb)
        result={"faces":0,"smile":0.0,"surprise":0.0,"gesture":None}
        if self.face:
            faces=self.face.detect_for_video(image,stamp)
            result["faces"]=len(faces.face_landmarks)
            if result["faces"]==1 and faces.face_blendshapes:
                scores={x.category_name:x.score for x in faces.face_blendshapes[0]}
                expected={"mouthSmileLeft","mouthSmileRight","jawOpen","browInnerUp"}
                if expected<=scores.keys():
                    result["smile"]=(scores["mouthSmileLeft"]+scores["mouthSmileRight"])/2
                    result["surprise"]=min(scores["jawOpen"],scores["browInnerUp"])
                else:
                    result["faces"]=0
        if self.hand:
            hands=self.hand.recognize_for_video(image,stamp)
            top=hands.gestures[0][0] if hands.gestures and hands.gestures[0] else None
            label=top.category_name if top and top.score >= .55 else None
            result["relay_gesture"]=self.relay_pose.read(label,bool(hands.hand_landmarks),captured)
            if label in ("Thumb_Up","Open_Palm"):
                self.neutral_since=None
                result["gesture"]="palm" if label=="Open_Palm" else "thumb"
            elif self.neutral_since is None:
                self.neutral_since=captured
            elif captured-self.neutral_since>=.12:
                result["gesture"]="release"
        return captured,result

    def close(self):
        for device in (self.face,self.hand):
            if device:
                device.close()
        if self.cap is not None:
            self.cap.release()

class VisionWorker:
    def __init__(self,models,device,emit):
        self.models,self.device,self.emit=models,device,emit
        self.policy=(False,False,0)
        self.lock=threading.Lock()
        self.changed=threading.Event()
        self.done=threading.Event()
        self.thread=threading.Thread(target=self.work,name="buddy-camera",daemon=True)
        self.thread.start()

    def configure(self,camera,face):
        with self.lock:
            if self.policy[:2]!=(camera,face):
                self.policy=(camera,face,self.policy[2]+1)
                self.changed.set()
            return self.policy[2]

    def work(self):
        handle=None
        applied=None
        try:
            while not self.done.is_set():
                with self.lock:
                    policy=self.policy
                if applied!=policy:
                    if handle:
                        handle.close()
                        handle=None
                    applied=policy
                if not policy[0]:
                    self.changed.wait(.2)
                    self.changed.clear()
                    continue
                try:
                    if handle is None:
                        handle=Camera(self.models,self.device,face=policy[1],hand=True)
                    with self.lock:
                        if self.policy!=policy:
                            continue
                    stamp,sample=handle.read()
                    self.emit("frame",(policy[2],sample),stamp)
                    self.done.wait(.035)
                except Exception as exc:
                    self.emit("camera_fault",(policy[2],type(exc).__name__),time.monotonic())
                    if handle:
                        handle.close()
                        handle=None
                    self.changed.wait(1)
                    self.changed.clear()
        finally:
            if handle:
                handle.close()

    def close(self):
        self.done.set()
        self.changed.set()
        self.thread.join(timeout=1.0)
