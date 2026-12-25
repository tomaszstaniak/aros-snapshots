#!/usr/bin/env python3
"""Starts an AROS boot ISO in QEMU, runs a script inside the started system
and reads its results back.

    guest-test.py --iso aros.iso --tests tests/guest --out results [--accel kvm]
                  [--summary summary.md]

The ISO is used as it is. The tests travel on a second CD (volume TESTINPUT)
and the results come back on a FAT disk (volume RESULTS). Once the desktop
has settled, the script opens a Shell from the keyboard and types
"execute testinput:run". The guest script appends one line per check to
RESULTS:results.txt ("PASS name" or "FAIL name") and creates RESULTS:done
when it has finished.

A script that needs a restart creates RESULTS:reboot1 (then reboot2, and so
on) and ends; the machine is reset and the script is started again. With
--host-hook, a script that creates RESULTS:host1 (host2, ...) has the hook
run on this machine with the number as its argument, while the guest goes
on; one that creates RESULTS:keys1 (keys2, ...) holding key names (QEMU's,
separated by spaces, a + joining keys pressed together) has them pressed. With
--disk the machine gets one more, empty hard disk (ata.device unit 1);
--attach puts an existing disk image there instead and leaves it in place.
--attach-too adds another one, on a machine with SATA drives.

--raspi TREE --sd IMG starts a built raspi-aarch64 system on QEMU's raspi3b
machine instead: the kernel, ROM and device tree come from TREE, the system
from the SD card image IMG (scripts/make-raspi-sd.py). The tests and the
results travel on USB mass storage, the tests as a FAT image (TESTINPUT).
--desktop-only stops once the desktop has settled and runs no script.

Exit code 0: the guest script finished and no check failed (with
--desktop-only: the desktop was reached).
"""
import argparse, hashlib, json, os, shutil, socket, struct, subprocess, sys, tempfile, time

PART_OFFSET = 1024 * 1024          # the FAT partition starts at 1 MiB
RESULTS_MB = 64


def make_results_disk(path):
    size = RESULTS_MB * 1024 * 1024
    with open(path, 'wb') as f:
        f.truncate(size)
        first = PART_OFFSET // 512
        count = size // 512 - first
        entry = struct.pack('<B3sB3sII', 0, b'\xfe\xff\xff', 0x0c, b'\xfe\xff\xff', first, count)
        f.seek(446); f.write(entry); f.seek(510); f.write(b'\x55\xaa')
    subprocess.run(['mformat', '-i', f'{path}@@{PART_OFFSET}', '-F', '-v', 'RESULTS', '::'], check=True)


def make_input_iso(tests, path):
    tool = shutil.which('xorriso')
    if not tool:
        sys.exit('xorriso is required')
    subprocess.run([tool, '-as', 'mkisofs', '-quiet', '-V', 'TESTINPUT', '-r', '-o', path, tests],
                   check=True)


def make_input_fat(tests, path):
    # The tests for a machine without a CD drive: a FAT image, volume TESTINPUT.
    with open(path, 'wb') as f:
        f.truncate(64 * 1024 * 1024)
    subprocess.run(['mformat', '-F', '-v', 'TESTINPUT', '-i', path, '::'], check=True, capture_output=True)
    children = sorted(os.listdir(tests))
    if children:
        subprocess.run(['mcopy', '-s', '-b', '-i', path, *[os.path.join(tests, c) for c in children], '::'],
                       check=True, capture_output=True)


def results_has(disk, name):
    r = subprocess.run(['mdir', '-b', '-i', f'{disk}@@{PART_OFFSET}', f'::{name}'],
                       capture_output=True)
    return r.returncode == 0


def apkg_status(path):
    # The number of the last "status=<n> outcome=<n>" line apkg printed, or None.
    try:
        with open(path, errors='replace') as f:
            lines = [l for l in f if l.startswith('status=')]
        return int(lines[-1].split()[0].split('=')[1]) if lines else None
    except (OSError, ValueError):
        return None


