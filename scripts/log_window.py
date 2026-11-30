#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Slice a huge log file by time window and/or keyword, and print simple stats.

Works with SecureCRT-style logs whose lines start with [HH:MM:SS:mmm] (or
[HH:MM:SS.mmm]) and may contain the device date ("2026-11-24 13:39:53").

Usage:
    python log_window.py system.log --start 13:39:00 --end 13:42:00
    python log_window.py system.log --start 13:39:00 --end 13:42:00 --grep "9101|Mmst" --out win.txt
    python log_window.py system.log --start 13:39:00 --end 13:42:00 --stats
    python log_window.py system.log --grep "payload parse fail" --date 2026-11-24

Only the Python standard library is required.
"""
import argparse
import re
import sys

TS_RE = re.compile(r'^\[(\d\d):(\d\d):(\d\d)[:.](\d\d\d)\]')
DATE_RE = re.compile(r'(20\d\d)-(\d\d)-(\d\d)')


def to_seconds(text):
    parts = text.strip().split(':')
    if len(parts) == 2:
        h, m, s = int(parts[0]), int(parts[1]), 0
    elif len(parts) == 3:
        h, m, s = int(parts[0]), int(parts[1]), int(float(parts[2]))
    else:
        raise ValueError('bad time: %r' % text)
    return h * 3600 + m * 60 + s


def in_window(t, start, end):
    if start is None and end is None:
        return True
    if start is None:
        return t <= end
    if end is None:
        return t >= start
    if start <= end:
        return start <= t <= end
    return t >= start or t <= end  # window crosses midnight


def main():
    ap = argparse.ArgumentParser(description='time-window slicer for big logs')
    ap.add_argument('log', help='input log file')
    ap.add_argument('--start', help='HH:MM:SS')
    ap.add_argument('--end', help='HH:MM:SS')
    ap.add_argument('--date', help='YYYY-MM-DD (filter by device date inside the line)')
    ap.add_argument('--grep', action='append', default=[], help='keep lines matching this regex (repeatable, OR)')
    ap.add_argument('--exclude', action='append', default=[], help='drop lines matching this regex (repeatable)')
    ap.add_argument('--out', help='write matched lines here (default: stdout)')
    ap.add_argument('--stats', action='store_true', help='print per-minute counts and per-grep counts')
    ap.add_argument('--limit', type=int, default=0, help='stop after N matched lines (0 = no limit)')
    ap.add_argument('--encoding', default='utf-8', help='file encoding (default utf-8, replace errors)')
    args = ap.parse_args()

    start = to_seconds(args.start) if args.start else None
    end = to_seconds(args.end) if args.end else None
    greps = [re.compile(p, re.I) for p in args.grep]
    excludes = [re.compile(p, re.I) for p in args.exclude]

    keep_lines = []
    minute_count = {}
    grep_count = [0] * len(greps)
    cur_date = None
    cur_t = None
    n = 0

    with open(args.log, 'r', encoding=args.encoding, errors='replace') as f:
        for lineno, line in enumerate(f, 1):
            m = TS_RE.match(line)
            if m:
                cur_t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            dm = DATE_RE.search(line)
            if dm:
                cur_date = '%s-%s-%s' % dm.groups()
            if args.date and cur_date and cur_date != args.date:
                continue
            if greps and not any(p.search(line) for p in greps):
                continue
            if excludes and any(p.search(line) for p in excludes):
                continue
            if cur_t is not None and not in_window(cur_t, start, end):
                continue

            keep_lines.append('%06d\t%s' % (lineno, line.rstrip('\n')))
            n += 1
            if cur_t is not None:
                hhmm = '%02d:%02d' % (cur_t // 3600, (cur_t % 3600) // 60)
                minute_count[hhmm] = minute_count.get(hhmm, 0) + 1
            for i, p in enumerate(greps):
                if p.search(line):
                    grep_count[i] += 1
            if args.limit and n >= args.limit:
                break

    if args.out:
        with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(keep_lines) + ('\n' if keep_lines else ''))
        print('matched %d lines -> %s' % (n, args.out))
    else:
        sys.stdout.write('\n'.join(keep_lines) + ('\n' if keep_lines else ''))

    if args.stats:
        print('\n# per-minute counts')
        for k in sorted(minute_count):
            print('  %s  %d' % (k, minute_count[k]))
        if greps:
            print('# per-pattern counts')
            for p, c in zip(args.grep, grep_count):
                print('  %-40s %d' % (p, c))
    return 0


if __name__ == '__main__':
    sys.exit(main())
