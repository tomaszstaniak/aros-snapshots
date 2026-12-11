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
--disk the machine gets one more, empty hard disk (ata.device unit 1);
--attach puts an existing disk image there instead and leaves it in place.

Exit code 0: the guest script finished and no check failed.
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


def results_has(disk, name):
    r = subprocess.run(['mdir', '-b', '-i', f'{disk}@@{PART_OFFSET}', f'::{name}'],
                       capture_output=True)
    return r.returncode == 0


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--iso', required=True)
    ap.add_argument('--tests', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--accel', default='tcg')
    ap.add_argument('--boot-timeout', type=int, default=300)
    ap.add_argument('--run-timeout', type=int, default=300)
    ap.add_argument('--summary', help='append a Markdown summary to this file')
    ap.add_argument('--title', default='Test of the started system', help='heading of the summary')
    ap.add_argument('--disk', type=int, default=0, help='size in MB of an empty second hard disk')
    ap.add_argument('--attach', help='an existing disk image to use as the second hard disk')
    ap.add_argument('--memory', type=int, default=2048)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    disk = os.path.join(a.out, 'results.img')
    cd = os.path.join(a.out, 'input.iso')
    sockdir = tempfile.mkdtemp(prefix='qmp')     # socket paths must stay short
    sock = os.path.join(sockdir, 's')
    make_results_disk(disk)
    make_input_iso(a.tests, cd)

    extra = []
    target = os.path.join(a.out, 'target.img')
    if a.disk:
        with open(target, 'wb') as f:
            f.truncate(a.disk * 1024 * 1024)
        extra = ['-drive', f'file={target},format=raw,if=ide,index=1']
    elif a.attach:
        extra = ['-drive', f'file={os.path.abspath(a.attach)},format=raw,if=ide,index=1']
    qemu = subprocess.Popen([
        'qemu-system-x86_64', '-accel', a.accel, '-m', str(a.memory), '-smp', '2',
        '-vga', 'std', '-display', 'none', '-serial', 'file:' + os.path.join(a.out, 'serial.log'),
        '-qmp', f'unix:{sock},server=on,wait=off',
        '-drive', f'file={a.iso},format=raw,if=ide,index=2,media=cdrom,readonly=on',
        '-drive', f'file={disk},format=raw,if=ide,index=0',
        '-drive', f'file={cd},format=raw,if=ide,index=3,media=cdrom,readonly=on',
        '-boot', 'd'] + extra)
    q = Qmp(sock)
    report = {'booted': False, 'finished': False, 'boot_seconds': None, 'restarts': 0, 'checks': []}

    picture = {'hash': None}

    def wait_for_desktop(least=40):
        # The desktop counts as started when the picture has stopped changing.
        start = time.time(); last = None; same = 0
        while time.time() - start < a.boot_timeout:
            time.sleep(10)
            h = q.shot(os.path.join(a.out, 'boot.ppm'))
            same = same + 1 if h == last else 0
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

    def run_script(marker):
        # Returns 'done', 'reboot' or None. The marker is a file the script
        # creates as soon as it runs; typing is repeated once if it is absent.
        for attempt in (1, 2):
            q.keys('meta_r', 'w')              # Wanderer: open a Shell
            time.sleep(6)
            q.type('execute testinput:run\n')
            waited = 0
            while waited < a.run_timeout:
                time.sleep(0.2); waited += 0.25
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
            while True:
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
    try:
        with open(os.path.join(files, 'results.txt'), errors='replace') as f:
            for line in f:
                parts = line.split(None, 1)
                if len(parts) == 2 and parts[0] in ('PASS', 'FAIL'):
                    report['checks'].append({'result': parts[0], 'name': parts[1].strip()})
    except FileNotFoundError:
        pass
    for name in ('results.img', 'input.iso', 'target.img'):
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
    ok = report['booted'] and report['finished'] and report['checks'] and not failed
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