def read_checks(files):
    """The checks of a guest script, from the RESULTS drawer copied to files.

    PASS name / FAIL name: decided in the guest.
    STATUS name file ok|refused: apkg's status line in file is 0, or is not.
    VERIFY name file [package version]: apkg verify in file found no changed
    and no missing file, for that package version if given.
    TOTALS name file changed missing: apkg verify in file counted these.
    CONTAINS name file text / LACKS name file text: file holds the text, or
    does not.
    SHA256 name file digest: the file's SHA-256 is the digest (a program
    copied from the guest's disk, compared with the build that was shipped).
    SAME name fileA fileB: the two files are byte for byte the same.
    ROOTID same|differ name stateA stateB: two copies of an apkg root's
    state name the same root_id, or different ones.
    The last four are decided here, because the Search command of AROS has
    reported "status=0 " as found in a file holding only "status=14
    outcome=0".
    """
    checks = []
    try:
        with open(os.path.join(files, 'results.txt'), errors='replace') as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return checks
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ('PASS', 'FAIL'):
            checks.append({'result': parts[0], 'name': line.split(None, 1)[1].strip()})
        elif len(parts) == 4 and parts[0] == 'STATUS':
            code = apkg_status(os.path.join(files, parts[2]))
            ok = code == 0 if parts[3] == 'ok' else code not in (None, 0)
            checks.append({'result': 'PASS' if ok else 'FAIL', 'name': f'{parts[1]} (apkg status {code})'})
        elif len(parts) in (3, 5) and parts[0] == 'VERIFY':
            try:
                with open(os.path.join(files, parts[2]), errors='replace') as f:
                    text = f.read().splitlines()
            except OSError:
                text = []
            ok = 'changed 0' in text and 'missing 0' in text and apkg_status(os.path.join(files, parts[2])) == 0
            if len(parts) == 5:
                ok = ok and any(l.startswith('Verification of ') and l.split('/', 1)[-1].startswith(f'{parts[3]} {parts[4]} ')
                                for l in text)
            checks.append({'result': 'PASS' if ok else 'FAIL', 'name': parts[1]})
        elif len(parts) == 5 and parts[0] == 'TOTALS':
            try:
                with open(os.path.join(files, parts[2]), errors='replace') as f:
                    text = f.read().splitlines()
            except OSError:
                text = []
            ok = f'changed {parts[3]}' in text and f'missing {parts[4]}' in text
            checks.append({'result': 'PASS' if ok else 'FAIL', 'name': parts[1]})
        elif len(parts) == 4 and parts[0] == 'SHA256':
            try:
                with open(os.path.join(files, parts[2]), 'rb') as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
            except OSError:
                digest = None
            checks.append({'result': 'PASS' if digest == parts[3].lower() else 'FAIL',
                           'name': f'{parts[1]} (sha256 {digest[:16] if digest else "no file"})'})
        elif len(parts) == 4 and parts[0] == 'SAME':
            try:
                with open(os.path.join(files, parts[2]), 'rb') as f1, open(os.path.join(files, parts[3]), 'rb') as f2:
                    ok = f1.read() == f2.read()
            except OSError:
                ok = False
            checks.append({'result': 'PASS' if ok else 'FAIL', 'name': parts[1]})
        elif len(parts) == 5 and parts[0] == 'ROOTID' and parts[1] in ('same', 'differ'):
            ids = []
            for name in parts[3:5]:
                try:
                    with open(os.path.join(files, name), errors='replace') as f:
                        ids.append(json.loads(f.read())['body']['root_id'])
                except (OSError, ValueError, KeyError, TypeError):
                    ids.append(None)
            ok = None not in ids and (ids[0] == ids[1]) == (parts[1] == 'same')
            shown = ' '.join(str(i)[:8] for i in ids)
            checks.append({'result': 'PASS' if ok else 'FAIL', 'name': f'{parts[2]} (root_id {shown})'})
        elif len(parts) >= 3 and parts[0] == 'RECOVERED':
            # RECOVERED name file...: the first of the files whose apkg status
            # is 0 shows outcome 1 (finished) or 2 (put back): a transaction
            # was really pending and recovery acted on it.
            outcome = None
            for name in parts[2:]:
                try:
                    with open(os.path.join(files, name), errors='replace') as f:
                        lines = [l for l in f.read().splitlines() if l.startswith('status=')]
                except OSError:
                    continue
                if lines and lines[-1].split()[0] == 'status=0':
                    outcome = lines[-1].split()[1] if len(lines[-1].split()) > 1 else None
                    break
            checks.append({'result': 'PASS' if outcome in ('outcome=1', 'outcome=2') else 'FAIL',
                           'name': f'{parts[1]} ({outcome or "no recovery succeeded"})'})
        elif len(parts) == 5 and parts[0] == 'SAMEFIELD':
            # SAMEFIELD name dotted.path fileA fileB: two JSON files hold the
            # same value at the path (for example body.policy of two states).
            vals = []
            for name in parts[3:5]:
                try:
                    with open(os.path.join(files, name), errors='replace') as f:
                        v = json.loads(f.read())
                    for key in parts[2].split('.'):
                        v = v[key]
                    vals.append(json.dumps(v, sort_keys=True))
                except (OSError, ValueError, KeyError, TypeError):
                    vals.append(None)
            checks.append({'result': 'PASS' if None not in vals and vals[0] == vals[1] else 'FAIL', 'name': parts[1]})
        elif len(parts) == 5 and parts[0] == 'WHOLEORABSENT':
            # WHOLEORABSENT name listfile verifyfile package: the package is
            # either not listed, or listed and apkg verify found it whole.
            try:
                with open(os.path.join(files, parts[2]), errors='replace') as f:
                    listed = any(l.split()[:1] == [parts[4]] for l in f.read().splitlines())
                with open(os.path.join(files, parts[3]), errors='replace') as f:
                    text = f.read().splitlines()
            except OSError:
                listed, text = None, []
            whole = 'changed 0' in text and 'missing 0' in text
            ok = listed is not None and (whole if listed else True)
            checks.append({'result': 'PASS' if ok else 'FAIL',
                           'name': f'{parts[1]} ({"installed and whole" if listed and whole else "not installed" if listed is False else "installed, not whole"})'})
        elif len(parts) >= 4 and parts[0] in ('CONTAINS', 'LACKS'):
            text = line.split(None, 3)[3].encode()
            try:
                with open(os.path.join(files, parts[2]), 'rb') as f:
                    found = text in f.read()
            except OSError:
                found = None
            ok = found is not None and found == (parts[0] == 'CONTAINS')
            checks.append({'result': 'PASS' if ok else 'FAIL', 'name': parts[1]})
    return checks


