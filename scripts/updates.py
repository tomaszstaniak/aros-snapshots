"""How systems installed from a distribution get its next release: from the
boot ISO, from a drawer, or over the network; and how they accept a change of
the distribution's own repositories. Also what a release's version may be.

Everything here is made of files on the medium and commands of apkg that the
installed system already has.
"""
import hashlib, json, os, re, shutil, struct
import channel_parts, system_parts

# The distribution's system channel on the boot ISO: the signed list and the
# archives of this release only. It belongs to the medium (MEDIUM_DRAWERS),
# never to an installed system.
DRAWER = 'SystemUpdate'
UPDATE, REPAIR, CHANGES, CONFIRM = ('S/apkg-update-system', 'S/apkg-repair-system', 'S/apkg-approve-changes',
                                    'S/apkg-update-confirm')
WINDOW = 'Tools/UpdateSystem'
APPS_POLICY = 'S/ApplicationsPolicy'
FILES = [UPDATE, REPAIR, CHANGES, CONFIRM, WINDOW, f'{WINDOW}.info', APPS_POLICY]
# With `local_updates` not said, the ISO holds its update unless it would
# grow over this size: larger files do not fit on a FAT32 stick, and DVDs
# hold little more.
ISO_LIMIT = int(os.environ.get('AROS_KIT_ISO_LIMIT', (4 << 30) - (64 << 20)))   # smaller in tests

VERSION = r'[0-9]{1,9}(?:\.[0-9]{1,9}){0,7}(?:-(?:test|preview|rc)[0-9]{1,9})?(?:-r[0-9]{1,9})?'


def suggest_version(text):
    """A version apkg can order that says what TEXT says, or None."""
    m = re.fullmatch(r'\s*v?([0-9]+(?:\.[0-9]+)*)[\s._-]*([A-Za-z]+)?[\s._-]*([0-9]*)\s*', text, re.I)
    if not m:
        return None
    word = (m[2] or '').lower()
    kind = {'': None, 'rc': 'rc', 'candidate': 'rc', 'beta': 'preview', 'b': 'preview', 'preview': 'preview', 'pre': 'preview',
            'alpha': 'test', 'a': 'test', 'test': 'test', 'dev': 'test', 'final': None, 'release': None, 'r': 'r'}.get(word, '')
    if kind == '':
        return None
    found = m[1] + (f'-{kind}{int(m[3] or 1)}' if kind else '')
    return found if re.fullmatch(VERSION, found) else None


def version_problem(version, revision):
    """Why apkg could not order this version of a release, or None."""
    if not isinstance(version, str):
        return f'version: write it in quotes, version = "{version}"'
    if type(revision) is not int or revision < 1:
        return 'revision is a whole number from 1'
    if re.fullmatch(VERSION, version):
        return None
    better = suggest_version(version)
    return (f'version: apkg cannot tell whether "{version}" is newer than another version, so installed systems would never '
            f'be offered it. A version is numbers with dots, such as 2.0 or 2026.12, with -test1, -preview1 or -rc1 after them '
            'for a release before the final one (2.0-rc1 is older than 2.0).'
            + (f' Write version = "{better}"' + (f'; display_version = "{version}" is what people see' if better != version.strip()
                                                 else '') if better else ''))


def version_order(old, new):
    """1 when NEW replaces OLD, 0 when they are the same, -1 when it is older,
    None when apkg gives the two no order. Each is (version, revision)."""
    keys = []
    for version, revision in (old, new):
        if not re.fullmatch(VERSION, version):
            return 0 if old == new else None
        keys.append(channel_parts.version_key({'descriptor': {'body': {'version': version, 'revision': str(revision)}}}))
    a, b = keys
    if a[0] == b[0] and not a[1] and not b[1] and a[2] != b[2]:
        return None                       # 2.0-test2 and 2.0-rc1
    return (b > a) - (b < a)


def release_problem(newest, version, revision):
    """Why a release VERSION cannot follow the channel's NEWEST aros-base
    entry (or None). The same release again is left to the channel, which
    takes only the same bytes."""
    if newest is None:
        return None
    body = newest['descriptor']['body']
    old = (body['version'], int(body['revision']))
    order = version_order(old, (version, revision))
    if order in (0, 1):
        return None
    said = f'{old[0]} revision {old[1]}'
    if order is None:
        return (f'version {version} cannot follow {said}, which your channel already has: apkg gives -test, -preview and -rc '
                'releases of one version no order between them. Keep to one of the three until the final version')
    return (f'version {version} revision {revision} is older than {said}, which your channel already has; installed systems '
            'never go back. Raise version, or for the same version raise revision')


