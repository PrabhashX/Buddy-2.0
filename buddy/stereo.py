"""Inspect microphone order and duplicated channels without saving any audio."""
from array import array
import math
from .direction import estimate


def inspect(pcm):
    pairs=array("i")
    pairs.frombytes(pcm)
    if len(pairs)<720 or len(pairs)%2:
        raise ValueError("Expected stereo int32 PCM")
    l=[v>>16 for v in pairs[::2]]
    r=[v>>16 for v in pairs[1::2]]
    rms=lambda data: round(math.sqrt(sum(v*v for v in data)/len(data)))
    return rms(l),rms(r),l==r,estimate(l,r,48000)


def main():
    import os
    import sounddevice as sd
    device=os.getenv("BUDDY_STEREO_DEVICE","").strip()
    if not device:
        raise SystemExit("Use python -m sounddevice and set BUDDY_STEREO_DEVICE first.")
    device=int(device) if device.isdigit() else device
    print("No recording saved. Use separate sounds at the two ports, then one frontal caller.")
    counts=dict(left=0,right=0,centre=0,uncertain=0)
    identical=silent=0
    with sd.RawInputStream(device=device,samplerate=48000,channels=2,dtype="int32",blocksize=2400) as stream:
        for i in range(200):
            block,lost=stream.read(2400)
            if lost:
                raise SystemExit("Capture overrun. Repeat with less load.")
            a,b,same,x=inspect(bytes(block))
            identical+=same
            silent+=min(a,b)<35
            counts[x.side]+=1
            if i%5==0:
                print(f"RMS L {a:5}  R {b:5}   {x.side:10} peak {x.correlation:.2f}",flush=True)
    print(counts,"identical blocks",identical,"quiet blocks",silent)
    if identical==200 or silent==200 or not counts["left"] or not counts["right"]:
        raise SystemExit("Side check incomplete. Leave motion off and verify real channels, level and order.")
    print("Both sides occurred. Confirm each against the physical speaker marks before use.")


if __name__=="__main__":
    main()
