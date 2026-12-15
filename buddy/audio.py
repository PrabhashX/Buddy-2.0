"""Local speech recognition and cancellable speech playback."""
import json
from array import array
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from .voice import command
from .direction import WakeDirection, estimate

class Speaker:
    def __init__(self,enabled=True):
        self.program=shutil.which("espeak-ng") if enabled else None
        self.process=None

    @property
    def speaking(self):
        return self.process is not None and self.process.poll() is None

    def stop(self):
        if self.speaking:
            self.process.terminate()
        self.process=None

    def say(self,text):
        self.stop()
        if self.program:
            try:
                self.process=subprocess.Popen([self.program,"-s","155","--",str(text)],
                                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except OSError:
                self.program=None

class Microphone:
    def __init__(self,models,emit,speaking):
        self.done=threading.Event()
        self.models,self.emit,self.speaking=Path(models),emit,speaking
        self.thread=threading.Thread(target=self.work,name="buddy-mic",daemon=True)
        self.thread.start()

    def work(self):
        try:
            import sounddevice as sd
            from vosk import Model, KaldiRecognizer, SetLogLevel
            SetLogLevel(-1)
            model=Model(str(self.models/"vosk-model-small-en-us-0.15"))
            configured=os.environ.get("BUDDY_STEREO_DEVICE","").strip()
            device=(int(configured) if configured.isdecimal() else configured) if configured else None
            stereo=bool(configured)
            rate=48000 if stereo else int(sd.query_devices(kind="input")["default_samplerate"])
            rec=KaldiRecognizer(model,rate)
            direction=WakeDirection()
            blocks=queue.Queue(maxsize=10)
            gap=threading.Event()
            def callback(data,frames,timing,status):
                try:
                    blocks.put_nowait((time.monotonic(),bytes(data),bool(status),self.speaking()))
                except queue.Full:
                    gap.set()
            with sd.RawInputStream(device=device,samplerate=rate,blocksize=max(1,rate//20),
                                   dtype="int32" if stereo else "int16",channels=2 if stereo else 1,callback=callback):
                stopped=False
                while not self.done.is_set():
                    try:
                        stamp,block,overrun,was_speaking=blocks.get(timeout=.15)
                    except queue.Empty:
                        continue
                    if gap.is_set():
                        direction.windows.clear()
                        gap.clear()
                        overrun=True
                    if time.monotonic()-stamp>.5:
                        direction.windows.clear()
                        continue
                    if stereo:
                        samples=array("i")
                        samples.frombytes(block)
                        left=[v >> 16 for v in samples[::2]]
                        right=[v >> 16 for v in samples[1::2]]
                        block=array("h",((a+b)//2 for a,b in zip(left,right))).tobytes()
                        if overrun:
                            direction.windows.clear()
                        else:
                            direction.observe(estimate(left,right,rate),stamp,was_speaking or self.speaking())
                    final=rec.AcceptWaveform(block)
                    obj=json.loads(rec.Result() if final else rec.PartialResult())
                    phrase=obj.get("text" if final else "partial","")
                    intent=command(phrase)
                    if stereo:
                        observed_at=time.monotonic()
                        observation=direction.on_words(phrase.lower().split(),final,stamp)
                        if observation is not None and not was_speaking and not self.speaking():
                            observation["block_to_decision_ms"]=round(1000*(observed_at-stamp),2)
                            self.emit("speaker_direction",observation,stamp)
                    if (was_speaking or self.speaking()) and intent and intent[0]!="stop":
                        intent=None
                    if intent and intent[0]=="stop" and not stopped:
                        self.emit("speech",intent,stamp)
                        stopped=True
                    elif final and intent and intent[0]!="stop" and not self.speaking():
                        self.emit("speech",intent,stamp)
                    if final:
                        stopped=False
        except Exception as exc:
            self.emit("mic_fault",type(exc).__name__,time.monotonic())

    def close(self):
        self.done.set()
        self.thread.join(timeout=1)
