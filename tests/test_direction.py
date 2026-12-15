import io
import tempfile
import unittest
import threading
from array import array
from types import SimpleNamespace
from unittest.mock import Mock, patch
from contextlib import redirect_stdout
from buddy.direction import WakeDirection, estimate, sample_pair, demo
from buddy.runtime import Runtime
from buddy.audio import Microphone


class DirectionTests(unittest.TestCase):
    def test_all_sides_and_mono(self):
        for label,lag in [("left",4),("centre",0),("right",-4)]:
            l,r=sample_pair(lag)
            self.assertEqual(estimate(l,r,16000).side,label)
            self.assertEqual(estimate(l,l,16000).side,"uncertain")
            self.assertEqual(estimate([0]*320,r,16000).side,"uncertain")
        with redirect_stdout(io.StringIO()):
            demo()

    def test_agreement_playback_and_repeat_wake(self):
        dl=estimate(*sample_pair(4),16000)
        dr=estimate(*sample_pair(-4),16000)
        gate=WakeDirection()
        for i,d in enumerate((dl,dr,dl)): gate.observe(d,.05*i,False)
        self.assertEqual(gate.on_words(["buddy"],False,.11)["side"],"uncertain")
        self.assertIsNone(gate.on_words(["buddy"],True,.12))
        for i in range(3): gate.observe(dl,1+i*.05,False)
        self.assertEqual(gate.on_words(["buddy"],False,1.1)["side"],"left")
        self.assertIsNone(gate.on_words(["buddy"],True,1.2))
        gate.observe(dl,2,True)
        for i in range(3): gate.observe(dl,2.05+i*.05,False)
        self.assertIsNone(gate.on_words(["buddy"],True,2.2))

    def test_turn_route_checks_freshness_game_and_operator(self):
        with tempfile.TemporaryDirectory() as td, patch("time.monotonic",return_value=20):
            a=Runtime(data=td)
            try:
                a.guard.pulse=Mock(return_value=True)
                a.operator_at=20
                for side,stamp in (("right",19.5),("uncertain",20),("centre",20)):
                    a.enqueue("speaker_direction",{"side":side},stamp); a.tick()
                a.guard.pulse.assert_not_called()
                a.enqueue("speaker_direction",{"side":"left"},20); a.tick()
                a.guard.pulse.assert_called_once_with(20,20.22,"left")
                a.guard.pulse.reset_mock()
                a.last_wake_turn=1
                a.act("game","relay")
                a.enqueue("speaker_direction",{"side":"left"},20); a.tick()
                a.guard.pulse.assert_not_called()
                a.act("stop")
                a.operator_at=10
                a.enqueue("speaker_direction",{"side":"right"},20); a.tick()
                a.guard.pulse.assert_not_called()
            finally:
                a.close()

    def test_stereo_input_supplies_mono_speech_and_wake_side(self):
        events=[]
        stopped=threading.Event()
        class Recognizer:
            def __init__(self,model,rate):
                self.calls=0
                self.rate=rate
            def AcceptWaveform(self,block):
                self.calls+=1
                assert len(block)==320*3*2 and self.rate==48000
                return self.calls==3
            def PartialResult(self):
                return '{"partial":""}'
            def Result(self):
                return '{"text":"buddy"}'
        def emit(kind,value,stamp):
            events.append((kind,value))
            if kind=="speech" or kind=="mic_fault":
                stopped.set()
        def stream(**kw):
            assert kw["channels"]==2 and kw["device"]==3 and kw["dtype"]=="int32"
            class Capture:
                def __enter__(self):
                    for seed in range(3):
                        left,right=sample_pair(4,seed)
                        samples=array("i",(value<<16 for a,b in zip(left,right) for _ in range(3) for value in (a,b)))
                        kw["callback"](samples.tobytes(),len(samples)//2,None,False)
                    return self
                def __exit__(self,*args): pass
            return Capture()
        dependencies={"sounddevice":SimpleNamespace(RawInputStream=stream),
                      "vosk":SimpleNamespace(KaldiRecognizer=Recognizer,Model=lambda path:path,SetLogLevel=lambda value:None)}
        with patch.dict("sys.modules",dependencies), patch.dict("os.environ",{"BUDDY_STEREO_DEVICE":"3"}):
            mic=Microphone(".",emit,lambda:False)
            try: self.assertTrue(stopped.wait(3))
            finally: mic.close()
        self.assertEqual([e[0] for e in events],["speaker_direction","speech"])
        self.assertEqual(events[0][1]["side"],"left")
        self.assertEqual(events[1][1],("wake",None))
