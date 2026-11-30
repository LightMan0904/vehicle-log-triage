#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Convert a serial-trace RTF log (Qt/Windows monitor export) to readable text.

Handles: \\uNNNN? unicode escapes (signed 16-bit), \\line / \\par, \\cfN color
runs, font/color tables, and strips the rest of the RTF control words.

Usage:
    python rtf_to_text.py trace.rtf [trace.txt] [--keep-color] [--no-number]

Only the Python standard library is required.
"""
import argparse
import re
import sys


def convert(src, keep_color):
    raw = open(src, 'rb').read()
    t = raw.decode('latin-1')

    # drop destination groups that never contain log text
    t = re.sub(r'\{\\fonttbl.*?\}\}', '', t, flags=re.S)
    t = re.sub(r'\{\\colortbl;.*?\}', '', t, flags=re.S)
    t = re.sub(r'\{\\stylesheet.*?\}\}', '', t, flags=re.S)
    t = re.sub(r'\{\\info.*?\}\}', '', t, flags=re.S)

    # \uN?  (N is a signed 16-bit code unit, '?' is the fallback char)
    def u_repl(mo):
        n = int(mo.group(1))
        if n < 0:
            n += 65536
        return chr(n)

    t = re.sub(r'\\u(-?[0-9]+)\s?\??', u_repl, t)

    t = t.replace('\\line', '\n').replace('\\par', '\n').replace('\\tab', '\t')

    # color runs -> <cN> markers (only when asked)
    t = re.sub(r'\\cf([0-9]+)', (lambda mo: '<c%s>' % mo.group(1)) if keep_color else '', t)

    # remaining control words / groups
    t = re.sub(r'\\[a-zA-Z]+-?[0-9]*[ ]?', '', t)
    t = t.replace('\\{', '{').replace('\\}', '}').replace('\\\\', '\\')
    t = t.replace('{', '').replace('}', '')

    lines = [ln.rstrip() for ln in t.split('\n')]
    return [ln for ln in lines if ln.strip()]


def main():
    ap = argparse.ArgumentParser(description='RTF serial-trace log -> plain text')
    ap.add_argument('input', help='input .rtf')
    ap.add_argument('output', nargs='?', help='output .txt (default: <input>.txt)')
    ap.add_argument('--keep-color', action='store_true', help='keep color runs as <cN> markers')
    ap.add_argument('--no-number', action='store_true', help='do not prefix line numbers')
    args = ap.parse_args()

    out = args.output or re.sub(r'\.rtf$', '', args.input, flags=re.I) + '.txt'
    lines = convert(args.input, args.keep_color)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        for i, ln in enumerate(lines, 1):
            f.write(('%06d\t%s\n' % (i, ln)) if not args.no_number else (ln + '\n'))
    print('input : %s' % args.input)
    print('lines : %d' % len(lines))
    print('output: %s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
