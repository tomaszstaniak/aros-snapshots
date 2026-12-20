#!/usr/bin/env python3
"""Starts an image as the only boot medium, attached as a USB stick or as
a CD, and records what happens: a picture of the screen every few seconds,
the serial log, and whether the desktop came. The image is not changed
(QEMU opens it read-only through a snapshot).

    usb-boot-probe.py --image aros.iso --as usb-xhci|usb-ehci|cd|ide \
                      --out results [--accel kvm] [--seconds 420]

When the screen settles, a Shell is opened and asked which volume is SYS:
and which devices are mounted (Assign, Info), the answers going to the
picture; nothing is written to the image.

Exit code 0: the probe ran (what it saw is in OUT/report.json).
"""
import argparse, json, os, subprocess, sys, tempfile, time, importlib.util

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('guest_test', os.path.join(here, 'guest-test.py'))
gt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--image', required=True)
    ap.add_argument('--as', dest='kind', choices=('usb-xhci', 'usb-ehci', 'cd', 'ide'), required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--accel', default='tcg')
    ap.add_argument('--seconds', type=int, default=420)
    ap.add_argument('--memory', type=int, default=2048)
    ap.add_argument('--uefi', help='OVMF firmware file: start through UEFI instead of the BIOS')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sockdir = tempfile.mkdtemp(prefix='qmp')
    sock = os.path.join(sockdir, 's')
    image = os.path.abspath(a.image)
    args = ['qemu-system-x86_64', '-machine', 'pc', '-accel', a.accel, '-m', str(a.memory), '-smp', '2',
            '-vga', 'std', '-display', 'none', '-serial', 'file:' + os.path.join(a.out, 'serial.log'),
            '-qmp', f'unix:{sock},server=on,wait=off']
    if a.uefi:
        args += ['-bios', a.uefi]
    if a.kind.startswith('usb'):
        args += ['-device', 'qemu-xhci,id=usb' if a.kind == 'usb-xhci' else 'usb-ehci,id=usb',
                 '-drive', f'if=none,id=stick,format=raw,file={image},snapshot=on',
                 '-device', 'usb-storage,bus=usb.0,drive=stick,bootindex=0']
    elif a.kind == 'cd':
        args += ['-drive', f'file={image},format=raw,media=cdrom,readonly=on,if=ide,index=2', '-boot', 'd']
    else:
        args += ['-drive', f'file={image},format=raw,if=ide,index=0,snapshot=on', '-boot', 'c']
    qemu = subprocess.Popen(args)
    q = gt.Qmp(sock)
    shots, last, same, settled_at = [], None, 0, None
    start = time.time()
    try:
        n = 0
        while time.time() - start < a.seconds:
            time.sleep(10)
            n += 1
            path = os.path.join(a.out, f'screen-{n:03d}.ppm')
            h = q.shot(path)
            shots.append({'t': int(time.time() - start), 'file': os.path.basename(path)})
            same = same + 1 if h == last else 0
            if h == last:
                os.remove(path); shots.pop()
            last = h
            if same >= 3 and settled_at is None:
                settled_at = int(time.time() - start)
                break
        desktop, why = (False, 'never settled')
        if settled_at is not None:
            q.shot(os.path.join(a.out, 'settled.ppm'))
            desktop, why = gt.looks_like_desktop(os.path.join(a.out, 'settled.ppm'))
            # Ask which volume is SYS: and what is mounted; answers stay on the screen.
            q.keys('meta_r', 'w'); time.sleep(8)
            q.type('assign sys: ; info\n'); time.sleep(12)
            q.shot(os.path.join(a.out, 'shell.ppm'))
    finally:
        try:
            q.cmd('quit')
        except Exception:
            qemu.kill()
        qemu.wait()
    for f in os.listdir(a.out):
        if f.endswith('.ppm'):
            p = os.path.join(a.out, f)
            with open(p[:-4] + '.png', 'wb') as out:
                subprocess.run(['pnmtopng', p], stdout=out)
            os.remove(p)
    report = {'image': os.path.basename(image), 'as': a.kind, 'uefi': bool(a.uefi), 'settled_after': settled_at,
              'desktop': bool(desktop), 'why': why, 'pictures': shots}
    with open(os.path.join(a.out, 'report.json'), 'w') as f:
        json.dump(report, f, indent=1)
    print(json.dumps({k: report[k] for k in ('as', 'uefi', 'settled_after', 'desktop', 'why')}))


if __name__ == '__main__':
    main()
