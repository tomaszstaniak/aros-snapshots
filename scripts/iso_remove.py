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
    snapshot's files. Returns the drawers kept."""
    missing = [n for n in NEEDED if n in before and not (tree / n).exists()]
    if missing:
        file_names.stop(f'{NAME} removes files this ISO cannot start or be installed without, and the overlay does not '
                        'bring its own:', [(n, 'needed') for n in missing])
    tops = {n.split('/')[0] for n in before if '/' in n}
    kept = []
    for n in INSTALLER_DRAWERS:
        if n in tops and not (tree / n).exists():
            (tree / n).mkdir()
            kept.append(n)
    return kept
