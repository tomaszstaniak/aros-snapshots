"""Divides a distribution's system files between apkg packages.

One apkg package holds at most 2 GiB. A system within LIMIT stays one
package, aros-base. A larger one is divided by drawers, without anything
to set: aros-base keeps the system, and a large drawer such as Games or
Extras/Emulators becomes a package of its own, aros-base-games or
aros-base-extras-emulators. aros-base needs every one of them, so installing
or updating it brings them all in one transaction.

The division is kept from release to release. It is read from the channel's
newest packages: a file stays in the package that had it, a new file joins
the package of the drawer it is in, and files move only out of a package
that has outgrown LIMIT. A package whose files did not change is not made
again: the new release names the one that is there, and an installed system
does not fetch it.

In this program a path is Python's str of it (os.fsdecode), which keeps any
byte, relative to SYS:.
"""
import os, re, unicodedata
import file_names

BASE = 'aros-base'
# The format's own bound, and the bounds this division keeps. LIMIT leaves
# room below the bound for the archive's own records and for a drawer to
# grow; a new package starts at PART at most, so that it can grow as well.
PACKAGE_MAX = 2147483647
LIMIT = int(os.environ.get('AROS_KIT_PACKAGE_LIMIT', 1536 << 20))    # smaller in tests
PART = LIMIT * 2 // 3
# A drawer becomes a package of its own from this size on; twice that, and
# so on, when there would be too many packages.
OWN = max(1, LIMIT // 16)
# aros-base names every package it needs; apkg reads 16 names, one is apkg.
PARTS = 14
# apkg reads one record of at most 16 MiB: the list of everything installed
# in the system, the plan of an update, and the list of a channel.
RECORD_MAX = 16 << 20
# The drawers of AROS itself. They leave aros-base only if it is too large
# without the others.
SYSTEM = {b'boot', b'c', b'classes', b'devs', b'fonts', b'l', b'libs', b'locale', b'prefs', b'rexxc', b's',
          b'storage', b'system', b'tools', b'utilities', b'wbstartup', b'aros.boot'}


class TooLarge(Exception):
    pass


def record_bytes(names):
    """How long the list of these files is in a package's description."""
    return sum(235 + len(os.fsencode(n)) for n in names)


def slug(path):
    """aros-base-extras-games for Extras/Games: small letters and digits."""
    b = os.fsencode(path)
    text = b.decode('utf-8') if file_names.is_utf8(path) else b.decode('latin-1')
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    return re.sub('[^a-z0-9]+', '-', text).strip('-')[:40].strip('-') or 'files'


def part_name(path, taken):
    name = first = f'{BASE}-{slug(path)}'
    n = 2
    while name in taken:
        name, n = f'{first}-{n}', n + 1
    return name


class Drawer:
    """A drawer with the files of one package below it."""
    def __init__(self, path):
        self.path, self.size, self.files, self.drawers = path, 0, [], {}

    def add(self, name, size):
        d, d.size = self, self.size + size
        parts = name.split('/')
        for i, p in enumerate(parts[:-1]):
            key = file_names.fold(p)
            if key not in d.drawers:
                d.drawers[key] = Drawer('/'.join(parts[:i + 1]))
            d = d.drawers[key]
            d.size += size
        d.files.append((name, size))

    def names(self):
        for n, _ in self.files:
            yield n
        for d in self.drawers.values():
            yield from d.names()


def tree_of(names, sizes):
    top = Drawer('')
    for n in names:
        top.add(n, sizes[n])
    return top


def divide(drawer, taken, out, own):
    """Packages of at most PART for everything in DRAWER, into OUT."""
    name = part_name(drawer.path, taken)
    taken.add(name)
    if drawer.size <= PART:
        out[name] = list(drawer.names())
        return
    rest = []                         # (names, size), each at most PART
    for _, d in sorted(drawer.drawers.items()):
        if d.size > PART or d.size >= own:
            divide(d, taken, out, own)
        else:
            rest.append((list(d.names()), d.size))
    rest += [([n], size) for n, size in sorted(drawer.files, key=lambda f: file_names.fold(f[0]))]
    now, used, n = [], 0, name
    for names, size in rest:
        if now and used + size > PART:
            out[n], now, used = now, [], 0
            n = part_name(drawer.path, taken)
            taken.add(n)
        now, used = now + names, used + size
    if now:
        out[n] = now
    else:
        taken.discard(n)


def candidates(top, known, own):
    """Drawers that may leave a package that is too large, best first: whole
    new ones before ones a system already has, AROS's own last, then the
    largest."""
    found = []

    def look(d):
        for child in d.drawers.values():
            system = file_names.fold(child.path.split('/')[0]) in SYSTEM
            if child.size >= own and not (system and '/' not in child.path and child.size > PART):
                old = any(file_names.fold(n) in known for n in child.names())
                found.append((system, old, -min(child.size, PART), child.path.count('/'), file_names.fold(child.path), child))
            if child.size > PART:
                look(child)
    look(top)
    return [f[-1] for f in sorted(found, key=lambda f: f[:-1])]


def drawers_of(name):
    while '/' in name:
        name = name.rsplit('/', 1)[0]
        yield file_names.fold(name)


def assign(sizes, previous=None):
    """{package: [names]} for the files SIZES ({name: bytes}); PREVIOUS is
    the same of the release before ({} or None: a first release). Raises
    TooLarge with what a person has to know."""
    own = OWN
    while True:
        parts = attempt(sizes, previous, own)
        if len(parts) - 1 <= PARTS:
            return parts
        if own >= PART:
            raise TooLarge(f'the system has {sum(sizes.values())} bytes in {len(sizes)} files and would need '
                           f'{len(parts) - 1} packages beside {BASE}; apkg allows {PARTS}')
        own = min(own * 2, PART)


def attempt(sizes, previous, own):
    for n, size in sizes.items():
        if size > LIMIT:
            raise TooLarge(f'{file_names.show(n)} is {size} bytes; one file of the system can be at most {LIMIT} bytes, '
                           'because apkg packages have a size limit of 2 GiB')
    previous = previous or {}
    parts = {BASE: []}
    parts.update({p: [] for p in previous})
    known = {file_names.fold(n): p for p, names in previous.items() for n in names}
    # Whose a drawer is: the package with most of the files below it.
    count = {}
    for key, p in known.items():
        for d in drawers_of(os.fsdecode(key)):
            count.setdefault(d, {}).setdefault(p, 0)
            count[d][p] += 1
    owner = {d: min(c, key=lambda p: (-c[p], p)) for d, c in count.items()}
    for n in sizes:
        p = known.get(file_names.fold(n))
        if p is None:
            p = next((owner[d] for d in drawers_of(n) if d in owner), BASE)
        parts[p].append(n)

    total = sum(sizes.values())
    divided = total > LIMIT or len(parts) > 1
    taken = set(parts)
    if divided:
        # Large drawers that are not AROS's and that no release had yet.
        top = tree_of(parts[BASE], sizes)
        first = not known
        for key, d in sorted(top.drawers.items()):
            new = first or not any(file_names.fold(n) in known for n in d.names())
            if key not in SYSTEM and d.size >= own and new:
                gone = set(d.names())
                parts[BASE] = [n for n in parts[BASE] if n not in gone]
                divide(d, taken, parts, own)
    for p in sorted(parts):          # what leaves one is at most PART each
        while sum(sizes[n] for n in parts[p]) > LIMIT:
            top = tree_of(parts[p], sizes)
            best = candidates(top, known, own)
            if best:
                gone = set(best[0].names())
                divide(best[0], taken, parts, own)
                parts[p] = [n for n in parts[p] if n not in gone]
                continue
            # Only small drawers and files: they go by name, new ones first,
            # until the rest fits.
            order = sorted(parts[p], key=lambda n: (file_names.fold(n) in known, file_names.fold(n)))
            left, went, gone = sum(sizes[n] for n in parts[p]), 0, []
            for n in order:
                if left <= PART or (gone and went + sizes[n] > PART):
                    break
                gone.append(n)
                left, went = left - sizes[n], went + sizes[n]
            where = os.path.commonpath([os.fsencode(n) for n in gone])
            name = part_name(os.fsdecode(where) if where and len(gone) > 1 else p.removeprefix(BASE).strip('-') or 'more', taken)
            taken.add(name)
            parts[name], gone = gone, set(gone)
            parts[p] = [n for n in parts[p] if n not in gone]
    return {p: sorted(names, key=os.fsencode) for p, names in parts.items()}


def moved(parts, previous):
    """How many files of PREVIOUS are now in another package."""
    known = {file_names.fold(n): p for p, names in previous.items() for n in names}
    return sum(1 for p, names in parts.items() for n in names if known.get(file_names.fold(n), p) != p)


def check_lists(names):
    """What to say about the length of the system's file list: (error or
    None, warning or None)."""
    size = record_bytes(names)
    if size > RECORD_MAX - (512 << 10):
        return (f'the system has {len(names)} files, and their list would be about {size >> 20} MiB; apkg reads a list of '
                f'at most {RECORD_MAX >> 20} MiB, which is about {len(names) * (RECORD_MAX - (512 << 10)) // size} files '
                'with names as long as these. Put a drawer of many small files into an archive, or offer it as a package '
                'of your repository'), None
    plan = size + sum(3 + len(os.fsencode(n)) for n in names)
    if plan > RECORD_MAX - (512 << 10):
        return None, (f'the system has {len(names)} files, close to the most apkg can update at once '
                      f'(a list of {RECORD_MAX >> 20} MiB): a release that changes nearly all of them could not be '
                      'installed as an update')
    return None, None