class Qmp:
    def __init__(self, path):
        deadline = time.time() + 30
        while True:
            try:
                self.s = socket.socket(socket.AF_UNIX); self.s.connect(path); break
            except OSError:
                if time.time() > deadline: raise
                time.sleep(0.5)
        self.f = self.s.makefile('rw')
        self.f.readline()
        self.cmd('qmp_capabilities')

    def cmd(self, execute, **arguments):
        self.f.write(json.dumps({'execute': execute, 'arguments': arguments}) + '\n'); self.f.flush()
        while True:
            reply = json.loads(self.f.readline())
            if 'return' in reply or 'error' in reply:
                return reply

    def keys(self, *names):
        self.cmd('send-key', keys=[{'type': 'qcode', 'data': n} for n in names])
        time.sleep(0.15)

    def type(self, text):
        special = {' ': ['spc'], ':': ['shift', 'semicolon'], '.': ['dot'], '-': ['minus'],
                   '/': ['slash'], '_': ['shift', 'minus'], '\n': ['ret']}
        for ch in text:
            self.keys(*(special[ch] if ch in special else [ch]))

    def shot(self, path):
        self.cmd('screendump', filename=path)
        time.sleep(0.5)
        try:
            with open(path, 'rb') as f:
                return hashlib.sha256(f.read()).hexdigest()
        except FileNotFoundError:          # no picture: the display is gone
            return None


def read_ppm(path):
    # Width, height and RGB bytes of a binary PPM written by QEMU's screendump.
    with open(path, 'rb') as f:
        data = f.read()
    fields = []; i = 0
    while len(fields) < 4:
        while data[i:i + 1].isspace(): i += 1
        if data[i:i + 1] == b'#':
            i = data.index(b'\n', i); continue
        j = i
        while not data[j:j + 1].isspace(): j += 1
        fields.append(data[i:j]); i = j
    if fields[0] != b'P6' or int(fields[3]) != 255:
        raise ValueError('not an 8-bit P6 picture')
    w, h = int(fields[1]), int(fields[2])
    return w, h, data[i + 1:i + 1 + w * h * 3]


