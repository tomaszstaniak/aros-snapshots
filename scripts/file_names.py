"""File names of a distribution: from the overlay to the names on AROS.

A name on AROS is bytes. Most systems show them as ISO-8859-1, some users'
as another 8-bit character set; nothing on a disk says which. The kit never
guesses one and never changes a name on its own:

- without `overlay_charset` in distribution.toml an overlay's names are
  written with the bytes they have;
- with it, the overlay's names are UTF-8 text and are written in that
  character set. A name it cannot express is refused.

In this program a name is Python's str of it (os.fsdecode), which keeps any
byte. The rules a package's names must keep are the apkg engine's; what is
here is what the engine does not see: the whole merged tree, the boot medium
and the scripts of the installation.
"""
import codecs, os, shutil, sys, unicodedata
from pathlib import Path

# The 8-bit character sets AROS and Amiga users have. A charset outside the
# list would put control codes into names (Windows code pages) or could not
# hold ASCII.
CHARSETS = tuple(f'iso-8859-{n}' for n in (1, 2, 3, 4, 5, 7, 9, 10, 13, 14, 15, 16))
# SFS, the file system the installer puts on the disk, keeps 100 bytes of a
# name and cuts the rest without an error.
NAME_MAX = 100


def raw(name):
    return os.fsencode(name)


def is_utf8(name):
    try:
        raw(name).decode('utf-8')
        return True
    except UnicodeDecodeError:
        return False


def show(name):
    """A name for a message: as text, with its bytes when it has any that
    are not printable ASCII."""
    b = raw(name)
    if all(32 <= c < 127 for c in b):
        return name
    escaped = ''.join(chr(c) if 32 <= c < 127 and c != 92 else f'\\x{c:02x}' for c in b)
    if is_utf8(name) and all(unicodedata.category(c)[0] != 'C' for c in name):
        return f'{name} ({escaped})'
    return escaped


def others(names):
    return [n for n in names if not raw(n).isascii()]


def fold(name):
    """The name as AROS's file systems compare it: A-Z and the capitals
    0xC0-0xDE (not 0xD7) of ISO-8859-1 as small letters."""
    return bytes(c + 32 if 65 <= c <= 90 or (0xC0 <= c <= 0xDE and c != 0xD7) else c for c in raw(name))


def walk(top):
    """Every file and drawer below top, as paths relative to it."""
    found = []
    base = raw(str(top))
    for where, dirs, files in os.walk(base, followlinks=True):   # as copytree does
        for n in dirs + files:
            found.append(os.fsdecode(os.path.join(where, n)[len(base) + 1:]))
    return sorted(found, key=raw)


def collisions(names):
    """Pairs of different names that are one name on AROS."""
    seen, pairs = {}, []
    for n in names:
        first = seen.setdefault(fold(n), n)
        if first != n:
            pairs.append((first, n))
    return pairs


def reserved(name):
    """Names apkg keeps for itself in a root, and the kit's own drawer."""
    parts = [p.lower() for p in name.split('/')]
    return parts[0] in ('db', '.pkg') or any(p.startswith(('.apkg', '.pkgold')) for p in parts) \
        or parts[:2] == ['system', 'apkg']


def convert(name, charset):
    """NAME, UTF-8 text, in CHARSET; or the reason it cannot be."""
    if not is_utf8(name):
        return None, f'the name is not UTF-8; with overlay_charset = "{charset}" every name in the overlay must be'
    text = raw(name).decode('utf-8')
    try:
        return os.fsdecode(text.encode(charset)), None
    except UnicodeEncodeError as e:
        why = f'{text[e.start]!r} (U+{ord(text[e.start]):04X}) is not in {charset}'
        if unicodedata.normalize('NFC', text) != text:
            why += '. The name is decomposed (a letter and its accent apart, as some Mac tools write it); rename it with composed letters'
        return None, why


