"""Generate blank protocols and analyse coded trials. No device or model access."""
import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from random import Random
from statistics import median

from .learning import LABELS, decide, profile

SIDES = ("left", "centre", "right")
CONTROLS = ("noise", "overlap", "playback")
A_FIELDS = "trial,condition,target,wake,single_window,gate,delay_ms,session".split(",")
B_FIELDS = "split,group,label,visible,smile,surprise".split(",")
C_FIELDS = "pair,round,pattern,hint,first,retry,slots1,slots2".split(",")


def manifest(folder):
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    rng = Random(156)
    calls = [(noise, side) for noise in ("quiet","noise") for side in SIDES for _ in range(6)]
    calls += [(control, "none") for control in CONTROLS for _ in range(4)]
    rng.shuffle(calls)
    plans = {"A":(A_FIELDS, [[f"A{i:02}",*v] for i,v in enumerate(calls,1)]),
             "B":(B_FIELDS, [["test","",label] for label in sorted(LABELS) for _ in range(15)]),
             "C":(C_FIELDS, [])}
    rng.shuffle(plans["B"][1])
    for p in range(6):
        for r in range(2):
            plans["C"][1].append([f"P{p+1:02}",r+1,("ABC","ABA","AAB")[p//2],
                                   ("targeted","full")[(p+r)%2]])
    for letter,(fields,rows) in plans.items():
        with (root/(letter+".csv")).open("x",newline="",encoding="utf8") as f:
            w=csv.writer(f)
            w.writerow(fields)
            for row in rows:
                w.writerow(row+[""]*(len(fields)-len(row)))


def read(file):
    with Path(file).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def ratio(n,d):
    return dict(count=n,denominator=d,rate=round(n/d,4) if d else None)


def unique(rows,keys):
    ids=[tuple(r[k] for k in keys) for r in rows]
    if any(not all(k.strip() for k in id_) for id_ in ids) or len(set(ids))!=len(ids):
        raise ValueError("Missing or repeated trial identifier")


def audio(rows):
    unique(rows,["trial"])
    for r in rows:
        if r["wake"] not in ("0","1") or r["target"] not in (*SIDES,"none"):
            raise ValueError("Use a marked side or none and code wake as 0/1")
        if r["condition"] not in (CONTROLS if r["target"]=="none" else ("noise","quiet")):
            raise ValueError("Unknown condition")
        for k in ("single_window","gate"):
            if r[k] not in (*SIDES,"uncertain","miss") or (r[k]=="miss")!=(r["wake"]=="0"):
                raise ValueError("Enter miss for both methods only on a missed wake")
        if r["delay_ms"] and not 0<=float(r["delay_ms"])<math.inf:
            raise ValueError("Invalid delay")
    calls=[r for r in rows if r["target"]!="none"]
    control=[r for r in rows if r["target"]=="none"]
    result={"missed_wakes":sum(r["wake"]=="0" for r in calls),"paired_calls":len(calls)}
    for k in ("single_window","gate"):
        chosen=[r for r in calls if r[k] in SIDES]
        wrong=sum(r[k] in ("left","right") and r[k]!=r["target"] for r in calls)
        result[k]={"wrong_side":ratio(wrong,len(calls)), "coverage":ratio(len(chosen),len(calls)),
                   "correct_accepted":ratio(sum(r[k]==r["target"] for r in chosen),len(chosen)),
                   "control_turn":ratio(sum(r[k] in ("left","right") for r in control),len(control)),
                   "abstained":sum(r[k]=="uncertain" for r in calls)}
    times=[float(r["delay_ms"]) for r in calls if r["gate"] in ("left","right") and r["delay_ms"]]
    result["timed_requests"]=len(times)
    result["median_delay_ms"]=median(times) if times else None
    result["cells"]=dict(Counter(r["condition"]+"/"+r["target"] for r in rows))
    return result


def faces(rows, calibration, settings):
    if any(r["split"]!="test" or not r["group"].strip() or r["label"] not in LABELS or
           r["visible"] not in ("0","1") for r in rows):
        raise ValueError("Use labelled test groups only")
    if {r["group"].strip() for r in rows} & {r["group"].strip() for r in calibration}:
        raise ValueError("Evaluation groups overlap calibration")
    results={"settings":settings,"labels":dict(Counter(r["label"] for r in rows))}
    for policy in ("strongest","gate"):
        matrix=Counter()
        wrong=expressed=covered=visible=0
        for r in rows:
            s,u=float(r["smile"]),float(r["surprise"])
            if not (0<=s<=1 and 0<=u<=1):
                raise ValueError("Invalid score")
            ok=r["visible"]=="1"
            base="abstain" if not ok else ("neutral" if max(s,u)<=.25 else ("smile" if s>=u else "surprise"))
            pred=base if policy=="strongest" else decide(s,u,ok,settings)
            label=r["label"]
            matrix[label+"->"+pred]+=1
            visible+=label!="absent"
            covered+=label!="absent" and pred!="abstain"
            expressed+=pred in ("smile","surprise")
            wrong+=pred in ("smile","surprise") and label!=pred
        results[policy]={"wrong_expressive":ratio(wrong,len(rows)), "visible_coverage":ratio(covered,visible),
                         "expressed":expressed,"confusion":dict(matrix)}
    return results


def relay(rows):
    unique(rows,["pair","round"])
    out={}
    for r in rows:
        if r["hint"] not in ("targeted","full") or r["first"] not in ("correct","miss","withdrawn"):
            raise ValueError("Invalid hint or first answer")
        if r["first"]=="miss":
            if r["retry"] not in ("correct","miss","none"):
                raise ValueError("A first miss requires a retry outcome or none")
        elif r["retry"]:
            raise ValueError("Only first misses can have retries")
        for k,slot in (("first","slots1"),("retry","slots2")):
            if r.get(slot) and (r[k] not in ("miss","correct") or not 0<=int(r[slot])<=3 or
                                (int(r[slot])==3)!=(r[k]=="correct")):
                raise ValueError("Matching slot count conflicts with outcome")
    for name in ("targeted","full"):
        group=[r for r in rows if r["hint"]==name]
        misses=[r for r in group if r["first"]=="miss"]
        out[name]={"first_success":sum(r["first"]=="correct" for r in group),
                   "withdrawn":sum(r["first"]=="withdrawn" for r in group),
                   "no_retry":sum(r["retry"]=="none" for r in misses),
                   "recovered":ratio(sum(r["retry"]=="correct" for r in misses),len(misses))}
    by_pair={}
    for r in rows:
        if r["first"]=="miss":
            by_pair.setdefault(r["pair"],{})[r["hint"]]=int(r["retry"]=="correct")
    out["paired_miss_differences_target_minus_full"]=[v["targeted"]-v["full"] for v in by_pair.values() if len(v)==2]
    return out


def motion(rows):
    unique(rows,["case","repeat","policy"])
    paired={}
    for r in rows:
        if r["source"]!="simulated" or r["expected"] not in ("0","1") or r["permit"] not in ("0","1"):
            raise ValueError("Use the native simulated matrix only")
        key=(r["case"],r["repeat"],r["cm"],r["expected"])
        paired.setdefault(key,set()).add(r["policy"])
    if any(p!={"range_only","guard"} for p in paired.values()):
        raise ValueError("Mismatched simulated scenarios")
    result={"source":"simulated","paired_scenarios":len(paired)}
    for mode in ("range_only","guard"):
        subset=[r for r in rows if r["policy"]==mode]
        def count(expected):
            relevant=[r for r in subset if r["expected"]==expected]
            return ratio(sum(int(r["permit"]) for r in relevant),len(relevant))
        result[mode]={"false_permit":count("0"),"valid_start":count("1")}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("part",choices=["plan","A","B","C","D"])
    p.add_argument("path")
    p.add_argument("--calibration")
    p.add_argument("--profile")
    a=p.parse_args()
    try:
        if a.part=="plan":
            manifest(a.path)
            return
        rows=read(a.path)
        if not rows:
            raise ValueError("No data")
        if a.part=="B":
            if a.profile and (not a.calibration or not Path(a.profile).is_file()):
                raise ValueError("Supply the fitted profile and its calibration file")
            results=faces(rows,read(a.calibration) if a.calibration else [],profile(a.profile))
        else:
            results={"A":audio,"C":relay,"D":motion}[a.part](rows)
        print(json.dumps(results,indent=2,allow_nan=False))
    except (OSError,KeyError,ValueError,TypeError) as e:
        p.error(str(e))


if __name__=="__main__":
    main()
