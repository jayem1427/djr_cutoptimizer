#!/usr/bin/env python3
"""Keep the shared files the same in both repos: optimizer.js comes from the calculator
repo, ramp.js goes to it from web/.

    python tools/sync_web.py                 # sync with ../cutcalculator
    python tools/sync_web.py --from PATH     # sync with another checkout
    python tools/sync_web.py --check         # exit 1 if web/ differs from the checkout
"""
import argparse
import filecmp
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ['optimizer.js']   # calculator -> web/
OURS = ['ramp.js']         # web/ -> calculator
DEST = os.path.join(ROOT, 'web')
SOURCE = os.path.join(os.path.dirname(ROOT), 'cutcalculator')


def stale(source=SOURCE):
    return [f for f in FILES + OURS if not os.path.exists(os.path.join(DEST, f))
            or not os.path.exists(os.path.join(source, f))
            or not filecmp.cmp(os.path.join(source, f), os.path.join(DEST, f), shallow=False)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--from', dest='source', default=SOURCE)
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    if not all(os.path.isfile(os.path.join(args.source, f)) for f in FILES):
        sys.exit(f'{args.source} is not a cutcalculator checkout')
    if args.check:
        bad = stale(args.source)
        if bad:
            sys.exit('out of date: ' + ', '.join(bad) + '. Run python tools/sync_web.py')
        print('web/ matches ' + args.source)
        return
    os.makedirs(DEST, exist_ok=True)
    for f in FILES:
        shutil.copyfile(os.path.join(args.source, f), os.path.join(DEST, f))
    for f in OURS:
        shutil.copyfile(os.path.join(DEST, f), os.path.join(args.source, f))
    print('copied ' + ', '.join(FILES) + ' from and ' + ', '.join(OURS) + ' to ' + args.source)


if __name__ == '__main__':
    main()
