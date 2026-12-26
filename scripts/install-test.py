#!/usr/bin/env python3
"""Installs AROS from a boot ISO onto an empty hard disk with InstallAROS,
starts the installed system from the disk, installs once more over it and
starts it again.

    install-test.py --iso aros.iso --out results [--accel kvm]
                    [--disk-bus ide|sata] [--summary summary.md]

InstallAROS is started from a Shell and driven from the keyboard: P is the
shortcut of its Proceed button, and every page is left at its defaults. The
first pass creates the partitions and restarts the machine, the second one
copies the system. The installed disk is then started without the CD and
tests/installed/run runs on it; it leaves a file on the system partition.
The second installation formats that partition, and tests/reinstalled/run
checks that the file is gone and the system still starts.

A picture of every installer page is kept in the output drawer.

--disk-bus usb installs on a USB stick: it is the only disk, and usbscsi.device
is chosen with the mouse on the installer's drive page.

--disk-bus sata starts a q35 machine, whose disks and CD drives are on its
built-in AHCI (SATA) controller; the default is the IDE controller of the
pc machine.

Exit code 0: both installations started from the disk and no check failed.

    install-test.py --from-disk stick.img [--stick-bus ide|usb] --install-only
                    --keep-disk disk.img --out results

installs from an installed system (kept by --keep-disk) instead of an ISO, as
a USB stick made with InstallAROS installs a computer. The computer starts
from it; the new disk is ata.device unit 0. Make the stick itself with

    install-test.py --iso aros.iso --disk-bus usb --install-only
                    --keep-disk stick.img --out results

because InstallAROS names a USB system "AROS Live Drive" and DU0. A stick
installed as an IDE disk is called AROS, like the new system, and InstallAROS
then offers the stick itself as the disk to install on.

    install-test.py --run-on-disk disk.img --tests-input DIR --name NAME --out results

starts an installed disk kept by --keep-disk and runs DIR/run on it, with the
other files of DIR beside it on the CD. Exit code 0: the script finished and
no check failed.
"""
import argparse, importlib.util, json, os, shutil, struct, subprocess, sys, tempfile, time

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('guest_test', os.path.join(here, 'guest-test.py'))
gt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gt)