def file_in_archive(path, wanted):
    """The bytes of the file WANTED in a package archive (PKG/1), or None."""
    with open(path, 'rb') as f:
        if f.read(4) != b'PKG\1':
            return None
        f.read(4)
        digest = None
        while head := f.read(4):
            name = f.read(struct.unpack('>I', head)[0] + 1)[:-1].decode()
            size = struct.unpack('>I', f.read(4))[0]
            if name == 'descriptor.json':
                rows = json.loads(f.read(size))['body']['files']
                digest = next((r['sha256'] for r in rows if r.get('path') == wanted and r['type'] == 'file'), None)
                if digest is None:
                    return None
            elif name == f'objects/{digest}':
                data = f.read(size)
                return data if hashlib.sha256(data).hexdigest() == digest else None
            else:
                f.seek(size, 1)
    return None


def archive_of(channel, entry):
    found = channel / 'archives' / f"{entry['archive']['sha256']}.pkg"
    return found if found.is_file() else None


def grants(policy):
    """What a trust policy allows, as a set."""
    body = policy['body']
    found = {(kind, e['id'], k['public_key']) for kind in ('authorities', 'channels') for e in body.get(kind, []) for k in e['keys']}
    return found | {('permission', e['id'], p) for e in body['authorities'] for p in e.get('permissions', [])}


def system_policy(channel, target, needed):
    """The trust policy for the system itself, and whether systems installed
    from the last release have to approve it. An update must name exactly the
    policy the installed system holds, so the last release's is kept, byte for
    byte, for as long as it allows what NEEDED (JSON text) does: the keys of
    the system channel. Changes of the applications' repositories do not
    reach it."""
    entry = channel_parts.newest(channel, target).get(system_parts.BASE)
    archive = archive_of(channel, entry) if entry else None
    held = file_in_archive(archive, 'S/SystemPolicy') if archive else None
    if held is None:
        return needed, False
    if grants(json.loads(needed)) <= grants(json.loads(held)):
        return held.decode(), False
    return needed, True


def local_channel(channel, target, names, dest):
    """Puts the current state of CHANNEL with the newest archive of each of
    NAMES into DEST. Returns its size."""
    current = (channel / 'current').read_text()
    entries = {}
    for e in channel_parts.read(channel)['body']['entries']:
        body = e['descriptor']['body']
        if body['target'] == target and body['name'] in names:
            best = entries.get(body['name'])
            if best is None or channel_parts.version_key(e) > channel_parts.version_key(best):
                entries[body['name']] = e
    (dest / 'archives').mkdir(parents=True)
    shutil.copytree(channel / 'snapshots' / current.strip(), dest / 'snapshots' / current.strip())
    (dest / 'current').write_text(current)
    size = 0
    for e in entries.values():
        source = archive_of(channel, e)
        put = dest / 'archives' / source.name
        try:
            os.link(source, put)
        except OSError:
            shutil.copyfile(source, put)
        size += source.stat().st_size
    return size


def quoted(what, text):
    """TEXT for a double-quoted word of a script."""
    if not text or re.search(r'["*`$<>{}\x00-\x1f\x7f]', text):
        return None
    return text


# ---- the commands ------------------------------------------------------
# @NAMES@ are filled in below; {target} and the like are the scripts' own keys.
#
# The return code says whether everything was done (0) or not. On AROS
# (tested): If/EndIf after a command resets the code to 0, Quit would also end
# a script that called this one, and .DEF is not read. So every failure is
# kept in apkgend, and the last command of all, `apkg flush`, gets the target,
# or after a failure a drawer that is not there (status 6).
FAILED = 'T:apkg-nothing-to-do'
END = """Lab end
C:apkg >NIL: *>NIL: flush "$apkgend"
"""

