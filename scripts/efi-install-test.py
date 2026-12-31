#!/usr/bin/env python3
"""Exercise InstallAROS under UEFI on a disposable q35 disk. See docs/testing.md."""
import argparse
import importlib.util
from pathlib import Path
import struct
import subprocess
import tempfile
import time
from contextlib import contextmanager

spec = importlib.util.spec_from_file_location('guest', Path(__file__).with_name('guest-test.py'))
gt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gt)


@contextmanager
def machine(a, work, disk, live):
    sock = str(work / 'qmp')
    cmd = ['qemu-system-x86_64', '-machine', 'q35,i8042=off', '-accel', 'tcg',
           '-cpu', 'Haswell-noTSX', '-m', '2048', '-smp', '2', '-vga', 'std',
           '-display', 'none', '-net', 'none', '-qmp', f'unix:{sock},server=on,wait=off',
           '-drive', f'if=pflash,format=raw,readonly=on,file={a.uefi}',
           '-device', 'qemu-xhci,id=u', '-device', 'usb-kbd,bus=u.0,usb_version=2',
           '-device', 'usb-tablet,bus=u.0', '-drive', f'if=none,id=sys,format=raw,file={disk}',
           '-device', 'ide-hd,bus=ide.0,drive=sys,bootindex=1']
    if live:
        cmd += ['-device', 'usb-bot,id=bot,bus=u.0',
                '-drive', f'if=none,id=cd,format=raw,media=cdrom,readonly=on,file={a.iso}',
                '-device', 'scsi-cd,bus=bot.0,drive=cd,bootindex=0', '-device', 'ide-cd,bus=ide.2']
    else:
        cmd += ['-drive', f'if=none,id=res,format=raw,file={work}/results.img',
                '-device', 'ide-hd,drive=res,bus=ide.1',
                '-drive', f'if=none,id=tests,format=raw,media=cdrom,readonly=on,file={work}/tests.iso',
                '-device', 'ide-cd,drive=tests,bus=ide.2']
    vm = subprocess.Popen(cmd)
    try:
        q = gt.Qmp(sock)
        q.s.settimeout(30)
        yield q
    finally:
        vm.terminate()
        try:
            vm.wait(15)
        except subprocess.TimeoutExpired:
            vm.kill()
            vm.wait()


def shell(q, out, stage):
    for _ in range(26):
        q.keys('home')
        time.sleep(1)
    q.shot(str(out / (stage + '-menu.ppm')))
    q.keys('down')  # framebuffer, 800x600
    time.sleep(1)
    q.keys('ret')
    time.sleep(48)
    q.shot(str(out / (stage + '-desktop.ppm')))
    q.keys('meta_r', 'w')
    time.sleep(6)


def esp_offset(disk):
    # Only inspect the GPT just created by C:Partition in this test.
    with disk.open('rb') as f:
        f.seek(512)
        header = f.read(512)
        if header[:8] != b'EFI PART':
            raise ValueError('missing GPT')
        table, count, size = struct.unpack_from('<QII', header, 72)
        for i in range(min(count, 128)):
            f.seek(512 * table + size * i)
            entry = f.read(128)
            if entry[:16] == bytes.fromhex('28732ac11ff8d211ba4b00a0c93ec93b'):
                return struct.unpack_from('<Q', entry, 32)[0] * 512
    raise ValueError('missing ESP')


def install(a, work, disk):
    with machine(a, work, disk, True) as q:
        shell(q, a.out, 'live')
        for c in 'c:partition ahci.device 0 syssize=6000 sysname=dh0 systype=sfs bootsize=100 boottype=fat32 scheme=gpt\n':
            q.keys('equal') if c == '=' else q.type(c)
        time.sleep(2)
        q.keys('y')
        q.keys('ret')
        time.sleep(8)
        offset = esp_offset(disk)
        q.cmd('system_reset')
        shell(q, a.out, 'partitioned')
        q.type('sys:tools/installaros\n')
        time.sleep(7)
        for _ in range(4):
            q.keys('p')
            time.sleep(4)
        # Select Format it on the new EFI partition via the USB tablet.
        xy = [('x', 308, 44, 800), ('y', 363, 33, 600)]
        q.cmd('input-send-event', events=[
            {'type': 'abs', 'data': {'axis': axis, 'value': int((pos + shift) * 32767 / (1.11 * total))}}
            for axis, pos, shift, total in xy])
        time.sleep(1)
        for down in (True, False):
            q.cmd('input-send-event', events=[{'type': 'btn', 'data': {'button': 'left', 'down': down}}])
            time.sleep(.5)
        q.shot(str(a.out / 'format.ppm'))
        q.keys('p')
        time.sleep(4)
        q.keys('p')
        time.sleep(a.install_wait)
        q.shot(str(a.out / 'installed.ppm'))
        q.keys('p')
        time.sleep(6)
        q.type('copy dh0:system/apkg/finish.log efi:finish.log\n')
        time.sleep(8)
        q.shot(str(a.out / 'post.ppm'))
    esp = f'{disk}@@{offset}'
    log = a.out / 'finish.log'
    subprocess.run(['mcopy', '-i', esp, '::finish.log', log], check=True)
    if b'Finished: apkg manages' not in log.read_bytes():
        raise ValueError('InstallAROS completed without finishing apkg')
    # A cached ESP kernel would hide a stale boot after an update.
    subprocess.run(['mren', '-i', esp, '::boot', '::boot-off'], check=True)


def check(a, work, disk):
    tests = work / 'tests'
    tests.mkdir()
    (tests / 'run').write_text("""FailAt 21
Stack 8388608
If EXISTS SYS:System/apkg/finished
  C:apkg >RESULTS:verify.txt verify SYS: aros-base --strict
  If $RC EQ 0 VAL
    Echo >RESULTS:passed yes
  EndIf
EndIf
Echo >RESULTS:done done
""")
    gt.make_input_iso(str(tests), str(work / 'tests.iso'))
    results = str(work / 'results.img')
    gt.make_results_disk(results)
    with machine(a, work, disk, False) as q:
        shell(q, a.out, 'disk')
        q.type('execute testinput:run\n')
        for _ in range(120):
            time.sleep(3)
            if gt.results_has(results, 'done'):
                break
        q.shot(str(a.out / 'verification.ppm'))
    subprocess.run(['mcopy', '-i', f'{results}@@{gt.PART_OFFSET}', '::verify.txt', a.out], check=True)
    if not gt.results_has(results, 'passed') or not gt.results_has(results, 'done'):
        raise ValueError('the installed system did not pass strict verification')
    print('PASS EFI install, Finish, disk boot without ESP /boot and strict aros-base verification')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('iso', 'uefi', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--keep-disk', action='store_true',
                        help='keep disk.img in the new output directory for update tests (ESP boot is renamed boot-off)')
    parser.add_argument('--install-wait', type=int, default=180)
    args = parser.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=args.out) as temp:
        folder = Path(temp)
        hd = folder / 'disk.img'
        with hd.open('xb') as f:
            f.truncate(8 * 1024**3)
        install(args, folder, hd)
        check(args, folder, hd)
        if args.keep_disk:
            hd.rename(args.out / 'disk.img')