def holds_bytes(drawer):
    """Whether the volume DRAWER is on keeps a name that is not UTF-8."""
    probe = os.path.join(raw(str(drawer)), b'.name-\xe9-%d' % os.getpid())
    try:
        os.close(os.open(probe, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except OSError:
        return False
    try:
        return os.path.basename(probe) in os.listdir(raw(str(drawer)))
    finally:
        os.unlink(probe)


def stop(what, problems):
    more = f'\n  and {len(problems) - 20} more' if len(problems) > 20 else ''
    sys.exit(f'{what}\n' + '\n'.join(f'  {show(n)}: {why}' for n, why in problems[:20]) + more)


def prepare_overlay(overlay, charset, staged, script_unsafe):
    """A copy of OVERLAY in STAGED with the names AROS will have. Everything
    wrong with a name is said here, before anything is downloaded. Returns
    the staged names."""
    if charset is not None and charset not in CHARSETS:
        sys.exit(f'overlay_charset: {charset!r} is not one of {", ".join(CHARSETS)}')
    source = walk(overlay)
    final, problems = {}, []
    for n in source:
        name, why = (n, None) if charset is None else convert(n, charset)
        if name is None:
            problems.append((n, why))
            continue
        final[n] = name
        last = raw(name).rsplit(b'/', 1)[-1]
        if len(last) > NAME_MAX:
            problems.append((n, f'the name is {len(last)} bytes long on AROS; at most {NAME_MAX} fit'))
        if reserved(name):
            problems.append((n, "the name is kept for apkg's own files"))
        if last.lower() == b'.ameta':
            problems.append((n, 'the system package carries no Amiga metadata; leave .ameta files out of the overlay'))
        if script_unsafe(name):
            problems.append((n, 'a name with {, }, ", ` or * at the top of SYS: cannot be copied by the '
                                "installed system's scripts"))
    for a, b in collisions(final.values()):
        problems.append((b, f'the same name on AROS as {show(a)}'))
    if problems:
        stop('the overlay has names that cannot be used; nothing was downloaded or built:', problems)
    beyond = [n for n in final.values() if not raw(n).isascii()]
    if any(not is_utf8(n) for n in beyond) and not holds_bytes(staged.parent):
        first = next(n for n in beyond if not is_utf8(n))
        sys.exit(f'{show(first)}: this machine\'s disk keeps names in UTF-8 only (as every Mac does) and cannot hold '
                 'the names of this distribution while it is built. Build it on Linux; nothing was downloaded or built.')
    shutil.copytree(overlay, staged) if charset is None else copy_renamed(overlay, staged, final)
    return walk(staged)


def copy_renamed(overlay, staged, final):
    staged.mkdir()
    shutil.copystat(overlay, staged)
    for n, name in final.items():          # sorted: a drawer before what is in it
        src, dst = overlay / n, staged / name
        if src.is_dir():
            dst.mkdir()
        else:
            shutil.copy2(src, dst)
    for n, name in reversed(list(final.items())):
        if (overlay / n).is_dir():
            shutil.copystat(overlay / n, staged / name)


def check_tree(tree, overlay_names):
    """The merged system before it is packed: every name of the snapshot,
    the overlay and the kit together. Two names of the snapshot alone are not
    looked at: its boot medium has efi/BOOT and efi/boot, which stay on the
    medium, and apkg checks the rest when it packs them."""
    names = walk(tree)
    ours = set(overlay_names)
    problems = [(b if b in ours else a, f'the same name on AROS as {show(a if b in ours else b)}'
                 + (' of the snapshot' if (a in ours) != (b in ours) else '')) for a, b in collisions(names) if a in ours or b in ours]
    if problems:
        stop('the finished system would have names AROS cannot tell apart:', problems)
    return names


def report(names, charset):
    """What the build says about names beyond ASCII, or None."""
    beyond = others(names)
    if not beyond:
        return None
    text = [n for n in beyond if is_utf8(n)]
    say = f'{len(beyond)} names of the overlay are not plain ASCII, the first is {show(beyond[0])}'
    if charset:
        return f'{say}: written in {charset}'
    if text:
        say += (f'. {len(text)} of them are UTF-8 and are written so. AROS shows names in ISO-8859-1 or the '
                "user's own 8-bit set, and a program finds a catalog by the exact bytes of its language's name: "
                'set overlay_charset if that is what these names are for')
    split = [n for n in text if unicodedata.normalize('NFC', raw(n).decode()) != raw(n).decode()]
    if split:
        say += f'. {show(split[0])} has a letter and its accent apart (decomposed); it is written as it is'
    return say