COMMAND = """; @NAME@: @WHAT@ the installed system on TARGET with a release
; of this distribution. Run it from the boot ISO (or another disk with this
; system), never from the system on TARGET:
;
;   Execute S:@SCRIPT@ DH0:
;
; The release comes from
;   the boot ISO itself (SYS:@DRAWER@), if it holds one: no network is needed;
;   CHANNEL=drawer: a copy of the distribution's system channel, for example
;     on a USB stick, or the @DRAWER@ drawer of another ISO;
;   NETWORK: the distribution's address@ADDRESS@.
; apkg checks the signatures of all of them against SYS:S/SystemPolicy.
;
; Tools/UpdateSystem asks for all this in windows. The return code is 0 when
; it is done.
.KEY target/A,channel/K,network/S
.BRA {
.KET }
FailAt 21
Stack 8388608
Set apkgend "{target}"
Set apkgfrom SYS:@DRAWER@
C:apkg >NIL: *>NIL: flush "{target}"
If $RC EQ 14 VAL
  Echo "Two connected disks are called {target} Give the name of the device instead, for example DH0:. Nothing was changed."
  Set apkgend @FAILED@
  Skip end
EndIf
If "{target}" EQ "SYS:"
  Echo "SYS: is the system that is running. Start the computer from the boot ISO and give the disk to work on, for example DH0:. Nothing was changed."
  Set apkgend @FAILED@
  Skip end
EndIf
If NOT "{channel}" EQ ""
  Set apkgfrom {channel}
Else
@CHOOSE@
EndIf
C:apkg >T:apkg-plan *>NIL: policy "{target}" SYS:S/SystemPolicy
Search >NIL: T:apkg-plan "Change trust policy" QUIET
If NOT WARN
  Echo "This release has another list of trusted keys than the system on {target}. Look at the difference and approve it first:"
  Echo "  Execute S:apkg-approve-changes {target}"
  Echo "Until then apkg refuses this release:"
EndIf
Echo "@DOING@ {target} from $apkgfrom"
"""
RUN = 'C:apkg@OUT@ channel-update "{target}" "$apkgfrom" @CHANNEL@ @PART@ --policy SYS:S/SystemPolicy@HOW@\n'
# Before the first change: without --yes apkg reads the signed list and every
# archive it would install, checks them, says what it would do, and stops with
# status 16 (0: there is nothing to do). Any other status refuses the release,
# and no package of it is installed.
LOOK = """Set apkgcode $RC
If $apkgcode EQ 16 VAL
  Set apkgcode 0
EndIf
If $apkgcode GT 0 VAL
  Type T:apkg-said
  Echo "This release cannot be used (status $apkgcode, above). No package on {target} was changed."
  Set apkgend @FAILED@
  Skip end
EndIf
"""
# An update. aros-base asks for the apkg of its own release only when the
# version is plain numbers; it cannot ask for 2.0-rc1 or for revision 2 of 2.0.
# So the package apkg comes first, by itself. It fails whole, before aros-base.
UPDATE_TOOL = """If $RC GT 0 VAL
  Echo "The package apkg of the new release could not be installed (see above), so the rest of the system on {target} was left as it was. Run this command again when the cause is gone."
  Set apkgend @FAILED@
  Skip end
EndIf
"""
UPDATE_BASE = """If $RC GT 0 VAL
  Echo "The update of {target} is NOT complete (see above). @TOOL@Run this command again when the cause is gone: it finishes or undoes what was started."
  Set apkgend @FAILED@
  Skip end
EndIf
"""
# A repair takes each package, first aros-base, which brings a newer release
# whole if there is one. When that fails and the release is another one than
# the installed (a look says so), no other package of it is installed alone.
# When it is the same one, the others can still be repaired. Every failure
# counts, also when a later package succeeds.
REPAIR_BASE = """If $RC GT 0 VAL
@LOOK-AGAIN@  If $RC GT 0 VAL
    Echo "The release could not be installed on {target} (see above), and no other package of it was. Run this command again when the cause is gone: it finishes or undoes what was started."
    Set apkgend @FAILED@
    Skip end
  EndIf
  Echo "aros-base could NOT be repaired (see above)."
  Set apkgend @FAILED@
EndIf
"""
REPAIR_PART = """If $RC GT 0 VAL
  Echo "@PART@ could NOT be repaired (see above)."
  Set apkgend @FAILED@
EndIf
"""
# Ends a repair: a check of everything.
CHECK = """C:apkg verify "{target}" --all --strict@PROGRESS@
If $RC GT 0 VAL
  Set apkgend @FAILED@
EndIf
If "$apkgend" EQ "@FAILED@"
  Echo "The repair of {target} is NOT complete. The reasons are above."
EndIf
"""
# Where the release comes from without CHANNEL=.
CHOOSE_NETWORK = """  If EXISTS SYS:@DRAWER@/current
    If NOT "{network}" EQ ""
      Set apkgfrom @SOURCE@
    EndIf
  Else
    Set apkgfrom @SOURCE@
  EndIf"""
CHOOSE_LOCAL = """  If NOT "{network}" EQ ""
    Echo "This distribution has no address for system updates."
  EndIf
  If NOT EXISTS SYS:@DRAWER@/current
    Echo "There is no release on this disk. Start the boot ISO of the release you want, or give CHANNEL=drawer with a copy of the distribution's system channel. Nothing was changed."
    Set apkgend @FAILED@
    Skip end
  EndIf"""

