"""ISOREMOVE: files and drawers of the snapshot a distribution leaves out.

An optional file ISOREMOVE beside distribution.toml. One path a line, relative
to the system's top drawer (Demos, Demos.info, Prefs/Presets/Icons/Mason);
empty lines and lines beginning with # are skipped; a drawer goes with
everything in it. The snapshot's files are removed before the overlay is
copied, so the overlay can bring any of them back in a version of its own.

The lines are names, never commands: no patterns, no variables, no Shell.
Nothing outside the system's tree is touched, whatever a line says and
wherever a link in the tree leads.
"""
import os, shutil, stat
from pathlib import Path

import file_names

NAME = 'ISOREMOVE'
# What the boot ISO starts with, and the commands the installation's scripts
# use. Without them there is no distribution, unless the overlay has its own.
NEEDED = ['AROS.boot', 'efi.img', 'boot/grub/i386-pc/eltorito.img', 'boot/pc/bootstrap.xz', 'boot/pc/kernel.xz',
          'boot/aros-base.pkg.xz', 'boot/aros-fs.pkg.xz', 'S/Startup-Sequence', 'Tools/InstallAROS'] + [
          f'C/{n}' for n in ('Copy', 'Delete', 'Echo', 'Else', 'EndIf', 'Execute', 'FailAt', 'If', 'Lab', 'List', 'MakeDir',
                             'Partition', 'Protect', 'Rename', 'RequestChoice', 'Run', 'Search', 'Set', 'Skip', 'Stack',
                             'Type', 'Unset')]
# InstallAROS stops with a question for each of these that is not there.
INSTALLER_DRAWERS = ['boot', 'C', 'Classes', 'Devs', 'Fonts', 'L', 'Libs', 'Locale', 'Prefs', 'Rexxc', 'S', 'Storage',
                     'System', 'Tools', 'Utilities', 'WBStartup', 'Demos', 'Extras']
# Of those, the ones a running system does without: Startup-Sequence looks
# whether Demos, Extras and Rexxc are there, and nothing reads Storage. The
# others get an assign or a place in the path at every start.
OPTIONAL_DRAWERS = ['Rexxc', 'Storage', 'Demos', 'Extras']
INSTALLER, PROGRAM = 'Tools/InstallAROS', 'Tools/InstallAROS-Program'


def find_list(base):
    """The project's ISOREMOVE, or None. Another spelling of the name would be
    left unread without a word."""
    found = [n for n in os.listdir(base) if n.lower() == NAME.lower()]
    if NAME in found:
        return Path(base) / NAME
    if found:
        file_names.stop('the list of files to leave out has another name:', [(found[0], f'call it {NAME}')])
    return None


def read_list(path, charset):
    """[(line number, path)] of the list at PATH. A line that cannot be meant
    as a path inside the system stops the build."""
    wanted, problems = [], []
    for number, line in enumerate(Path(path).read_bytes().split(b'\n'), 1):
        if number == 1 and line.startswith(b'\xef\xbb\xbf'):
            line = line[3:]
        line = line.strip(b' \t\r')
        if not line or line.startswith(b'#'):
            continue
        name, why = os.fsdecode(line), None
        if charset is not None:
            converted, why = file_names.convert(name, charset)
            name = converted if why is None else name
        while name.startswith('./'):
            name = name[2:]
        name = name.rstrip('/') if name.strip('/') else name
        parts = name.split('/')
        if why:
            pass
        elif any(c < 32 or c == 127 for c in line):
            why = 'the line has a control character'
        elif name.startswith('/') or ':' in name:
            why = "the path must be relative to the system's top drawer, such as Demos or Tools/QuickPart"
        elif '..' in parts or '.' in parts or '' in parts:
            why = 'the path must not contain "..", "." or an empty part'
        elif file_names.reserved(name):
            why = "the name is kept for apkg's own files"
        if why:
            problems.append((f'line {number}: {os.fsdecode(line)}', why))
        else:
            wanted.append((number, name))
    if problems:
        file_names.stop(f'{NAME} has lines that cannot be used; nothing was removed or built:', problems)
    return wanted


def entry(drawer, part):
    """The name PART has in DRAWER: as written, or as AROS compares names."""
    try:
        have = os.listdir(drawer)
    except (FileNotFoundError, NotADirectoryError):
        return None, None
    if part in have:
        return part, None
    same = [n for n in have if file_names.fold(n) == file_names.fold(part)]
    if len(same) > 1:
        return None, f'the snapshot has {" and ".join(sorted(same))}; write the one you mean'
    return (same[0], None) if same else (None, None)


