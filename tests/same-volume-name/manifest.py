#!/usr/bin/env python3
"""Every file, drawer, date and protection of the SFS system volume of a raw
disk image, read on this machine while no guest runs:

    manifest.py DISK > list
"""
import hashlib, struct, sys


class Volume:
    def __init__(self, path):
        self.f = open(path, 'rb')
        head = self.f.read(1 << 24)  # the first partition's place depends on the disk's size
        self.base = next(o for o in range(0, len(head), 512) if head[o:o + 4] == b'SFS\0')
        r = head[self.base:self.base + 512]
        self.size = struct.unpack('>I', r[52:56])[0]
        _, _, self.root, self.extents, _ = struct.unpack('>5I', r[96:116])
        self.pending = self.block(self.root + 2)[:4] == b'TRFA'

    def block(self, n, kind=None):
        self.f.seek(self.base + n * self.size)
        b = self.f.read(self.size)
        if kind and (b[:4] != kind or struct.unpack('>I', b[8:12])[0] != n):
            raise ValueError(f'block {n} is not {kind}')
        return b

    def extent(self, key):
        n = self.extents
        while True:
            b = self.block(n, b'BNDC')
            count, leaf, size = struct.unpack('>HBB', b[12:16])
            hit = None
            for i in range(count):
                e = b[16 + i * size:16 + (i + 1) * size]
                if struct.unpack('>I', e[:4])[0] > key and (leaf or i):
                    break
                hit = e
            if leaf:
                found, after, _, blocks = struct.unpack('>IIIH', hit[:14])
                if found != key:
                    raise ValueError(f'no extent {key}')
                return after, blocks
            n = struct.unpack('>I', hit[4:8])[0]

    def digest(self, first, size):
        h = hashlib.sha256()
        while size > 0:
            after, blocks = self.extent(first)
            self.f.seek(self.base + first * self.size)
            part = self.f.read(min(size, blocks * self.size))
            h.update(part)
            size -= len(part)
            first = after
        return h.hexdigest()

    def entries(self, n, path=''):
        while n:
            b = self.block(n, b'OBJC')
            o = 24
            while o + 27 <= self.size:
                _, _, node, bits, first, size, date, kind = struct.unpack('>HHIIIIIB', b[o:o + 25])
                e = b.index(0, o + 25)
                if e == o + 25 or not node:
                    break
                name = b[o + 25:e].decode('latin-1')
                note = b.index(0, e + 1)
                full = f'{path}/{name}' if path else name
                if kind & 0x80:
                    yield f'{full}/ {bits:x} {date}'
                    yield from self.entries(size, full)
                elif kind & 0x40:
                    yield f'{full} link'
                else:
                    yield f'{full} {bits:x} {date} {size} {self.digest(first, size)}'
                o = note + 1 + (note + 1 & 1)
            n = struct.unpack('>I', b[16:20])[0]

    def files(self):
        b = self.block(self.root, b'OBJC')
        return self.entries(struct.unpack('>I', b[24 + 16:24 + 20])[0])


if __name__ == '__main__':
    volume = Volume(sys.argv[1])
    if volume.pending:
        sys.exit('an unfinished transaction is on the volume')
    print('\n'.join(sorted(volume.files())))