class Machine:
    def __init__(self, a, name, drives, boot, devices=()):
        self.a = a
        self.sockdir = tempfile.mkdtemp(prefix='qmp')
        sock = os.path.join(self.sockdir, 's')
        args = ['qemu-system-x86_64', '-machine', 'q35' if a.disk_bus == 'sata' else 'pc',
                '-accel', a.accel, '-m', str(a.memory), '-smp', '2',
                '-vga', 'std', '-display', 'none',
                '-serial', 'file:' + os.path.join(a.out, f'serial-{name}.log'),
                '-qmp', f'unix:{sock},server=on,wait=off', '-boot', boot]
        if getattr(a, 'nic', None):
            args += ['-nic', f'user,model={a.nic}']   # QEMU's user network, 10.0.2.2 is this machine
        for d in drives:
            args += ['-drive', d]
        args += devices
        self.qemu = subprocess.Popen(args)
        self.q = gt.Qmp(sock)
        self.name = name
        self.shots = 0
        self.pictured = 0

    def pictures(self, seconds):
        # A picture now and then while a long step runs, for a person to look at.
        if self.a.pictures and seconds - self.pictured >= self.a.pictures:
            self.pictured = seconds
            self.shot(f'at-{int(seconds):05d}s')

    def shot(self, label=None):
        if label:
            self.shots += 1
            path = os.path.join(self.a.out, f'{self.name}-{self.shots:02d}-{label}.ppm')
        else:
            path = os.path.join(self.a.out, 'now.ppm')
        return self.q.shot(path)

    def click(self, x, y):
        # With the USB tablet of --disk-bus usb. AROS spreads the tablet over
        # ten ninths of the screen, so its edges are out of reach by a twentieth.
        def axis(name, at, size):
            return {'type': 'abs', 'data': {'axis': name, 'value': int((0.05 + 0.9 * at / size) * 32767)}}
        w, h, _ = gt.read_ppm(self.picture_now())
        self.q.cmd('input-send-event', events=[axis('x', x, w), axis('y', y, h)])
        time.sleep(0.5)
        for down in (True, False):
            self.q.cmd('input-send-event', events=[{'type': 'btn', 'data': {'button': 'left', 'down': down}}])
            time.sleep(0.2)
        time.sleep(1.5)

    def picture_now(self):
        self.shot()
        return os.path.join(self.a.out, 'now.ppm')

    def choose_usb(self):
        # The drive button, three steps of the type from ahci.device (offered
        # when there is no disk) to usbscsi.device, Accept.
        for x, y in ((515, 233), (499, 275), (499, 275), (499, 275), (200, 480)):
            self.click(x, y)
        self.shot('drive-chosen')

    def settle(self, every=3, same=2, least=0, limit=120):
        # True once the picture has stayed the same for `same` looks in a row.
        start = time.time(); last = None; count = 0
        self.pictured = 0
        while time.time() - start < limit:
            time.sleep(every)
            h = self.shot()
            self.pictures(time.time() - start)
            count = count + 1 if h == last else 0
            last = h
            if count >= same and time.time() - start >= least:
                return True
        return False

    def desktop(self):
        return self.settle(every=10, same=2, least=40, limit=self.a.boot_timeout)

    def shell(self, command):
        self.q.keys('meta_r', 'w')             # Wanderer: open a Shell
        time.sleep(6)
        self.q.type(command + '\n')

    def proceed(self, label, **wait):
        self.q.keys('p')
        ok = self.settle(**wait)
        self.shot(label)
        return ok

    def stop(self):
        try: self.q.cmd('quit')
        except Exception: pass
        self.qemu.wait(timeout=30)
        shutil.rmtree(self.sockdir, ignore_errors=True)


def has_partition(disk):
    with open(disk, 'rb') as f:
        sector = f.read(512)
    if sector[510:512] != b'\x55\xaa':
        return False
    return any(sector[446 + 16 * i + 4] for i in range(4))


def has_boot_code(disk):
    # GRUB's first part: InstallAROS writes it last, after the files.
    with open(disk, 'rb') as f:
        return any(f.read(440))