ASK = """@PAD@Set apkgyes "{yes}"
@PAD@If "$apkgyes" EQ ""
@PAD@  Ask "@QUESTION@ (y/N)"
@PAD@  If WARN
@PAD@    Set apkgyes "yes"
@PAD@  EndIf
@PAD@EndIf
"""
# apkg names the plan's digest on its error output: "Confirmation required.
# Repeat the command with --confirm DIGEST", the eighth word.
CONFIRM_PLAN = """@PAD@Set >NIL: apkgdigest <T:apkg-digest ?
@PAD@Cut >T:apkg-digest "$apkgdigest" WORD 8-8
@PAD@Set >NIL: apkgdigest <T:apkg-digest ?
@PAD@C:apkg policy @ROOT@ @POLICY@ --confirm $apkgdigest
"""
CHANGES_HEAD = """; @NAME@: shows what this release changes in who may sign software for
; the installed system on TARGET, and in the distribution's own repositories,
; and changes it when you approve. Without a question answered with y nothing
; is changed. Repositories and keys you added yourself stay.
;
;   Execute S:apkg-approve-changes DH0:      from the boot ISO, before an update
;                                            that asks for it
;   Execute S:apkg-approve-changes SYS:      on the installed system, after one
;
; A new address is read over the network before anything is changed. YES
; approves everything without asking. The return code is 0 when all that was
; approved is done.
.KEY target/A,yes/S
.BRA {
.KET }
FailAt 21
Stack 8388608
Set apkgend "{target}"
Set apkgdone "Done."
C:apkg >NIL: *>NIL: flush "{target}"
If $RC EQ 14 VAL
  Echo "Two connected disks are called {target} Give the name of the device instead, for example DH0:. Nothing was changed."
@BAD@
  Skip end
EndIf
If NOT EXISTS "{target}.apkg/state"
  Echo "{target} holds no system that apkg manages. Nothing was changed."
@BAD@
  Skip end
EndIf
Echo "The system on {target}"
C:apkg >T:apkg-plan *>T:apkg-digest policy "{target}" SYS:S/SystemPolicy
Search >NIL: T:apkg-plan "Change trust policy" QUIET
If WARN
  Echo "  nothing to approve: it already accepts the keys of this release."
Else
  Type T:apkg-plan
  Echo "Grant: who may sign system files from now on. Revoke: who may no longer."
@ASK-SYSTEM@
  If "$apkgyes" EQ "yes"
@CONFIRM-SYSTEM@
    If $RC GT 0 VAL
      Echo "The change was refused (see above); the old keys stay in force."
@BAD@
    EndIf
  Else
    Echo "Not approved; the old keys stay in force, and this release cannot update the system."
  EndIf
EndIf
"""
# The address in apkg's records of the system: PkgManager looks there for a
# newer release. Its channel and keys are the system's own and do not change.
CHANGES_ADDRESS = """C:apkg >T:apkg-plan *>NIL: system-source "{target}"
Search >NIL: T:apkg-plan "@SOURCE@" QUIET
If WARN
  Echo "The distribution offers system updates at @SOURCE@. The system on {target} looks here:"
  Type T:apkg-plan
@ASK-ADDRESS@
  If "$apkgyes" EQ "yes"
    C:apkg system-source "{target}" @SOURCE@ @CHANNEL@ --package aros-base
    If $RC GT 0 VAL
@BAD@
    EndIf
  EndIf
EndIf
"""
CHANGES_APPS = """If NOT EXISTS "{target}Packages/.apkg/state"
  Skip end
EndIf
Echo "The applications in {target}Packages"
C:apkg >T:apkg-plan *>T:apkg-digest policy "{target}Packages" SYS:@APPS-POLICY@
Search >NIL: T:apkg-plan "Grant " QUIET
If WARN
  Echo "  no new publisher to approve."
Else
  Type T:apkg-plan
  Search >NIL: T:apkg-plan "Revoke " QUIET
  If NOT WARN
    Echo "{target}Packages also accepts keys this distribution does not have (Revoke, above): you or a program added them. Accepting the new ones would remove those, so nothing is changed. The applications you have stay as they are."
@BAD@
    Skip sources
  EndIf
  Echo "Grant: a publisher whose applications may be installed from now on."
@ASK-APPS@
  If "$apkgyes" EQ "yes"
@CONFIRM-APPS@
    If $RC GT 0 VAL
      Echo "The change was refused (see above); nothing was added."
@BAD@
      Skip end
    EndIf
  Else
    Echo "Not approved; nothing was changed."
    Skip end
  EndIf
EndIf
Lab sources
"""
# A repository is this distribution's when the list has it under its name with
# its channel. A name or a channel alone may be an entry of the user's: such
# are left alone. The columns of source-list have a tab between them: number,
# name, channel, address, enabled or disabled.
#
# A source that is added again starts enabled, so before one that the user
# switched off is taken off the list for a move, @OFF@ on the system says so. It
# stays until the source is on the list and switched off again: a run that was
# cut off, or found neither address, is made good by the next one. "lost" in it:
# this command itself left the source off the list. A source of that name that
# is on the list then was added by the user, whose choice it is.
SOURCE = """; The repository @SHOWN@
Set apkgoff "no"
If EXISTS "@OFF@"
  Copy >NIL: "@OFF@" T:apkg-off
  Set apkgoff "off"
  Search >NIL: T:apkg-off "lost" QUIET
  If NOT WARN
    Set apkgoff "lost"
  EndIf
EndIf
C:apkg >T:apkg-plan *>NIL: source-list "{target}Packages"
Search >NIL: T:apkg-plan "@TAB@@SHOWN@@TAB@@ID@@TAB@" QUIET
If NOT WARN
  If "$apkgoff" EQ "lost"
    Delete >NIL: "@OFF@" QUIET
    Set apkgoff "no"
  EndIf
  If "$apkgoff" EQ "off"
@DISABLE-LISTED@
    C:apkg >T:apkg-plan *>NIL: source-list "{target}Packages"
  EndIf
EndIf
Search >NIL: T:apkg-plan "@TAB@@ID@@TAB@@ENDPOINT@@TAB@" QUIET
If NOT WARN
  Echo "  the repository @SHOWN@ is there with the address of this release."
  Skip next@N@
EndIf
Search >T:apkg-row T:apkg-plan "@TAB@@SHOWN@@TAB@@ID@@TAB@" NONUM
If NOT WARN
  C:apkg >NIL: *>T:apkg-digest channel-open "{target}Packages" "@ENDPOINT@" @ID@
  If $RC GT 0 VAL
    Type T:apkg-digest
    Echo "The new address of @SHOWN@ cannot be read, so the old one stays: @ENDPOINT@"
@BAD@
    Skip next@N@
  EndIf
  Echo "The repository @SHOWN@ (the same keys) has a new address: @ENDPOINT@"
@ASK-MOVE@
  If "$apkgyes" EQ "yes"
    Set apkgoff "no"
    Search >NIL: T:apkg-row "@TAB@disabled@TAB@" QUIET
    If NOT WARN
      Set apkgoff "off"
      Echo >T:apkg-off "off"
      Copy >NIL: T:apkg-off "@OFF@"
      If NOT EXISTS "@OFF@"
        Echo "It could not be noted on {target} that this repository is switched off, so the old address stays."
@BAD@
        Skip next@N@
      EndIf
      C:apkg >NIL: *>NIL: flush "{target}"
    EndIf
    Set >NIL: apkgold <T:apkg-row ?
    Cut >T:apkg-row "$apkgold" WORD 4-4 SEPARATOR "@TAB@"
    Set >NIL: apkgold <T:apkg-row ?
    C:apkg >NIL: source-remove "{target}Packages" "@SHOWN@" --yes
    If $RC GT 0 VAL
      Echo "The old address could not be taken off the list (see above), so it stays."
@BAD@
      If EXISTS "@OFF@"
        Delete >NIL: "@OFF@" QUIET
      EndIf
      Skip next@N@
    EndIf
    C:apkg source-add "{target}Packages" "@SHOWN@" "@ENDPOINT@" @ID@ --yes
    If $RC GT 0 VAL
@BAD@
      C:apkg >NIL: *>T:apkg-digest source-add "{target}Packages" "@SHOWN@" "$apkgold" @ID@ --yes
      If $RC GT 0 VAL
        Type T:apkg-digest
        Echo "Neither the new nor the old address of @SHOWN@ ($apkgold) can be read now, so it is off the list. Its applications stay. Run this command again when the network works: it adds the repository."
        If "$apkgoff" EQ "off"
          Echo "It will be switched off again, as it was."
          Echo >T:apkg-off "lost"
          Copy >NIL: T:apkg-off "@OFF@"
        EndIf
        Skip next@N@
      EndIf
      Echo "The new address could not be added (see above). The old one is on the list again."
    EndIf
    If "$apkgoff" EQ "off"
@DISABLE-MOVED@
    EndIf
  EndIf
  Skip next@N@
EndIf
Search >NIL: T:apkg-plan "@TAB@@SHOWN@@TAB@" QUIET
If NOT WARN
  Echo "The list has another repository that is called @SHOWN@ too. It was left alone, so the distribution's own was not added: @ENDPOINT@ Give yours another name in PkgManager's preferences, then run this command again."
@BAD@
  Skip next@N@
EndIf
Search >NIL: T:apkg-plan "@TAB@@ID@@TAB@" QUIET
If NOT WARN
  Echo "The repository @SHOWN@ is on the list under a name you gave it and with another address, so it was left alone. The address of this release: @ENDPOINT@ PkgManager's preferences change it."
@BAD@
  Skip next@N@
EndIf
C:apkg >NIL: *>T:apkg-digest channel-open "{target}Packages" "@ENDPOINT@" @ID@
If $RC GT 0 VAL
  Type T:apkg-digest
  Echo "The repository @SHOWN@ cannot be read or is not trusted, so it is not added: @ENDPOINT@"
@BAD@
  Skip next@N@
EndIf
@ASK-ADD@
If "$apkgyes" EQ "yes"
  If "$apkgoff" EQ "lost"
    ; From here on a run that is cut off has added it itself.
    Echo >T:apkg-off "off"
    Copy >NIL: T:apkg-off "@OFF@"
  EndIf
  C:apkg source-add "{target}Packages" "@SHOWN@" "@ENDPOINT@" @ID@ --yes
  If $RC GT 0 VAL
@BAD@
    If NOT "$apkgoff" EQ "no"
      Echo >T:apkg-off "lost"
      Copy >NIL: T:apkg-off "@OFF@"
    EndIf
    Skip next@N@
  EndIf
  If NOT "$apkgoff" EQ "no"
@DISABLE-ADDED@
  EndIf
EndIf
Lab next@N@
"""
DISABLE = """@PAD@C:apkg source-disable "{target}Packages" "@SHOWN@"
@PAD@If $RC GT 0 VAL
@PAD@  Echo "You had switched @SHOWN@ off, and it could not be switched off again (see above). Do it in PkgManager's preferences, or run this command again."
@BAD@
@PAD@Else
@PAD@  Echo "@SHOWN@ stays switched off, as it was."
@PAD@  Delete >NIL: "@OFF@" QUIET
@PAD@EndIf
"""
WITHDRAWN = """; The repository @SHOWN@, which this distribution no longer has
C:apkg >T:apkg-plan *>NIL: source-list "{target}Packages"
Search >T:apkg-row T:apkg-plan "@TAB@@SHOWN@@TAB@@ID@@TAB@" NONUM
If NOT WARN
  Echo "The distribution no longer has the repository @SHOWN@. Applications installed from it stay and can still be repaired and removed."
@ASK-REMOVE@
  If "$apkgyes" EQ "yes"
    C:apkg source-remove "{target}Packages" "@SHOWN@" --yes
    If $RC GT 0 VAL
@BAD@
    EndIf
  EndIf
Else
  Search >NIL: T:apkg-plan "@TAB@@ID@@TAB@" QUIET
  If NOT WARN
    Echo "The distribution no longer has the repository @SHOWN@. You have it under a name of your own, so it was left alone."
  EndIf
EndIf
"""
CHANGES_END = """Lab end
Echo "$apkgdone"
C:apkg >NIL: *>NIL: flush "$apkgend"
"""
# @BAD@: something that was approved, or that this release needs, was not done.
BAD = f"""Set apkgend {FAILED}
Set apkgdone "NOT everything was done. The reasons are above.\""""