def locate(tree, name):
    """Where NAME is in TREE, as a path relative to it; None when it is not
    there. No link on the way is followed."""
    where, parts = Path(tree), name.split('/')
    found = []
    for i, part in enumerate(parts):
        have, why = entry(where, part)
        if why or have is None:
            return None, why
        where = where / have
        found.append(have)
        if i + 1 < len(parts) and where.is_symlink():
            return None, f'{"/".join(found)} is a link; nothing is removed through it'
    return '/'.join(found), None


def measure(path):
    """(files, drawers, bytes) at PATH; a link counts as a file."""
    info = os.lstat(path)
    if not stat.S_ISDIR(info.st_mode):
        return 1, 0, info.st_size
    files, drawers, size = 0, 1, 0
    for where, dirs, names in os.walk(path):
        for n in dirs + names:
            info = os.lstat(os.path.join(where, n))
            if stat.S_ISDIR(info.st_mode):
                drawers += 1
            else:
                files, size = files + 1, size + info.st_size
    return files, drawers, size


def remove(tree, wanted):
    """Removes the paths of WANTED from TREE. Returns what was removed
    ([{path, files, drawers, bytes}]) and what the user should know."""
    tree = Path(tree).resolve()
    plan, problems = [], []
    for number, name in wanted:
        found, why = locate(tree, name)
        if why:
            problems.append((f'line {number}: {name}', why))
        plan.append((number, name, found))
    if problems:
        file_names.stop(f'{NAME} has paths that cannot be removed; nothing was removed or built:', problems)
    gone, notes = [], []
    for number, name, found in plan:
        shown = file_names.show(name)
        if found is None:
            hint = ' (a line is a name, not a pattern)' if any(c in name for c in '*?#[') else ''
            notes.append(f'line {number}: {shown} is not in the snapshot{hint}')
            continue
        path = tree / found
        if not os.path.lexists(path):
            continue                       # it went with a drawer above
        files, drawers, size = measure(path)
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)            # does not follow links
        else:
            path.unlink()
        gone.append({'path': found, 'files': files, 'drawers': drawers, 'bytes': size})
    for item in gone:
        icon = item['path'] + '.info'
        if item['drawers'] and os.path.lexists(tree / icon):
            notes.append(f'{file_names.show(icon)} stays without its drawer; add it to {NAME} if you do not want it')
    return gone, notes


def size_text(size):
    return f'{size / (1 << 20):.1f} MiB' if size >= 1 << 20 else f'{size / 1024:.1f} KiB'


def report(gone, notes):
    for item in gone:
        print(f"{file_names.show(item['path'])}: {item['files']} files, {item['drawers']} drawers, {size_text(item['bytes'])}")
    print(f"{NAME}: {len(gone)} paths removed, {sum(i['files'] for i in gone)} files, {sum(i['drawers'] for i in gone)} drawers, "
          f"{size_text(sum(i['bytes'] for i in gone))}")
    for note in notes:
        print(f'warning: {NAME}: {note}')


def finish_tree(tree, before):
    """After the overlay: refuses a system that cannot start or be installed,
    and keeps an empty drawer where InstallAROS expects one. BEFORE holds the
    snapshot's files. Returns the drawers that are empty now."""
    missing = [n for n in NEEDED if n in before and not (tree / n).exists()]
    if missing:
        file_names.stop(f'{NAME} removes files this ISO cannot start or be installed without, and the overlay does not '
                        'bring its own:', [(n, 'needed') for n in missing])
    tops = {n.split('/')[0] for n in before if '/' in n}
    kept = []
    for n in INSTALLER_DRAWERS:
        if n in tops and not (tree / n).exists():
            (tree / n).mkdir()
        if n in tops and (tree / n).is_dir() and not any((tree / n).iterdir()):
            kept.append(n)
    return kept


