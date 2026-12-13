#!/usr/bin/env python3
"""Makes an SD card image for QEMU's raspi3b machine from a built
raspi-aarch64 system: one FAT32 partition at 1 MiB, volume AROS, holding the
whole tree (boot files, firmware and system).

    make-raspi-sd.py <tree> <output.img> [size in MiB, a power of two]

Three things the plain mtools copy gets wrong for AROS:
- a file named AUX (a DOS device name) is refused by mtools: it is copied
  under another name and its directory entry renamed afterwards;
- a directory whose clusters are exactly full has no end marker, and AROS's
  fat-handler then cannot add to it: the root gets a spare, zeroed cluster;
- mtools writes ".." entries that AROS does not accept: rpi_fix_dotdot.py
  repairs them.
Every file is read back and compared at the end.
"""
import filecmp, os, shutil, struct, subprocess, sys, tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
OFFSET = 1048576
RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}


def mtools(*args):
    subprocess.run(list(args), check=True, capture_output=True)


def main():
    tree, out = Path(sys.argv[1]), Path(sys.argv[2])
    needed = sum(p.stat().st_size for p in tree.rglob('*') if p.is_file())
    size = int(sys.argv[3]) * 1024 * 1024 if len(sys.argv) > 3 else 256 * 1024 * 1024
    while size < needed + needed // 4 + 256 * 1024 * 1024:
        size *= 2
    renames = []
    for p in sorted(tree.rglob('*'), key=lambda p: -len(p.parts)):
        if p.name.split('.')[0].upper() in RESERVED:
            if p.name.upper() != 'AUX':
                sys.exit(f'unsupported DOS device name: {p.relative_to(tree)}')
            q = p.with_name('AXUPROBE')
            p.rename(q)
            renames.append((p, q))
    try:
        with out.open('xb') as f:
            f.truncate(size)
            mbr = bytearray(512)
            mbr[446:462] = struct.pack('<B3sB3sII', 0x80, b'\xfe\xff\xff', 0x0c, b'\xfe\xff\xff',
                                       OFFSET // 512, size // 512 - OFFSET // 512)
            mbr[510:512] = b'\x55\xaa'
            f.write(mbr)
        image = f'{out}@@{OFFSET}'
        mtools('mformat', '-F', '-v', 'AROS', '-i', image, '::')
        mtools('mcopy', '-s', '-b', '-m', '-i', image, *map(str, sorted(tree.iterdir())), '::')
    finally:
        for p, q in renames:
            q.rename(p)
    if renames:
        with out.open('r+b') as f:
            data = f.read()
            spots = [i for i in range(OFFSET, len(data) - 32, 32)
                     if data[i:i + 11] == b'AXUPROBE   ' and data[i + 11] != 0x0f]
            if len(spots) != len(renames):
                sys.exit(f'AUX entries found {len(spots)}, expected {len(renames)}')
            for i in spots:
                f.seek(i)
                f.write(b'AUX        ')
            del data
    with tempfile.TemporaryDirectory() as t:
        pad = Path(t) / 'ROOTPAD.TMP'
        pad.write_bytes(b'x')
        mtools('mcopy', '-i', image, str(pad), '::ROOTPAD.TMP')
        mtools('mdel', '-i', image, '::ROOTPAD.TMP')
    subprocess.run([sys.executable, str(here / 'rpi_fix_dotdot.py'), str(out), str(OFFSET)], check=True)
    with tempfile.TemporaryDirectory() as t:
        mtools('mcopy', '-s', '-n', '-m', '-i', image, '::*', t)
        bad = []
        for p in tree.rglob('*'):
            if p.is_file():
                q = Path(t) / p.relative_to(tree)
                if not q.is_file() or not filecmp.cmp(p, q, shallow=False):
                    bad.append(str(p.relative_to(tree)))
        if bad:
            sys.exit(f'{len(bad)} files differ after reading back, first: {bad[:5]}')
    print(f'{out}: {size // 1048576} MiB, {sum(1 for p in tree.rglob("*") if p.is_file())} files, all read back')


if __name__ == '__main__':
    main()