# Started from its icon (IconX), so it has no .KEY and may end with Quit.
WINDOW_SCRIPT = """; @NAME@: updates or repairs an installed system, asking in windows
; where the release is and which disk to change. Start it from the boot ISO.
; Commands for the Shell: S:apkg-update-system and S:apkg-repair-system.
FailAt 21
Stack 8388608
RequestChoice >T:apkg-answer "@TITLE@" "This updates or repairs an installed @TITLE@ system*Non another disk. Your own files and settings stay." "Update" "Repair" "Cancel"
Set >NIL: apkgdo <T:apkg-answer ?
If "$apkgdo" EQ "0"
  Quit
EndIf
Lab where
RequestChoice >T:apkg-answer "@TITLE@" "Where is the release?" "This medium" @NET-BUTTON@"A drawer or another disk..." "Cancel"
Set >NIL: apkgwhere <T:apkg-answer ?
If "$apkgwhere" EQ "0"
  Quit
EndIf
If "$apkgwhere" EQ "1"
  If NOT EXISTS SYS:@DRAWER@/current
    RequestChoice >NIL: "@TITLE@" "This medium holds no release.*NStart the boot ISO of the release you want,*Nor choose another place." "OK"
    Skip where BACK
  EndIf
EndIf
Set apkgdrawer ""
If "$apkgwhere" EQ "@LAST@"
  RequestFile >T:apkg-answer DRAWERSONLY TITLE "The release: a boot ISO, or a copy of the system channel"
  If WARN
    Quit
  EndIf
  Set >NIL: apkgdrawer <T:apkg-answer ?
EndIf
; The installed systems on the disks AROS found, one after the other. Quit
; in the script they are given to ends this one too.
C:Info >T:apkg-running SYS:
@DEVICES@
RequestChoice >T:apkg-answer "@TITLE@" "There is no other disk with a system*Nthat this program knows how to find." "Choose a disk..." "Cancel"
Set >NIL: apkgdisk <T:apkg-answer ?
If "$apkgdisk" EQ "0"
  Quit
EndIf
RequestFile >T:apkg-answer DRAWERSONLY TITLE "Press Volumes, then choose the disk"
If WARN
  Quit
EndIf
Set >NIL: apkgdisk <T:apkg-answer ?
If "$apkgdisk" EQ ""
  Quit
EndIf
If NOT EXISTS "${apkgdisk}.apkg/state"
  RequestChoice >NIL: "@TITLE@" "$apkgdisk holds no system that apkg manages.*NChoose the disk itself, not a drawer on it.*NNothing was changed." "OK"
  Quit
EndIf
Execute @CONFIRM@
"""
# The names AROS gives partitions: DH0: and up on internal disks, DU0: and up
# on USB. A second disk whose partition has the same name gets DH0.1:.
DEVICES = ([f'DH{n}' for n in range(10)] + [f'DU{n}' for n in range(8)] +
           [f'{d}{n}.{m}' for d in ('DH', 'DU') for n in (0, 1) for m in (1, 2)])