def project_icon(data, tool, tool_types):
    """An icon (the format of AmigaOS) with its pictures, starting TOOL with the file
    it belongs to instead of the file itself. None for any other icon."""
    if len(data) < 78 or data[:4] != b'\xe3\x10\x00\x01':
        return None
    long = lambda at: int.from_bytes(data[at:at + 4], 'big')
    at = 78 + (56 if long(0x42) else 0)
    for picture in (long(0x16), long(0x1a)):
        if picture:
            width, height, depth = (int.from_bytes(data[at + n:at + n + 2], 'big') for n in (4, 6, 8))
            at += 20 + ((width + 15) // 16 * 2 * height * depth if long(at + 10) else 0)
    if long(0x32):
        at += 4 + long(at)
    if long(0x36):
        count = long(at) // 4 - 1
        at += 4
        for _ in range(count):
            at += 4 + long(at)
    if long(0x46) or long(0x42) or at > len(data):
        return None                     # a drawer's icon, or one cut short
    text = lambda s: (len(s) + 1).to_bytes(4, 'big') + s.encode('latin-1') + b'\0'
    head = bytearray(data[:78])
    head[0x30] = 4                      # WBPROJECT
    head[0x32:0x3a] = (1).to_bytes(4, 'big') * 2
    end = 78
    pictures = [p for p in (long(0x16), long(0x1a)) if p]
    for _ in pictures:
        width, height, depth = (int.from_bytes(data[end + n:end + n + 2], 'big') for n in (4, 6, 8))
        end += 20 + ((width + 15) // 16 * 2 * height * depth if long(end + 10) else 0)
    return (bytes(head) + data[78:end] + text(tool) + ((len(tool_types) + 1) * 4).to_bytes(4, 'big')
            + b''.join(text(t) for t in tool_types) + data[at:])


def start_script(drawers):
    lines = ['; Starts InstallAROS (InstallAROS-Program in this drawer). It asks a question',
             '; for every drawer it wants to copy and does not find; those this',
             '; distribution does without are there, empty, while it runs.', 'FailAt 21', 'Stack 65536',
             'If NOT EXISTS InstallAROS-Program', '  CD SYS:Tools', 'EndIf']
    for n in drawers:
        lines += [f'If NOT EXISTS "/{n}"', f'  MakeDir >NIL: "/{n}"', f'  Echo >"T:InstallAROS-{n}" "made"', 'EndIf']
    lines += ['InstallAROS-Program']
    for n in drawers:
        lines += [f'If EXISTS "T:InstallAROS-{n}"', f'  Delete >NIL: "/{n}" "T:InstallAROS-{n}" QUIET', 'EndIf']
    return '\n'.join(lines) + '\n'


def only_for_the_installer(tree, kept):
    """Which of the drawers KEPT for InstallAROS an installed system does
    without, and what to say about the others. Such a system can be installed
    from as well: there a script under InstallAROS's name and icon makes the
    drawers for as long as InstallAROS runs."""
    drawers = [n for n in kept if n in OPTIONAL_DRAWERS]
    notes = [f'{n} also stays on the installed system, empty: the start of AROS uses it' for n in kept if n not in drawers]
    for n in [n for n in drawers if (tree / f'{n}.info').exists()]:
        drawers.remove(n)
        notes.append(f'{n} also stays on the installed system, empty, because {n}.info is there; list {n}.info too')
    if not drawers:
        return [], notes
    icon = tree / f'{INSTALLER}.info'
    new = project_icon(icon.read_bytes(), 'C:IconX', ['WINDOW=NIL:', 'STACK=65536']) if icon.is_file() else None
    if new is None or not (tree / 'C/IconX').is_file() or not (tree / INSTALLER).is_file():
        return [], notes + [f"{', '.join(drawers)} also stay on the installed system, empty: InstallAROS could not be started "
                            f'from there without them ({INSTALLER}.info cannot be made to start a script)']
    (tree / INSTALLER).rename(tree / PROGRAM)
    (tree / INSTALLER).write_text(start_script(drawers))
    os.chmod(tree / INSTALLER, 0o755)
    icon.unlink()
    icon.write_bytes(new)
    return drawers, notes + [f"{', '.join(drawers)}: empty on the boot ISO only; the installed system has none"]


def leave_out(drawers, volume):
    """Lines that delete each drawer from VOLUME if it is empty: without ALL,
    Delete refuses one that holds anything."""
    lines = []
    for n in drawers:
        lines += [f'If EXISTS "{volume}{n}"', f'  Delete >NIL: "{volume}{n}" QUIET', 'EndIf']
    return '\n'.join(lines)


def after_the_installer(drawers):
    """For the end of the post-install script: the computer may be started anew
    before start_script goes on."""
    lines = []
    for n in drawers:
        lines += [f'If EXISTS "T:InstallAROS-{n}"', f'  Delete >NIL: "SYS:{n}" "T:InstallAROS-{n}" QUIET', 'EndIf']
    return ('\n'.join(lines) + '\n').encode() if lines else b''
