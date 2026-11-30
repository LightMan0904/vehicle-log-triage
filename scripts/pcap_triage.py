#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal pcap triage: conversation summary + TCP stream / frame-chain walk.

Two subcommands:

  summary  list conversations with payload bytes, retransmissions, RST/FIN,
           receive-window stats and top talkers.
  frames   reassemble one TCP direction, scan a sync word and walk the frame
           chain to find where the stream breaks and how much of the last
           frame arrived (useful for "declared length vs bytes actually sent").

Classic pcap only (Ethernet / Linux SLL / raw IP). Convert pcapng first:
    tshark -r in.pcapng -F pcap -w out.pcap

Only the Python standard library is required.

Examples:
    python pcap_triage.py summary edr.pcap
    python pcap_triage.py frames edr.pcap --src 192.0.2.10 --dst 192.0.2.4 \
        --dport 7789 --sync 3a4f3a40 --len-offset 4 --len-size 3 --len-extra 4
"""
import argparse
import struct
import sys
from collections import defaultdict

LINK_ETH = 1
LINK_SLL = 113
LINK_RAW = 101


def read_pcap(path):
    data = open(path, 'rb').read()
    if len(data) < 24:
        raise SystemExit('file too short: %s' % path)
    magic = data[:4]
    if magic == b'\x0a\x0d\x0d\x0a':
        raise SystemExit('pcapng not supported; convert: tshark -r in.pcapng -F pcap -w out.pcap')
    if magic == b'\xd4\xc3\xb2\xa1':
        endian = '<'
    elif magic == b'\xa1\xb2\xc3\xd4':
        endian = '>'
    else:
        raise SystemExit('not a pcap file: magic=%s' % magic.hex())
    ver_major, ver_minor, _tz, _sf, snaplen, linktype = struct.unpack(endian + 'HHiIII', data[4:24])
    pkts = []
    off = 24
    while off + 16 <= len(data):
        ts_sec, ts_usec, incl, _orig = struct.unpack(endian + 'IIII', data[off:off + 16])
        off += 16
        pkt = data[off:off + incl]
        off += incl
        pkts.append((ts_sec + ts_usec / 1e6, pkt))
    return pkts, linktype, snaplen, (ver_major, ver_minor)


def parse_packet(pkt, linktype):
    """-> (src, dst, proto, sport, dport, payload, flags, win, seq) or None."""
    if linktype == LINK_ETH:
        if len(pkt) < 14:
            return None
        eth_type = struct.unpack('!H', pkt[12:14])[0]
        ip = pkt[14:]
        if eth_type == 0x8100 and len(pkt) >= 18:
            ip = pkt[18:]
    elif linktype == LINK_SLL:
        if len(pkt) < 16:
            return None
        ip = pkt[16:]
    elif linktype == LINK_RAW:
        ip = pkt
    else:
        return None
    if len(ip) < 20 or (ip[0] >> 4) != 4:
        return None
    ihl = (ip[0] & 0xF) * 4
    proto = ip[9]
    src = '.'.join(str(b) for b in ip[12:16])
    dst = '.'.join(str(b) for b in ip[16:20])
    total = struct.unpack('!H', ip[2:4])[0]
    if total < ihl or total > len(ip):
        total = len(ip)
    body = ip[ihl:total]
    if proto == 6 and len(body) >= 20:
        sport, dport, seq, _ack = struct.unpack('!HHII', body[:12])
        doff = (body[12] >> 4) * 4
        flags = body[13]
        win = struct.unpack('!H', body[14:16])[0]
        return src, dst, proto, sport, dport, body[doff:], flags, win, seq
    if proto == 17 and len(body) >= 8:
        sport, dport = struct.unpack('!HH', body[:4])
        return src, dst, proto, sport, dport, body[8:], 0, 0, 0
    return src, dst, proto, 0, 0, body, 0, 0, 0


def cmd_summary(args):
    pkts, linktype, snaplen, ver = read_pcap(args.path)
    if not pkts:
        print('no packets')
        return 0
    t0 = pkts[0][0]
    t1 = pkts[-1][0]
    print('file      : %s' % args.path)
    print('pcap v%d.%d linktype=%d snaplen=%d packets=%d' % (ver[0], ver[1], linktype, snaplen, len(pkts)))
    import datetime
    print('first ts  : %s' % datetime.datetime.fromtimestamp(t0))
    print('last ts   : %s' % datetime.datetime.fromtimestamp(t1))
    print('duration  : %.3f s' % (t1 - t0))

    flows = defaultdict(lambda: {
        'pkts': 0, 'bytes': 0, 'payload': 0, 'first': None, 'last': None,
        'seg': [], 'seqs': defaultdict(int), 'dup': 0, 'ooo': 0,
        'rst': 0, 'fin': 0, 'syn': 0, 'win_min': None, 'win_max': None, 'zero_win': 0,
    })
    for ts, pkt in pkts:
        parsed = parse_packet(pkt, linktype)
        if not parsed:
            continue
        src, dst, proto, sport, dport, payload, flags, win, seq = parsed
        key = (proto, tuple(sorted(['%s:%d' % (src, sport), '%s:%d' % (dst, dport)])))
        f = flows[key]
        f['pkts'] += 1
        f['bytes'] += len(payload) + 40
        f['payload'] += len(payload)
        if f['first'] is None:
            f['first'] = ts
        f['last'] = ts
        if proto == 6:
            if flags & 0x02:
                f['syn'] += 1
            if flags & 0x01:
                f['fin'] += 1
            if flags & 0x04:
                f['rst'] += 1
            if win == 0:
                f['zero_win'] += 1
            f['win_min'] = win if f['win_min'] is None else min(f['win_min'], win)
            f['win_max'] = win if f['win_max'] is None else max(f['win_max'], win)
            if payload:
                f['seg'].append(len(payload))
                f['seqs'][seq] += 1
            if seq in f['seqs']:
                pass
        else:
            if payload:
                f['seg'].append(len(payload))

    rows = sorted(flows.items(), key=lambda kv: -kv[1]['payload'])
    print('\nconversations: %d' % len(flows))
    for (proto, ends), f in rows[:args.top]:
        dur = (f['last'] - f['first']) or 1e-9
        pname = 'TCP' if proto == 6 else ('UDP' if proto == 17 else 'IP')
        print('\n[%s] %s <-> %s' % (pname, ends[0], ends[1]))
        print('  pkts=%d payload=%d B  dur=%.3fs  rate=%.2f MB/s'
              % (f['pkts'], f['payload'], dur, f['payload'] / dur / 1e6))
        if proto == 6:
            dup = sum(v - 1 for v in f['seqs'].values() if v > 1)
            print('  syn=%d fin=%d rst=%d retrans(dup seq)=%d window=%s..%s zero_win=%d'
                  % (f['syn'], f['fin'], f['rst'], dup, f['win_min'], f['win_max'], f['zero_win']))
            if f['seg']:
                print('  data seg size: min=%d max=%d avg=%.0f'
                      % (min(f['seg']), max(f['seg']), sum(f['seg']) / len(f['seg'])))
        elif f['seg']:
            print('  datagram size: min=%d max=%d avg=%.0f'
                  % (min(f['seg']), max(f['seg']), sum(f['seg']) / len(f['seg'])))
    return 0


def reassemble(pkts, linktype, src, dst, dport, sport):
    segs = []
    for ts, pkt in pkts:
        parsed = parse_packet(pkt, linktype)
        if not parsed:
            continue
        s, d, proto, sp, dp, payload, flags, win, seq = parsed
        if proto != 6 or not payload:
            continue
        if s != src or d != dst:
            continue
        if dport and dp != dport:
            continue
        if sport and sp != sport:
            continue
        segs.append((ts, seq, payload))
    segs.sort(key=lambda x: x[1])
    stream = bytearray()
    prev_end = None
    gaps = 0
    for _ts, seq, payload in segs:
        if prev_end is None:
            stream.extend(payload)
        elif seq > prev_end:
            gaps += 1
            stream.extend(b'\x00' * (seq - prev_end))
            stream.extend(payload)
        elif seq < prev_end:
            stream.extend(payload[prev_end - seq:])
        else:
            stream.extend(payload)
        prev_end = seq + len(payload)
    return bytes(stream), segs, gaps


def cmd_frames(args):
    pkts, linktype, _snaplen, _ver = read_pcap(args.path)
    stream, segs, gaps = reassemble(pkts, linktype, args.src, args.dst, args.dport, args.sport)
    sync = bytes.fromhex(args.sync)
    print('file        : %s' % args.path)
    print('direction   : %s -> %s%s' % (args.src, args.dst, (':%d' % args.dport) if args.dport else ''))
    print('data segs   : %d' % len(segs))
    print('stream bytes: %d' % len(stream))
    print('seq gaps    : %d' % gaps)
    if not stream:
        print('no data for this direction')
        return 1

    pos = stream.find(sync)
    if pos < 0:
        print('sync word %s not found' % args.sync)
        return 1

    def read_len(off):
        raw = stream[off:off + args.len_size]
        if len(raw) < args.len_size:
            return None
        return int.from_bytes(raw, 'big' if args.len_endian == 'big' else 'little')

    frames = []
    cur = pos
    while True:
        ln = read_len(cur + args.len_offset)
        if ln is None:
            frames.append((cur, None, 'EOF'))
            break
        total = ln + args.len_extra
        end = cur + total
        frames.append((cur, total, 'ok' if end <= len(stream) else 'truncated'))
        if end > len(stream):
            break
        if stream[end:end + len(sync)] != sync:
            nxt = stream.find(sync, end)
            frames.append((end, None, 'BROKEN next_sync=%s delta=%s'
                           % (nxt, (nxt - end) if nxt >= 0 else -1)))
            break
        cur = end
        if args.max_frames and len(frames) >= args.max_frames:
            break

    print('\nframes walked: %d' % len(frames))
    head_n = min(args.head, len(frames))
    tail_n = min(args.tail, max(0, len(frames) - head_n))
    for i in range(head_n):
        off, total, state = frames[i]
        print('  #%-3d off=%-10d total=%-10s %s' % (i + 1, off, total, state))
    omitted = len(frames) - head_n - tail_n
    if omitted > 0:
        print('  ... (%d frames omitted)' % omitted)
    for i in range(len(frames) - tail_n, len(frames)):
        off, total, state = frames[i]
        print('  #%-3d off=%-10d total=%-10s %s' % (i + 1, off, total, state))

    last = frames[-1]
    if last[1] and last[2] == 'truncated':
        got = len(stream) - last[0]
        print('\nLAST FRAME INCOMPLETE: declared=%d received=%d missing=%d'
              % (last[1], got, last[1] - got))
    else:
        print('\nstream ends at a frame boundary (or BROKEN reported above)')
    return 0


def main():
    ap = argparse.ArgumentParser(description='pcap triage (stdlib only)')
    sub = ap.add_subparsers(dest='cmd')

    s1 = sub.add_parser('summary', help='conversation / retrans / window summary')
    s1.add_argument('path')
    s1.add_argument('--top', type=int, default=10)
    s1.set_defaults(func=cmd_summary)

    s2 = sub.add_parser('frames', help='reassemble one direction and walk the frame chain')
    s2.add_argument('path')
    s2.add_argument('--src', required=True)
    s2.add_argument('--dst', required=True)
    s2.add_argument('--dport', type=int, default=0)
    s2.add_argument('--sport', type=int, default=0)
    s2.add_argument('--sync', default='3a4f3a40', help='sync word in hex (default 3a4f3a40)')
    s2.add_argument('--len-offset', type=int, default=4, help='offset of length field from frame start')
    s2.add_argument('--len-size', type=int, default=3, choices=[1, 2, 3, 4])
    s2.add_argument('--len-extra', type=int, default=4, help='frame total = len + this (default 4)')
    s2.add_argument('--len-endian', choices=['big', 'little'], default='big')
    s2.add_argument('--head', type=int, default=6)
    s2.add_argument('--tail', type=int, default=6)
    s2.add_argument('--max-frames', type=int, default=0)
    s2.set_defaults(func=cmd_frames)

    args = ap.parse_args()
    if not getattr(args, 'cmd', None):
        ap.print_help()
        return 1
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