DEVICE = """C:Assign >NIL: *>NIL: @DEV@: EXISTS
If NOT WARN
  If EXISTS @DEV@:.apkg/state
    Search >NIL: T:apkg-running "@DEV@:" QUIET
    If WARN
      Set apkgdisk @DEV@:
      Execute @CONFIRM@
    EndIf
  EndIf
EndIf"""
CONFIRM_SCRIPT = """; @NAME@: the last question of Tools/UpdateSystem, about the system on
; $apkgdisk, and the work. Comes back when it is to be another disk.
FailAt 21
Echo ""
Echo "The system on $apkgdisk"
If EXISTS "${apkgdisk}S/Release"
  Type "${apkgdisk}S/Release"
EndIf
If "$apkgdo" EQ "1"
  RequestChoice >T:apkg-answer "@TITLE@" "Update the system on $apkgdisk ?*N*NThe window behind this one says what is there now.*NDo not switch the computer off while it runs." "Update" "Another disk" "Cancel"
Else
  RequestChoice >T:apkg-answer "@TITLE@" "Repair the system on $apkgdisk ?*N*NDamaged and missing system files are put back.*NDo not switch the computer off while it runs." "Repair" "Another disk" "Cancel"
EndIf
Set >NIL: apkgsure <T:apkg-answer ?
If "$apkgsure" EQ "0"
  Quit
EndIf
If "$apkgsure" EQ "1"
  Set apkgfrom ""
  If EXISTS "${apkgdrawer}/current"
    Set apkgfrom "$apkgdrawer"
  EndIf
  If EXISTS "${apkgdrawer}current"
    Set apkgfrom "$apkgdrawer"
  EndIf
  If EXISTS "${apkgdrawer}@DRAWER@/current"
    Set apkgfrom "${apkgdrawer}@DRAWER@"
  EndIf
  If EXISTS "${apkgdrawer}/@DRAWER@/current"
    Set apkgfrom "${apkgdrawer}/@DRAWER@"
  EndIf
  If EXISTS "${apkgdrawer}channel/current"
    Set apkgfrom "${apkgdrawer}channel"
  EndIf
  If EXISTS "${apkgdrawer}/channel/current"
    Set apkgfrom "${apkgdrawer}/channel"
  EndIf
  Echo ""
  If "$apkgdo" EQ "1"
    Set apkgrun @UPDATE@
  Else
    Set apkgrun @REPAIR@
  EndIf
  Set apkgresult 20
  If "$apkgwhere" EQ "1"
    Execute $apkgrun $apkgdisk CHANNEL=SYS:@DRAWER@
    Set apkgresult $RC
  EndIf
@NET-RUN@  If "$apkgwhere" EQ "@LAST@"
    If "$apkgfrom" EQ ""
      Echo "$apkgdrawer holds no release: neither a boot ISO nor a copy of the system channel."
    Else
      Assign APKGRELEASE: "$apkgfrom"
      Execute $apkgrun $apkgdisk CHANNEL=APKGRELEASE:
      Set apkgresult $RC
      Assign >NIL: APKGRELEASE:
    EndIf
  EndIf
  Echo ""
  If $apkgresult GT 0 VAL
    Echo "It was not done. The reason is above."
  Else
    Echo "Done. The system on $apkgdisk is now:"
    If EXISTS "${apkgdisk}S/Release"
      Type "${apkgdisk}S/Release"
    EndIf
    Echo "After its next start, Execute S:apkg-approve-changes SYS: shows changes of the distribution's repositories, if there are any."
  EndIf
  Ask "Press Return to close this window."
  Quit
EndIf
"""