def looks_like_desktop(path):
    # Wanderer's desktop has a light screen bar across the top and a backdrop
    # of many colours under it. A black or single-colour screen, a frozen
    # boot picture or an alert on a plain background does not.
    try:
        w, h, rgb = read_ppm(path)
    except (OSError, ValueError, IndexError):
        return False, 'no picture'
    if w < 320 or h < 200:
        return False, f'picture {w}x{h}'
    bar = rgb[3 * w * 2:3 * w * 14]
    light = sum(1 for k in range(0, len(bar), 3) if bar[k] + bar[k + 1] + bar[k + 2] > 540)
    below = rgb[3 * w * 20:]
    colours = {below[k:k + 3] for k in range(0, len(below), 3 * 7)}
    reason = f'{w}x{h}, screen bar {100 * light // (len(bar) // 3)}% light, {len(colours)} colours'
    return light * 10 >= (len(bar) // 3) * 6 and len(colours) >= 48, reason


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--iso')
    ap.add_argument('--raspi', help='a built raspi-aarch64 tree: start it on a raspi3b machine')
    ap.add_argument('--sd', help='with --raspi: the SD card image')
    ap.add_argument('--desktop-only', action='store_true', help='stop once the desktop is reached')
    ap.add_argument('--tests', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--accel', default='tcg')
    ap.add_argument('--boot-timeout', type=int, default=300)
    ap.add_argument('--run-timeout', type=int, default=300)
    ap.add_argument('--summary', help='append a Markdown summary to this file')
    ap.add_argument('--title', default='Test of the started system', help='heading of the summary')
    ap.add_argument('--disk', type=int, default=0, help='size in MB of an empty second hard disk')
    ap.add_argument('--attach', help='an existing disk image to use as the second hard disk')
    ap.add_argument('--pictures', type=int, default=0, metavar='SECONDS',
                    help='keep a picture of the screen this often while the script runs')
    ap.add_argument('--attach-too', help='another existing disk image; all drives are then on SATA')
    ap.add_argument('--memory', type=int, default=2048)
    ap.add_argument('--nic', help='a network card on QEMU user networking, e.g. rtl8139')
    ap.add_argument('--input-image', help='a disk image in place of the tests CD (it stays; the tests are on it)')
    ap.add_argument('--command', default='execute testinput:run', help='what is typed into the Shell (lower case: capitals may not get through)')
    ap.add_argument('--host-hook', help='a command run on this machine when the script creates RESULTS:hostN (N is its argument)')
    a = ap.parse_args()
    if not a.iso and not (a.raspi and a.sd):
        ap.error('--iso, or --raspi with --sd, is needed')

    os.makedirs(a.out, exist_ok=True)
    disk = os.path.join(a.out, 'results.img')
    cd = os.path.join(a.out, 'input.iso')
    sockdir = tempfile.mkdtemp(prefix='qmp')     # socket paths must stay short
    sock = os.path.join(sockdir, 's')
    make_results_disk(disk)
    if a.input_image:
        cd = os.path.abspath(a.input_image)
    elif a.raspi:
        make_input_fat(a.tests, cd)
    else:
        make_input_iso(a.tests, cd)

    extra = []
    target = os.path.join(a.out, 'target.img')
    if a.disk:
        with open(target, 'wb') as f:
            f.truncate(a.disk * 1024 * 1024)
        extra = ['-drive', f'file={target},format=raw,if=ide,index=1']
    elif a.attach:
        extra = ['-drive', f'file={os.path.abspath(a.attach)},format=raw,if=ide,index=1']
    if a.attach_too:
        # The PC machine has no room for a fifth drive; on this one all are SATA.
        extra += ['-machine', 'q35', '-drive', f'file={os.path.abspath(a.attach_too)},format=raw,if=ide,index=4']
    if a.raspi:
        # The machine of the Raspberry Pi 3 B: four Cortex-A53, 1 GiB, the
        # system on the SD card, keyboard, tablet and the two media on USB.
        t = a.raspi
        args = ['qemu-system-aarch64', '-machine', 'raspi3b', '-smp', '4', '-m', '1024',
                '-kernel', os.path.join(t, 'aros-aarch64-raspi.img'),
                '-initrd', os.path.join(t, 'aros-aarch64-bsp.rom'),
                '-dtb', os.path.join(t, 'bcm2710-rpi-3-b.dtb'),
                '-drive', f'file={a.sd},format=raw,if=sd',
                '-device', 'usb-kbd', '-device', 'usb-tablet', '-display', 'none',
                '-serial', 'file:' + os.path.join(a.out, 'serial.log'),
                '-serial', 'file:' + os.path.join(a.out, 'serial-aux.log'),
                '-qmp', f'unix:{sock},server=on,wait=off',
                '-drive', f'file={disk},format=raw,if=none,id=results', '-device', 'usb-storage,drive=results',
                '-drive', f'file={cd},format=raw,if=none,id=input,readonly=on', '-device', 'usb-storage,drive=input']
    else:
        args = ['qemu-system-x86_64', '-accel', a.accel, '-m', str(a.memory), '-smp', '2',
                '-vga', 'std', '-display', 'none', '-serial', 'file:' + os.path.join(a.out, 'serial.log'),
                '-qmp', f'unix:{sock},server=on,wait=off',
                '-drive', f'file={a.iso},format=raw,if=ide,index=2,media=cdrom,readonly=on',
                '-drive', f'file={disk},format=raw,if=ide,index=0',
                '-drive', (f'file={cd},format=raw,if=ide,index=3' if a.input_image
                           else f'file={cd},format=raw,if=ide,index=3,media=cdrom,readonly=on'),
                '-boot', 'd'] + extra
        if a.nic:
            args += ['-nic', f'user,model={a.nic}']   # QEMU's user network, 10.0.2.2 is this machine
    qemu = subprocess.Popen(args)
    q = Qmp(sock)
    report = {'booted': False, 'finished': False, 'boot_seconds': None, 'restarts': 0, 'checks': []}

    picture = {'hash': None}
    desktop_checks = []

    def wait_for_desktop(least=40):
        # The desktop counts as started when the picture has stopped changing.
        start = time.time(); last = None; same = 0
        while time.time() - start < a.boot_timeout:
            time.sleep(10)
            h = q.shot(os.path.join(a.out, 'boot.ppm'))
            same = same + 1 if h is not None and h == last else 0
            last = h
            if same >= 2 and time.time() - start >= least:
                picture['hash'] = h
                return int(time.time() - start)
        return None

    def answer_requesters():
        # A filesystem cut in the middle of a write asks for an "Ok" before
        # the start goes on, and SFS asks more than once ("unfinished
        # transaction", then "will now be re-applied"). Left Amiga-V answers
        # a requester; it is sent until the settled picture stops changing.
        before = None
        for _ in range(6):
            if wait_for_desktop(20) is None:
                return False
            if picture['hash'] == before:
                return True
            before = picture['hash']
            q.keys('meta_l', 'v')
        return True

    signals = {'host': 1, 'keys': 1}

    def serve_signals():
        # The script's requests to this machine: a host hook, or keys.
        if a.host_hook and results_has(disk, f"host{signals['host']}"):
            n = signals['host']; signals['host'] += 1
            subprocess.run(f'{a.host_hook} {n}', shell=True)
        if results_has(disk, f"keys{signals['keys']}"):
            n = signals['keys']; time.sleep(1)
            r = subprocess.run(['mtype', '-i', f'{disk}@@{PART_OFFSET}', f'::keys{n}'], capture_output=True, text=True)
            names = r.stdout.split()
            if names:
                signals['keys'] += 1
                for name in names:
                    q.keys(*name.split('+'))
                    time.sleep(0.5)

    def run_script(marker):
        # Returns 'done', 'reboot' or None. The marker is a file the script
        # creates as soon as it runs; typing is repeated once if it is absent.
        for attempt in (1, 2):
            q.keys('meta_r', 'w')              # Wanderer: open a Shell
            time.sleep(6)
            q.type(a.command + '\n')
            waited = 0; began = pictured = time.time()
            while waited < a.run_timeout:
                time.sleep(0.2); waited += 0.25
                serve_signals()
                if a.pictures and time.time() - pictured >= a.pictures:
                    pictured = time.time()
                    q.shot(os.path.join(a.out, f'run-{int(pictured - began):05d}s.ppm'))
                if results_has(disk, 'done'):
                    return 'done'
                if results_has(disk, f"reboot{report['restarts'] + 1}"):
                    return 'reboot'
                if attempt == 1 and waited >= 30 and not results_has(disk, marker):
                    break
            else:
                return None
        return None

    try:
        seconds = wait_for_desktop()
        if seconds is not None:
            report['booted'] = True
            report['boot_seconds'] = seconds
            q.shot(os.path.join(a.out, 'desktop.ppm'))
            if a.desktop_only or a.raspi:
                # The desktop must look like one.
                seen, why = looks_like_desktop(os.path.join(a.out, 'desktop.ppm'))
                report['desktop_picture'] = why
                desktop_checks.append({'result': 'PASS' if seen else 'FAIL',
                                       'name': f'the picture is a Wanderer desktop ({why})'})
            if a.desktop_only:
                # And must answer: Right Amiga-W asks Wanderer for a Shell
                # window, which changes the picture.
                q.keys('meta_r', 'w')
                time.sleep(15)
                after = q.shot(os.path.join(a.out, 'shell.ppm'))
                desktop_checks.append({'result': 'PASS' if after and after != picture['hash'] else 'FAIL',
                                       'name': 'Wanderer opens a Shell on Right Amiga-W'})
            while not a.desktop_only:
                marker = 'started' if not report['restarts'] else f"started{report['restarts']}"
                outcome = run_script(marker)
                if outcome == 'done':
                    report['finished'] = True
                if outcome != 'reboot' or report['restarts'] >= 5:
                    break
                report['restarts'] += 1
                q.cmd('system_reset')          # at once: a test may ask for it mid-write
                if wait_for_desktop() is None or not answer_requesters():
                    break
            time.sleep(5)
        q.shot(os.path.join(a.out, 'end.ppm'))
    finally:
        try: q.cmd('quit')
        except Exception: pass
        qemu.wait(timeout=30)
        shutil.rmtree(sockdir, ignore_errors=True)

    files = os.path.join(a.out, 'files')
    os.makedirs(files, exist_ok=True)
    subprocess.run(['mcopy', '-n', '-s', '-i', f'{disk}@@{PART_OFFSET}', '::*', files], capture_output=True)
    report['checks'] = read_checks(files)
    # Every check the tests drawer names in its "expected" file must have
    # reported, so a script that stops early cannot pass on what it wrote.
    try:
        with open(os.path.join(a.tests, 'expected')) as f:
            expected = [l.strip() for l in f if l.strip() and not l.startswith('#')]
    except FileNotFoundError:
        expected = []
    reported = {c['name'].split()[0] for c in report['checks']}
    for name in expected:
        if name not in reported:
            report['checks'].append({'result': 'FAIL', 'name': f'{name} (did not report)'})
    if a.desktop_only or desktop_checks:
        report['checks'][:0] = [{'result': 'PASS' if report['booted'] else 'FAIL', 'name': 'desktop reached'}] + desktop_checks
    for name in ('results.img', 'target.img') + (() if a.input_image else ('input.iso',)):
        try: os.remove(os.path.join(a.out, name))
        except OSError: pass
    with open(os.path.join(a.out, 'report.json'), 'w') as f:
        json.dump(report, f, indent=1)

    failed = [c['name'] for c in report['checks'] if c['result'] == 'FAIL']
    if a.summary:
        with open(a.summary, 'a') as f:
            f.write(f'### {a.title}\n'
                    f'- accelerator: {a.accel}\n'
                    f"- desktop reached: {report['booted']} ({report['boot_seconds']} s)\n"
                    f"- restarts asked for by the script: {report['restarts']}\n"
                    f"- test script finished: {report['finished']}\n\n"
                    '| Check | Result |\n|---|---|\n')
            for c in report['checks']:
                f.write(f"| {c['name']} | {c['result']} |\n")
    print(f"started: {report['booted']} ({report['boot_seconds']} s), script finished: {report['finished']}, "
          f"checks: {len(report['checks'])}, failed: {len(failed)}")
    for c in report['checks']:
        print(f"  {c['result']} {c['name']}")
    ok = report['booted'] and (a.desktop_only or report['finished']) and report['checks'] and not failed
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
