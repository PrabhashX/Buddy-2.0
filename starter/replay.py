import argparse
import importlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULES = {'A': 'voice', 'B': 'face', 'C': 'games', 'D': 'safety'}

def main():
    parser = argparse.ArgumentParser(description='Replay synthetic BUDDY contracts on a laptop.')
    parser.add_argument('component', choices=[*MODULES, 'all'])
    args = parser.parse_args()
    choices = MODULES if args.component == 'all' else [args.component]
    count = 0
    failed = 0
    for letter in choices:
        run = importlib.import_module('modules.' + MODULES[letter]).run
        cases = json.loads((ROOT / 'fixtures' / (letter + '.json')).read_text(encoding='utf-8'))
        for case in cases:
            value = run(case['input'])
            count += 1
            passed = value == case['expected']
            failed += not passed
            print(f"{letter} {case['case']}: {'PASS' if passed else 'FAIL'} | {value!r}")
    print(f'{count - failed}/{count} synthetic contract cases passed.')
    return int(bool(failed))

if __name__ == '__main__':
    raise SystemExit(main())
