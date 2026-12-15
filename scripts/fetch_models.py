"""Download and validate the three vendor models. A retry reuses verified files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import urllib.request
from zipfile import ZipFile

VOICE="vosk-model-small-en-us-0.15"
ASSETS={
    "face_landmarker.task":"https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
    "gesture_recognizer.task":"https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task",
    VOICE+".zip":"https://alphacephei.com/vosk/models/"+VOICE+".zip",
}

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def verify_task(path):
    with ZipFile(path) as z:
        if not any(n.endswith((".tflite",".task")) for n in z.namelist()) or z.testzip():
            raise ValueError("Unexpected model bundle: "+path.name)

def install(folder):
    folder.mkdir(parents=True,exist_ok=True)
    manifest=folder/"downloads.json"
    previous=json.loads(manifest.read_text()) if manifest.is_file() else {}
    entries={}
    with tempfile.TemporaryDirectory(dir=folder,prefix="buddy-models-") as td:
        temp=Path(td)
        for name,url in ASSETS.items():
            target=folder/name
            if target.is_file() and previous.get(name,{}).get("sha256")==sha(target):
                staged=target
            else:
                staged=temp/name
                print("Downloading",name,flush=True)
                with urllib.request.urlopen(url,timeout=60) as response, staged.open("wb") as fp:
                    shutil.copyfileobj(response,fp)
                if staged.stat().st_size<10000:
                    raise ValueError("Incomplete model download: "+name)
            digest=sha(staged)
            if name.endswith(".task"):
                verify_task(staged)
            else:
                with ZipFile(staged) as zipfile:
                    if zipfile.testzip() or VOICE+"/am/final.mdl" not in zipfile.namelist():
                        raise ValueError("Invalid Vosk model archive")
                    if not (folder/VOICE/"am"/"final.mdl").is_file():
                        for entry in zipfile.infolist():
                            dest=(temp/entry.filename).resolve()
                            if not dest.is_relative_to((temp/VOICE).resolve()):
                                raise ValueError("Unexpected archive path")
                        zipfile.extractall(temp)
                        existing=folder/VOICE
                        if existing.exists():
                            raise ValueError("Incomplete existing Vosk directory. Move it aside and rerun.")
                        os.replace(temp/VOICE,existing)
            if staged!=target:
                os.replace(staged,target)
            entries[name]={"url":url,"sha256":digest,"bytes":target.stat().st_size}
            print("Verified",name,digest)
        temp_manifest=temp/manifest.name
        temp_manifest.write_text(json.dumps(entries,indent=2),encoding="utf-8")
        os.replace(temp_manifest,manifest)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--directory",type=Path,required=True)
    install(p.parse_args().directory.expanduser().resolve())