def fill(text, **values):
    # @BAD@ stands alone on its line and is indented as the line before it,
    # or as what an If before it holds.
    text = re.sub(r'(?m)^( *)(If )?(.*)\n@BAD@$', lambda m: ''.join(
        [m[0].removesuffix('@BAD@')] + ['\n'.join(m[1] + ('  ' if m[2] else '') + l for l in BAD.split('\n'))]), text)
    values = {'FAILED': FAILED, **values}
    for name, value in values.items():
        text = text.replace(f"@{name.replace('_', '-')}@", value)
    left = re.search(r'@[A-Z][A-Z-]*@', text)
    if left:
        raise ValueError(f'{left[0]} is not filled in')
    return text


def ask(question, pad):
    return fill(ASK.rstrip('\n'), QUESTION=question, PAD=pad)


def confirm(root, policy, pad):
    return fill(CONFIRM_PLAN.rstrip('\n'), ROOT=root, POLICY=policy, PAD=pad)


def commands(name, channel_id, source, parts, separate, progress):
    """{path: text} of the update and repair commands. SOURCE: the published
    address or None. PARTS: the system's packages beside aros-base."""
    found = {}
    choose = fill(CHOOSE_NETWORK, SOURCE=source, DRAWER=DRAWER) if source else fill(CHOOSE_LOCAL, DRAWER=DRAWER)
    for script, repair in ((UPDATE, False), (REPAIR, True)):
        text = fill(COMMAND, NAME=name, WHAT='repairs' if repair else 'updates', DOING='Repairing' if repair else 'Updating',
                    SCRIPT=script.split('/')[1], DRAWER=DRAWER, CHOOSE=choose,
                    ADDRESS=f' ({source})' if source else ', if it has one (this one has none)')
        run = lambda part, how=' --yes', out='': fill(RUN, CHANNEL=channel_id, PART=part, HOW=how + progress, OUT=out)
        look = lambda part: run(part, '', ' >T:apkg-plan *>T:apkg-said') + fill(LOOK)
        base = system_parts.BASE
        if repair:
            # A look at apkg costs little; aros-base is refused whole by itself.
            text += look('apkg') if separate else ''
            again = '  ' + fill(RUN, CHANNEL=channel_id, PART=base, HOW='', OUT=' >NIL: *>NIL:')
            text += run(base, ' --repair --yes') + fill(REPAIR_BASE, LOOK_AGAIN=again)
            for part in [*parts, *(['apkg'] if separate else [])]:
                text += run(part, ' --repair --yes') + fill(REPAIR_PART, PART=part)
            text += fill(CHECK, PROGRESS=progress)
        else:
            # aros-base brings the parts of the system, so this looks at them too.
            text += look(base)
            if separate:
                text += run('apkg') + fill(UPDATE_TOOL)
            text += run(base) + fill(UPDATE_BASE, TOOL='The package apkg may be of the new release already, which does no harm. '
                                     if separate else '')
        found[script] = text + END
    return found


