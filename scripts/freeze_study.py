"""Compare the two scoring deadlines on the same labelled turns. No devices are opened."""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from buddy.freeze_timing import MAX_DRIVE_AGE_MS, SCORE_GRACE_MS, TURN_SECONDS
from buddy.games import Games

FIELDS = ("trace", "expected_point", "event", "capture_ms", "arrival_ms")
POLICIES = {"strict": 0, "score_grace": SCORE_GRACE_MS}


def read_trials(path):
    trials = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != list(FIELDS):
            raise ValueError("Expected columns: " + ", ".join(FIELDS))
        for row in reader:
            name, label, event = (row[k].strip() for k in FIELDS[:3])
            if not name:
                raise ValueError("Each row needs a coded trace ID")
            if event == "start":
                if name in trials or label not in ("0", "1"):
                    raise ValueError(f"Use exactly one start row per trace, labelled 0 or 1: {name}")
                trials[name] = (int(label), [])
                continue
            if name not in trials or label or event not in ("release", "thumb", "palm", "stop"):
                raise ValueError(f"Invalid event row for {name}")
            cap, arrival = (float(row[k]) for k in FIELDS[3:])
            if not all(map(math.isfinite, (cap, arrival))) or arrival < 0 or cap > arrival:
                raise ValueError(f"Invalid timing for {name}")
            trials[name][1].append((event, cap, arrival))
    if not trials:
        raise ValueError("The file contains no labelled turns")
    return trials


def replay(events, grace_ms, extra_delay):
    game = Games(grace_ms)
    game.start("freeze", 0.0, camera=True)
    arrivals = [(arrival + (extra_delay if kind in ("release", "thumb") else 0), kind, cap)
                for kind, cap, arrival in events]
    arrivals.sort(key=lambda row: (row[0], row[1] not in ("stop", "palm")))
    points = requests = expired = 0
    for arrival, gesture, cap in arrivals:
        game.tick(arrival / 1000)
        if not game.name or game.round != 1:
            break
        if gesture in ("stop", "palm"):
            game.stop()
            break
        for kind, _ in game.input(gesture, cap / 1000, arrival / 1000, origin="camera"):
            if kind == "reward":
                points += 1
            elif kind == "pulse":
                requests += 1
                expired += arrival >= TURN_SECONDS * 1000 or arrival - cap >= MAX_DRIVE_AGE_MS
    return points, requests, expired


def compare(trials, delays):
    rows = []
    for delay in delays:
        for policy, grace in POLICIES.items():
            for name, (expected, events) in trials.items():
                points, requests, expired = replay(events, grace, delay)
                rows.append(dict(trace=name, policy=policy, extra_delay_ms=delay, expected_point=expected,
                                 points=points, requests=requests, expired_requests=expired))
    return rows


def export_run(path):
    """Export all observed attempts, including a start row when the classifier missed the hand."""
    rows = []
    active, opened = None, None
    with path.open(encoding="utf-8") as f:
        for line in f:
            event = json.loads(line)
            kind, value = event["type"], event["payload"]
            if kind == "freeze_window":
                active = f'{event["session"]}-{value["turn"]}'
                opened = value["opened"]
                rows.append((active, "", "start", 0, 0))
            elif kind == "freeze_sample" and active == f'{event["session"]}-{value["turn"]}':
                if value["origin"] != "camera":
                    raise ValueError("The session includes a panel gesture. Use camera-only study turns.")
                rows.append((active, "", value["gesture"], value["capture_ms"], value["arrival_ms"]))
            elif kind == "halt" and active:
                offset = max(0.0, round((event["mono"] - opened) * 1000, 3))
                rows.append((active, "", "stop", offset, offset))
                active = None
    if not rows:
        raise ValueError("No timing windows recorded. Enable BUDDY_TIMING_LOG=1 and start Freeze Dance with camera on.")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path, help="A hand-labelled trace CSV")
    source.add_argument("--export-run", type=Path, help="Create a trace CSV from a Pi session for independent labelling")
    parser.add_argument("--out", type=Path, help="Create a new CSV file")
    parser.add_argument("--delays", type=int, nargs="+", default=[0, 150, 300], help="Extra observation delays in ms")
    args = parser.parse_args()
    try:
        if args.export_run:
            if not args.out:
                raise ValueError("Use --out to name the new trace CSV")
            rows = export_run(args.export_run)
            with args.out.open("x", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(FIELDS)
                writer.writerows(rows)
            print("Created", args.out, "- give every start row an independently observed 0 or 1 label.")
            return
        if any(d < 0 for d in args.delays) or len(set(args.delays)) != len(args.delays):
            raise ValueError("Use unique, non-negative delays")
        path = args.input or ROOT / "examples/freeze_timing_synthetic.csv"
        trials = read_trials(path)
        print("Labelled file:" if args.input else "Invented examples:", path.name, "| unique turns:", len(trials))
        rows = compare(trials, args.delays)
        for delay in args.delays:
            for policy in POLICIES:
                group = [r for r in rows if r["extra_delay_ms"] == delay and r["policy"] == policy]
                yes = [r for r in group if r["expected_point"]]
                no = [r for r in group if not r["expected_point"]]
                hits = sum(r["points"] >= 1 for r in yes)
                false = sum(r["points"] >= 1 for r in no)
                duplicate = sum(max(0, r["points"] - 1) for r in group)
                expired = sum(r["expired_requests"] for r in group)
                print(f"{delay:4} ms {policy:11} valid {hits}/{len(yes)}  false {false}/{len(no)}  "
                      f"duplicate points {duplicate}  expired requests {expired}")
        if args.out:
            with args.out.open("x", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
            print("Wrote paired rows to", args.out)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"Freeze study: {exc}\n")


if __name__ == "__main__":
    main()
