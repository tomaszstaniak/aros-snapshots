#!/usr/bin/env python3
"""Adds a large set of files to an overlay: more than 2 GiB in thousands of
files, with contents that repeat, as in a real distribution.

    make-overlay.py OVERLAY LIST [--release 2] [--mib 2700]

LIST gets "crc32 path" of every file, for the check on AROS. The files are the
same on every run. --release 2 is the next release of the same distribution:
some files changed, some gone, some new, most as they were.
"""
import argparse, os, random, zlib
from pathlib import Path

# (drawer, share of the bytes, number of files)
DRAWERS = [('Games', .36, 5200), ('Extras/Emulators', .24, 2600), ('Extras/Media', .26, 900), ('Extras/Tools', .03, 1800),
           ('Demos/Scene', .08, 700), ('Documents', .03, 1300)]
# The user's own post-install script: Latin-1, no line end after its last line.
POST = 'Echo "Préparé: my own step"\nEcho >"${INSTALLEDSYS}my-own-step" "ran"'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('overlay', type=Path); ap.add_argument('list', type=Path)
    ap.add_argument('--release', type=int, default=1); ap.add_argument('--mib', type=int, default=2700)
    a = ap.parse_args()
    r = random.Random(1)
    block = r.randbytes(16 << 20)
    lines, total = [], 0

    def write(name, data):
        nonlocal total
        p = a.overlay / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        lines.append(f'{zlib.crc32(data):08x} {name}')
        total += len(data)

    for drawer, share, count in DRAWERS:
        weights = [r.paretovariate(1.1) for _ in range(count)]
        scale = a.mib * (1 << 20) * share / sum(weights)
        same = r.randbytes(700)
        for i, w in enumerate(weights):
            name = f'{drawer}/Title {i // 40:03d}/data/file{i:05d}.dat'
            size = min(int(w * scale), 300 << 20)
            at = r.randrange(1 << 20)
            if i % 9 == 0:
                data = same                                    # the same content many times
            else:
                data = (str(i).encode() + block[at:at + min(size, 8 << 20)] * (size // (8 << 20) + 1))[:max(size, 8)]
            if a.release == 2:
                if i % 400 == 7:
                    continue                                   # gone
                if drawer == 'Extras/Tools' and i % 100 == 3:
                    data = b'changed in release 2\n' + data[:5000]
            write(name, data)
    if a.release == 2:
        for i in range(30):
            write(f'Games/New Title/file{i:02d}.dat', block[i * 1000:i * 1000 + 90000])
        write('Extras/Emulators/New/readme', b'new in release 2\n')
    post = a.overlay / 'Tools/InstallAROS-Post-Install'
    post.parent.mkdir(parents=True, exist_ok=True)
    post.write_bytes(POST.encode('latin-1'))
    a.list.write_text('\n'.join(lines) + '\n')
    print(f'{len(lines)} files, {total >> 20} MiB')


if __name__ == '__main__':
    main()