def changes(name, sources, withdrawn, apps, source=None, channel_id=None):
    """The text of S:apkg-approve-changes. SOURCE: where the system channel
    CHANNEL_ID is published, or None. SOURCES: the repositories this
    release lists, WITHDRAWN: those it no longer has."""
    text = fill(CHANGES_HEAD, NAME=name, ASK_SYSTEM=ask('Accept these keys for the system on {target}?', '  '),
                CONFIRM_SYSTEM=confirm('"{target}"', 'SYS:S/SystemPolicy', '    '))
    if source:
        text += fill(CHANGES_ADDRESS, SOURCE=source, CHANNEL=channel_id, ASK_ADDRESS=ask('Use the new address?', '  '))
    if apps:
        text += fill(CHANGES_APPS, APPS_POLICY=APPS_POLICY,
                     ASK_APPS=ask('Accept this publisher for {target}Packages?', '  '),
                     CONFIRM_APPS=confirm('"{target}Packages"', f'SYS:{APPS_POLICY}', '    '))
        # First what goes: a new repository may have the name of an old one.
        for s in withdrawn:
            text += fill(WITHDRAWN, SHOWN=s['name'], ID=s['channel'], TAB='\t', ASK_REMOVE=ask('Take it off the list?', '  '))
        for number, s in enumerate(sources):
            off = '{target}S/apkg-off-' + s['channel'][:16]     # 30 characters are the most a name may have
            text += fill(SOURCE, N=str(number), SHOWN=s['name'], ID=s['channel'], ENDPOINT=s['endpoint'], TAB='\t',
                         OFF=off, **{f'DISABLE_{when}': fill(DISABLE.rstrip('\n').replace('@PAD@', pad), SHOWN=s['name'], OFF=off)
                                     for when, pad in (('LISTED', '    '), ('MOVED', '      '), ('ADDED', '    '))},
                         ASK_ADD=ask(f"Add the repository {s['name']}, {s['endpoint']}?", ''),
                         ASK_MOVE=ask('Use the new address?', '  '))
    return text + fill(CHANGES_END)


def window(name, source):
    """{path: text} of the program with windows."""
    title = quoted('name', name) or 'System update'
    last = '3' if source else '2'
    run = '  If "$apkgwhere" EQ "2"\n    Execute $apkgrun $apkgdisk NETWORK\n    Set apkgresult $RC\n  EndIf\n' if source else ''
    devices = '\n'.join(fill(DEVICE, DEV=d, CONFIRM=CONFIRM.replace('S/', 'S:')) for d in DEVICES)
    return {WINDOW: fill(WINDOW_SCRIPT, NAME=name, TITLE=title, NET_BUTTON='"The network" ' if source else '',
                         LAST=last, DEVICES=devices, DRAWER=DRAWER, CONFIRM=CONFIRM.replace('S/', 'S:')),
            CONFIRM: fill(CONFIRM_SCRIPT, NAME=name, TITLE=title, DRAWER=DRAWER, UPDATE=UPDATE.replace('S/', 'S:'),
                          REPAIR=REPAIR.replace('S/', 'S:'), NET_RUN=run, LAST=last)}