def copy_system(m, disk):
    # From the first installer page to the end of the copying.
    m.shell(m.a.installer)
    ok = m.settle(limit=60)
    m.shot('welcome')
    for page in ('page-2', 'page-3', 'page-4', 'page-5', 'ready'):
        ok = m.proceed(page) and ok
    # The post-install step of a large distribution copies and checks for
    # minutes without anything changing on the screen.
    ok = m.proceed('installed', every=10, same=m.a.install_quiet // 10, least=20, limit=m.a.install_timeout) and ok
    m.q.keys('p')                              # leave the installer
    time.sleep(8)
    m.shot('after')
    return ok and has_boot_code(disk)


def results_text(disk, name):
    r = subprocess.run(['mtype', '-i', f'{disk}@@{gt.PART_OFFSET}', f'::{name}'], capture_output=True)
    return r.stdout.decode('latin-1') if r.returncode == 0 else ''


class StepWatch:
    """Steps a guest script marks in RESULTS:steps.txt with lines "begin NAME"
    and "end NAME" (tests/tools/step). A step still open after the limit for
    its kind (the part of NAME before the first '-') is reported, with a
    picture, and the run stops there. Times are measured on this machine."""

    def __init__(self, spec):
        self.limits = {}
        for part in filter(None, (spec or '').split(',')):
            k, v = part.split('=')
            self.limits[k.strip()] = int(v)
        self.seen = {}

    def overdue(self, disk):
        if not self.limits:
            return None
        now = time.time()
        open_steps = []
        for line in results_text(disk, 'steps.txt').splitlines():
            w = line.split()
            if len(w) >= 2 and w[0] in ('begin', 'end'):
                self.seen.setdefault((w[0], w[1]), now)
                if w[0] == 'begin':
                    open_steps.append(w[1])
                elif w[1] in open_steps:
                    open_steps.remove(w[1])
        for s in open_steps:
            limit = self.limits.get(s.split('-')[0])
            if limit and now - self.seen[('begin', s)] > limit:
                return s, limit
        return None


def make_input_disk(tests, path, mb=1024):
    # The tests on a FAT hard disk (volume TESTINPUT) for a machine without
    # an ATAPI drive: one partition at 1 MiB, like the results disk.
    size = mb * 1024 * 1024
    with open(path, 'wb') as f:
        f.truncate(size)
        first = gt.PART_OFFSET // 512
        entry = struct.pack('<B3sB3sII', 0, b'\xfe\xff\xff', 0x0c, b'\xfe\xff\xff', first, size // 512 - first)
        f.seek(446); f.write(entry); f.seek(510); f.write(b'\x55\xaa')
    subprocess.run(['mformat', '-i', f'{path}@@{gt.PART_OFFSET}', '-F', '-v', 'TESTINPUT', '::'], check=True)
    kids = sorted(os.listdir(tests))
    if kids:
        subprocess.run(['mcopy', '-s', '-b', '-i', f'{path}@@{gt.PART_OFFSET}', *[os.path.join(tests, k) for k in kids], '::'],
                       check=True, capture_output=True)


def drive(a, path, index, extra=''):
    return f'file={path},format=raw,if=ide,index={index}{extra}'


def stick(path, bus):
    # An installed system the machine starts from, beside the disks it has.
    back = ['-drive', f'if=none,id=stick,format=raw,file={path}']
    if bus == 'usb':
        return back + ['-device', 'usb-ehci,id=usb', '-device', 'usb-storage,bus=usb.0,drive=stick,bootindex=0']
    return back + ['-device', 'ide-hd,bus=ide.0,unit=1,drive=stick,bootindex=0']


def run_guest(a, name, tests, hd, checks):
    # Starts the disk without the boot CD and runs a guest script on it.
    out = os.path.join(a.out, name)
    os.makedirs(out, exist_ok=True)
    results = os.path.join(a.out, 'results.img')
    cd = os.path.join(a.out, 'input.iso')
    gt.make_results_disk(results)
    gt.make_input_iso(tests, cd)
    # Where each disk goes (IDE index 0 primary master, 1 primary slave,
    # 2 secondary master, 3 secondary slave):
    #   default  results 1, tests CD 2, extra disk 3 (behind the CD)
    #   primary  extra disk 1, results 3 (--extra-disk-primary)
    #   swap     extra disk 2, tests CD 3 (the CD behind the disk)
    #   noatapi  no CD drive: the tests on a FAT hard disk at 2, extra disk 3
    layout = 'primary' if a.extra_disk_primary else a.layout
    ri, ci, ei = {'default': (1, 2, 3), 'primary': (3, 2, 1), 'swap': (1, 3, 2), 'noatapi': (1, 2, 3)}[layout]
    if layout == 'noatapi':
        make_input_disk(tests, cd)
        tests_drive = drive(a, cd, ci)
    else:
        tests_drive = drive(a, cd, ci, ',media=cdrom,readonly=on')
    drives = [drive(a, hd, 0), drive(a, results, ri), tests_drive]
    if a.extra_disk:
        # A fourth disk that stays from run to run.
        drives.append(drive(a, os.path.abspath(a.extra_disk), ei))
    m = Machine(a, name, drives, 'c')
    started = finished = False
    restarts = 0
    watch = StepWatch(a.step_timeouts)
    stuck = None

    def answer_requesters():
        # A filesystem cut in the middle of a write asks for an "Ok" before
        # the start goes on, maybe more than once; Left Amiga-V answers.
        before = None
        for _ in range(6):
            if not m.settle(every=10, same=2, least=20, limit=a.boot_timeout):
                return False
            now = m.shot()
            if now == before:
                return True
            before = now
            m.q.keys('meta_l', 'v')
        return True

    try:
        started = m.desktop()
        m.shot('desktop')
        while started:
            # A script that needs a reset creates RESULTS:reboot1 (then
            # reboot2, ...); the machine is reset at once, in the middle of
            # whatever the guest is doing, and the script starts again.
            marker = 'started' if not restarts else f'started{restarts}'
            reboot = False
            for attempt in (1, 2):
                m.shell('execute testinput:run')
                waited = 0
                while waited < a.run_timeout and not finished:
                    time.sleep(0.25); waited += 0.25
                    finished = gt.results_has(results, 'done')
                    if int(waited * 4) % 20 == 0:
                        stuck = watch.overdue(results)
                        if stuck:
                            m.shot(f'step-timeout-{stuck[0]}')
                            break
                    if gt.results_has(results, f'reboot{restarts + 1}'):
                        reboot = True
                        break
                    if attempt == 1 and waited >= 30 and not gt.results_has(results, marker):
                        break
                if finished or reboot or stuck or gt.results_has(results, marker):
                    break
            if stuck or not reboot or restarts >= a.max_restarts:
                break
            restarts += 1
            m.q.cmd('system_reset')
            m.shot(f'reset{restarts}')
            if a.reset_wait and gt.results_has(results, f'envwant{restarts}'):
                # What GRUB shows and what starts after it.
                for t in range(15):
                    time.sleep(2)
                    m.shot(f'boot{restarts}-{t:02d}')
                # Something else starts first after this reset (an update
                # environment) and says when it is done; the system follows.
                waited = 0
                while waited < 600 and not gt.results_has(results, f'{a.reset_wait}{restarts}'):
                    time.sleep(5); waited += 5
                m.shot(f'{a.reset_wait}{restarts}')
            if not m.desktop() or not answer_requesters():
                checks.append({'result': 'FAIL', 'name': f'{name}: restart {restarts} reached the desktop within {a.boot_timeout} s'})
                m.shot(f'restart{restarts}-no-desktop')
                break
            m.shot(f'after-reset{restarts}')
        if started:
            time.sleep(8)                      # let the filesystem write its cache
            m.shot('end')
    finally:
        try:
            m.shot('last')                     # whatever the screen shows when the run ends
        except Exception:
            pass
        m.stop()
    subprocess.run(['mcopy', '-n', '-s', '-i', f'{results}@@{gt.PART_OFFSET}', '::*', out],
                   capture_output=True)
    checks.append({'result': 'PASS' if started else 'FAIL', 'name': f'{name}: desktop reached from the hard disk'})
    checks.append({'result': 'PASS' if finished else 'FAIL', 'name': f'{name}: test script finished'})
    if stuck:
        checks.append({'result': 'FAIL', 'name': f'{name}: step {stuck[0]} did not end within {stuck[1]} s'})
    if restarts:
        checks.append({'result': 'PASS', 'name': f'{name}: machine reset {restarts} times as the script asked'})
    found = gt.read_checks(out)
    for c in found:
        checks.append({'result': c['result'], 'name': f"{name}: {c['name']}"})
    # Every check the drawer's expected file names must have reported.
    try:
        with open(os.path.join(tests, 'expected')) as f:
            want = [l.strip() for l in f if l.strip() and not l.startswith('#')]
    except FileNotFoundError:
        want = []
    reported = {c['name'].split()[0] for c in found}
    for w in want:
        if w not in reported:
            checks.append({'result': 'FAIL', 'name': f'{name}: {w} (did not report)'})
    for path in (results, cd):
        os.remove(path)
    return started and finished


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--iso', help='the boot ISO; needed unless --run-on-disk')
    ap.add_argument('--from-disk', help='install from this installed system instead of an ISO')
    ap.add_argument('--stick-bus', choices=('ide', 'usb'), default='ide', help='how --from-disk is connected')
    ap.add_argument('--out', required=True)
    ap.add_argument('--accel', default='tcg')
    ap.add_argument('--tests', default=os.path.join(here, '..', 'tests'))
    ap.add_argument('--disk', type=int, default=4096, help='size of the hard disk in MB')
    ap.add_argument('--disk-bus', choices=('ide', 'sata', 'usb'), default='ide')
    ap.add_argument('--memory', type=int, default=2048)
    ap.add_argument('--nic', help='a network card on QEMU user networking, e.g. rtl8139')
    ap.add_argument('--extra-disk', help='with --run-on-disk: a disk image to attach as the fourth disk; made empty if missing')
    ap.add_argument('--extra-disk-mb', type=int, default=512)
    ap.add_argument('--layout', choices=('default', 'primary', 'swap', 'noatapi'), default='default',
                    help='with --run-on-disk: where the results disk, the tests medium and the extra disk go')
    ap.add_argument('--extra-disk-primary', action='store_true',
                    help='the extra disk as the primary slave (ATA unit 1), the results disk as the secondary slave')
    ap.add_argument('--reset-wait', help='with --run-on-disk: after reset N that the script announced with RESULTS:envwantN, wait for RESULTS:<this>N before the desktop')
    ap.add_argument('--boot-timeout', type=int, default=300)
    ap.add_argument('--install-timeout', type=int, default=1800)
    ap.add_argument('--install-quiet', type=int, default=30, metavar='SECONDS',
                    help='the installation is over once the picture has stayed the same this long')
    ap.add_argument('--run-timeout', type=int, default=300)
    ap.add_argument('--summary', help='append a Markdown summary to this file')
    ap.add_argument('--from-icon', dest='installer', action='store_const', default='sys:tools/installaros',
                    const='c:wbrun sys:tools/installaros', help='start InstallAROS as its icon does, without a console')
    ap.add_argument('--install-only', action='store_true', help='stop after the installation, without starting the disk')
    ap.add_argument('--pictures', type=int, default=0, metavar='SECONDS',
                    help='keep a picture of the screen this often during long steps of the installation')
    ap.add_argument('--keep-disk', metavar='PATH', help='move the installed disk here at the end')
    ap.add_argument('--run-on-disk', help='only start this installed disk and run --tests-input on it')
    ap.add_argument('--tests-input', help='drawer with run and the files it needs')
    ap.add_argument('--name', default='on-disk')
    ap.add_argument('--max-restarts', type=int, default=5,
                    help='with --run-on-disk: how many resets the script may ask for')
    ap.add_argument('--title', default='Installed system')
    ap.add_argument('--step-timeouts', help='with --run-on-disk: limits in seconds per kind of step the script marks, '
                    'e.g. format=180,copy=1200,flush=120,mount=60')
    ap.add_argument('--expect-no-start', action='store_true',
                    help='with --run-on-disk: the disk is damaged on purpose; pass when it does NOT reach the desktop')
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    if a.extra_disk and not os.path.exists(a.extra_disk):
        with open(a.extra_disk, 'wb') as f:
            f.truncate(a.extra_disk_mb * 1024 * 1024)
    if a.run_on_disk and a.expect_no_start:
        # A disk damaged on purpose: started alone, watched for the boot
        # timeout, pictures every 20 s; the desktop must not come.
        # A disk damaged on purpose. It counts as started only when a Shell
        # runs testinput:run from it (the screen may stay still on an error).
        results = os.path.join(a.out, 'results.img'); cd = os.path.join(a.out, 'input.iso')
        gt.make_results_disk(results); gt.make_input_iso(a.tests_input, cd)
        m = Machine(a, a.name, [drive(a, a.run_on_disk, 0), drive(a, results, 1),
                                drive(a, cd, 2, ',media=cdrom,readonly=on')], 'c')
        try:
            m.desktop()
            m.shot('screen')
            m.shell('execute testinput:run')
            ran = False
            for _ in range(60):
                time.sleep(1)
                if gt.results_has(results, 'started'):
                    ran = True
                    break
            m.shot('end')
        finally:
            m.stop()
        checks = [{'result': 'FAIL' if ran else 'PASS',
                   'name': f'{a.name}: the damaged disk does not start (no Shell script ran from it)'}]
        report(a, checks, a.title, True)
    if a.run_on_disk:
        checks = []
        run_guest(a, a.name, a.tests_input, a.run_on_disk, checks)
        report(a, checks, a.title, any(c['name'] == f'{a.name}: test script finished'
                                       and c['result'] == 'PASS' for c in checks))
    if bool(a.iso) == bool(a.from_disk):
        ap.error('either --iso or --from-disk is needed')
    hd = os.path.join(a.out, 'disk.img')
    with open(hd, 'wb') as f:
        f.truncate(a.disk * 1024 * 1024)
    live, devices = [drive(a, hd, 0)], []
    if a.from_disk:
        devices = stick(a.from_disk, a.stick_bus)
        source = 'installed system'
    else:
        if a.disk_bus == 'usb':
            live = []
            devices = ['-device', 'piix3-usb-uhci,id=mouse', '-device', 'usb-tablet,bus=mouse.0',
                       '-device', 'usb-ehci,id=usb', '-drive', f'if=none,id=new,format=raw,file={hd}',
                       '-device', 'usb-storage,bus=usb.0,drive=new']
        live.append(drive(a, a.iso, 2, ',media=cdrom,readonly=on'))
        source = 'boot ISO'
    checks = []

    def check(ok, name):
        checks.append({'result': 'PASS' if ok else 'FAIL', 'name': name})
        return ok

    def stages():
        m = Machine(a, 'install', live, 'd', devices)
        try:
            if not check(m.desktop(), f'install: desktop reached from the {source}'):
                return
            m.shell(m.a.installer)
            m.settle(limit=60)
            m.shot('welcome')
            m.proceed('drive')
            if a.disk_bus == 'usb':
                m.choose_usb()
            m.proceed('partitions-created')
            m.q.keys('p')                      # "Reboot AROS now"
            time.sleep(15)
            if a.disk_bus == 'usb':
                m.q.cmd('system_reset')        # the installer's own restart does not come here
            restarted = m.desktop()
            m.shot('desktop-after-partitioning')
            if not check(restarted and has_partition(hd), 'install: partitions created, system restarted'):
                return
            if not check(copy_system(m, hd), 'install: installer went through its pages and wrote the boot loader'):
                return
        finally:
            m.stop()
        if a.install_only:
            return
        if not run_guest(a, 'installed', os.path.join(a.tests, 'installed'), hd, checks):
            return
        m = Machine(a, 'reinstall', live, 'd', devices)
        try:
            if not check(m.desktop(), f'reinstall: desktop reached from the {source}'):
                return
            if not check(copy_system(m, hd), 'reinstall: installer went through its pages'):
                return
        finally:
            m.stop()
        run_guest(a, 'reinstalled', os.path.join(a.tests, 'reinstalled'), hd, checks)

    stages()
    if a.keep_disk:
        shutil.move(hd, a.keep_disk)
    else:
        os.remove(hd)
    report(a, checks, 'Installation on a hard disk with InstallAROS',
           any(c['name'] == 'reinstalled: test script finished' for c in checks) or
           a.install_only and len(checks) == 3 and all(c['result'] == 'PASS' for c in checks))


def report(a, checks, title, complete):
    try: os.remove(os.path.join(a.out, 'now.ppm'))
    except OSError: pass
    failed = [c['name'] for c in checks if c['result'] == 'FAIL']
    with open(os.path.join(a.out, 'report.json'), 'w') as f:
        json.dump({'complete': complete, 'checks': checks}, f, indent=1)
    if a.summary:
        with open(a.summary, 'a') as f:
            f.write(f'### {title}\n'
                    f'- accelerator: {a.accel}\n'
                    f'- disk controller: {a.disk_bus}\n'
                    f'- all stages ran: {complete}\n\n'
                    '| Check | Result |\n|---|---|\n')
            for c in checks:
                f.write(f"| {c['name']} | {c['result']} |\n")
    print(f'all stages ran: {complete}, checks: {len(checks)}, failed: {len(failed)}')
    for c in checks:
        print(f"  {c['result']} {c['name']}")
    sys.exit(0 if complete and not failed else 1)


if __name__ == '__main__':
    main()
