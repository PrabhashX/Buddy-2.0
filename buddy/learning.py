"""Persistent local feedback and optional threshold calibration on labelled cue scores."""
import csv
import json
import math
import os
import sqlite3
import tempfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from .stories import STORIES

DEFAULT = {"threshold": 0.65, "margin": 0.15}
LABELS = {"smile", "surprise", "neutral", "absent"}

def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default

class Preferences:
    """Beta-smoothed approval rate per theme, updated only on an explicit vote."""
    def __init__(self, path=None):
        self.path = path
        self.counts = {theme:[0,0] for theme in STORIES}
        if path:
            Path(path).parent.mkdir(parents=True,exist_ok=True)
            with self.connect() as db:
                db.execute("CREATE TABLE IF NOT EXISTS votes(theme TEXT PRIMARY KEY, positive INTEGER, negative INTEGER)")
                self.refresh(db)
        self.last_theme = None

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=1.0)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def refresh(self,db):
        for theme,yes,no in db.execute("SELECT theme,positive,negative FROM votes"):
            if theme in STORIES:
                self.counts[theme]=[yes,no]

    def choose(self):
        if self.path:
            with self.connect() as db:
                self.refresh(db)
        def rank(theme):
            yes, no = self.counts[theme]
            return ((yes+1)/(yes+no+2), theme != self.last_theme, -list(STORIES).index(theme))
        self.last_theme = max(STORIES, key=rank)
        return self.last_theme

    def vote(self, theme, positive):
        if theme not in self.counts or type(positive) is not bool:
            raise ValueError("Expected a theme and an explicit vote")
        if self.path:
            with self.connect() as db:
                db.execute("""INSERT INTO votes(theme,positive,negative) VALUES (?,?,?)
                ON CONFLICT(theme) DO UPDATE SET positive=positive+excluded.positive,
                negative=negative+excluded.negative""",(theme,int(positive),int(not positive)))
                self.refresh(db)
        else:
            self.counts[theme][0 if positive else 1] += 1

def profile(path=None):
    row = read_json(path, {}) if path else {}
    if isinstance(row, dict):
        t, m = row.get("threshold"), row.get("margin")
        if all(type(v) in (int,float) and math.isfinite(v) for v in (t,m)) and .4 <= t <= .9 and .05 <= m <= .4:
            return {"threshold":t,"margin":m}
    return DEFAULT.copy()

def decide(smile, surprise, visible, settings):
    if not visible or not all(type(x) in (int,float) and math.isfinite(x) and 0<=x<=1 for x in (smile,surprise)):
        return "abstain"
    if max(smile,surprise) <= .25:
        return "neutral"
    if max(smile,surprise) < settings["threshold"] or abs(smile-surprise) < settings["margin"]:
        return "abstain"
    return "smile" if smile>surprise else "surprise"

def score(rows, settings):
    wrong = covered = correct = visible_count = 0
    for label, visible, smile, surprise in rows:
        pred = decide(smile, surprise, visible, settings)
        is_visible = label != "absent"
        visible_count += is_visible
        wrong += pred in ("smile","surprise") and pred != label
        covered += is_visible and pred != "abstain"
        correct += pred == label or (label=="absent" and pred=="abstain")
    return {"n":len(rows),"wrong_expressive":wrong,"correct":correct,"covered":covered,
            "visible":visible_count,"coverage":covered/max(visible_count,1),"wrong_rate":wrong/len(rows)}

def train(csv_path, profile_path):
    parts = {"train":[],"validation":[]}
    groups = {key:set() for key in parts}
    counts = {key:Counter() for key in parts}
    with open(csv_path, newline="", encoding="utf-8-sig") as file:
        for line in csv.DictReader(file):
            split, label, group = line["split"],line["label"],line["group"].strip()
            if split not in parts or label not in LABELS or not group or line["visible"] not in ("0","1"):
                raise ValueError("Use train/validation, a coded group, valid labels and visibility 0/1")
            s, u = float(line["smile"]),float(line["surprise"])
            if not all(math.isfinite(x) and 0 <= x <= 1 for x in (s,u)):
                raise ValueError("Cue scores must be from 0 to 1")
            parts[split].append((label,line["visible"]=="1",s,u))
            groups[split].add(group)
            counts[split][label] += 1
    if groups["train"] & groups["validation"] or any(min(c[k] for k in LABELS)<2 for c in counts.values()):
        raise ValueError("Use disjoint participant/session groups and at least two rows per label in each split")
    old = profile(profile_path)
    options = [old]+[{"threshold":t,"margin":m} for t in (.45,.55,.65,.75,.85) for m in (.1,.15,.2,.25)]
    def utility(p):
        r = score(parts["train"],p)
        return (r["wrong_rate"]<=.1 and r["coverage"]>=.7, r["correct"]-2*r["wrong_expressive"],r["coverage"])
    chosen = max(options,key=utility)
    prior, candidate = (score(parts["validation"],p) for p in (old,chosen))
    promote = (chosen != old and candidate["wrong_rate"] <= .1 and candidate["coverage"] >= .7
               and candidate["wrong_expressive"] <= prior["wrong_expressive"]
               and candidate["correct"] >= prior["correct"]
               and (candidate["correct"]>prior["correct"] or candidate["wrong_expressive"]<prior["wrong_expressive"]))
    if promote:
        atomic_json(profile_path, {**chosen,"format":1,"validation":candidate})
    return {"promoted":promote,"candidate":chosen,"previous_validation":prior,"candidate_validation":candidate}
