#!/usr/bin/env python3
"""Writes the guest script (run) and its check list (expected) of the store
test: an application and a system package installed and updated five
times, the store measured after every step, rollback before and after
apkg prune, repair after prune, and an installation interrupted by a
reset at a known point (as soon as apkg has written its decision), recovered with the volume full and then with space.

    make-test.py VERSIONS OUT-DRAWER

Roots on Store: (a 1000 MB SFS partition on the second disk): apps
(application app), sys (system package sysdemo), rec (package many).
testinput holds chan1..chanN (cumulative channels), chanrec, policy.json,
settings (SetEnv chan ID), apkg, confirm, du, fill, unfill. A system
package's transaction cannot be rolled back (by design); that refusal is
checked.
"""
import sys
from pathlib import Path

n, out = int(sys.argv[1]), Path(sys.argv[2])
A = 'testinput:apkg'
L, E = [], []


def check(line, name):
    L.append(f'Echo "{line}" >>RESULTS:results.txt')
    E.append(name)


def measure(label):
    L.append(f'testinput:du Store: >RESULTS:du-{label}.txt')
    L.append(f'Info Store: >RESULTS:info-{label}.txt')


L += ['; The store over many updates, prune, rollback, repair, and a recovery',
      '; that is really needed. Written by tests/store/make-test.py.',
      'FailAt 21', 'Stack 8388608',
      'If EXISTS RESULTS:reboot2', '  Skip after2', 'EndIf',
      'If EXISTS RESULTS:reboot1', '  Skip after1', 'EndIf',
      'Echo "started" >RESULTS:started',
      'Partition DEVICE=ata.device UNIT=1 SYSSIZE=1000 SYSNAME=STR SYSTYPE=SFS WIPE FORCE QUIET >RESULTS:partition.txt',
      'Echo "reboot" >RESULTS:reboot1', 'Wait 300', 'Quit', '',
      'Lab after1',
      'Echo "started" >RESULTS:started1', 'Execute testinput:settings',
      'Format DRIVE=STR: NAME=Store QUICK NOICONS <NIL: >RESULTS:format.txt',
      f'{A} >RESULTS:init.txt init Store:apps x86_64-aros-v1-native testinput:policy.json --yes',
      f'{A} >>RESULTS:init.txt init Store:sys x86_64-aros-v1-native testinput:policy.json --yes']
measure('0')
for v in range(1, n + 1):
    L.append(f'; version {v}.0')
    if v > 1:
        L.append(f'{A} >NIL: source-remove Store:apps T --yes')
    L.append(f'{A} >NIL: source-add Store:apps T testinput:chan{v} $chan --yes')
    L.append(f'{A} >RESULTS:app-{v}.txt *>RESULTS:app-{v}-errors.txt source-install Store:apps app --yes')
    check(f'STATUS app-{v}-installed app-{v}.txt ok', f'app-{v}-installed')
    L.append(f'{A} >RESULTS:sys-{v}.txt *>RESULTS:sys-{v}-errors.txt channel-update Store:sys testinput:chan{v} $chan sysdemo --policy testinput:policy.json --yes')
    check(f'STATUS sys-{v}-installed sys-{v}.txt ok', f'sys-{v}-installed')
    L.append(f'{A} >RESULTS:verify-app-{v}.txt verify Store:apps app --strict')
    check(f'VERIFY app-{v}-whole verify-app-{v}.txt app {v}.0', f'app-{v}-whole')
    L.append(f'{A} >RESULTS:verify-sys-{v}.txt verify Store:sys sysdemo --strict')
    check(f'VERIFY sys-{v}-whole verify-sys-{v}.txt sysdemo {v}.0', f'sys-{v}-whole')
    measure(str(v))

prev = f'{n - 1}.0'
L.append('; Rollback while the store still has the previous versions.')
L.append(f'testinput:confirm RESULTS:rollback-app-1.txt {A} rollback-last Store:apps app')
check('STATUS rollback-app-before-prune rollback-app-1.txt ok', 'rollback-app-before-prune')
L.append(f'{A} >RESULTS:verify-app-rb.txt verify Store:apps app --strict')
check(f'VERIFY app-rolled-back-whole verify-app-rb.txt app {prev}', 'app-rolled-back-whole')
L.append(f'testinput:confirm RESULTS:rollback-sys-1.txt {A} rollback-last Store:sys sysdemo')
check('STATUS system-package-rollback-refused rollback-sys-1.txt refused', 'system-package-rollback-refused')
L.append(f'{A} >RESULTS:verify-sys-rb.txt verify Store:sys sysdemo --strict')
check(f'VERIFY sys-unchanged-by-the-refusal verify-sys-rb.txt sysdemo {n}.0', 'sys-unchanged-by-the-refusal')
measure('rolled-back')
L.append(f'{A} >RESULTS:app-again.txt source-install Store:apps app --yes')
check('STATUS app-updated-again app-again.txt ok', 'app-updated-again')
L.append(f'{A} >RESULTS:sys-again.txt channel-update Store:sys testinput:chan{n} $chan sysdemo --policy testinput:policy.json --yes')
check('STATUS sys-updated-again sys-again.txt ok', 'sys-updated-again')
measure('before-prune')
L.append(f'{A} >RESULTS:prune-apps.txt *>RESULTS:prune-apps-errors.txt prune Store:apps')
check('STATUS prune-apps prune-apps.txt ok', 'prune-apps')
L.append(f'{A} >RESULTS:prune-sys.txt *>RESULTS:prune-sys-errors.txt prune Store:sys')
check('STATUS prune-sys prune-sys.txt ok', 'prune-sys')
measure('after-prune')
L.append('; Rollback after prune: what apkg says, and the installed version stays whole.')
L.append(f'testinput:confirm RESULTS:rollback-app-2.txt {A} rollback-last Store:apps app')
L.append(f'{A} >RESULTS:list-app-2.txt list Store:apps')
L.append(f'{A} >RESULTS:verify-app-after-prune.txt verify Store:apps app --strict')
check('VERIFY app-whole-after-rollback-after-prune verify-app-after-prune.txt', 'app-whole-after-rollback-after-prune')
check('STATUS rollback-after-prune-refused rollback-app-2.txt refused', 'rollback-after-prune-refused')
L.append('; Repair after prune: a deleted and a changed file of each.')
L += ['; apkg places files without write and delete permission: allowed first.',
      '; An application is placed in ROOT/<id>/<subdir>.',
      'Protect Store:apps/app/App/f5 +rwed QUIET', 'Protect Store:apps/app/App/f6 +rwed QUIET',
      'Delete Store:apps/app/App/f5 QUIET', 'Echo "damaged" >Store:apps/app/App/f6']
L.append(f'{A} >RESULTS:verify-app-damaged.txt verify Store:apps app --strict')
check('TOTALS app-damage-seen verify-app-damaged.txt 1 1', 'app-damage-seen')
L.append(f'{A} >RESULTS:repair-app.txt *>RESULTS:repair-app-errors.txt repair Store:apps app --yes')
check('STATUS app-repaired-after-prune repair-app.txt ok', 'app-repaired-after-prune')
L.append(f'{A} >RESULTS:verify-app-repaired.txt verify Store:apps app --strict')
check('VERIFY app-whole-after-repair verify-app-repaired.txt', 'app-whole-after-repair')
L += ['Protect Store:sys/Libs/f9 +rwed QUIET', 'Protect Store:sys/Libs/f10 +rwed QUIET',
      'Delete Store:sys/Libs/f9 QUIET', 'Echo "damaged" >Store:sys/Libs/f10']
L.append(f'{A} >RESULTS:verify-sys-damaged.txt verify Store:sys sysdemo --strict')
check('TOTALS sys-damage-seen verify-sys-damaged.txt 1 1', 'sys-damage-seen')
L.append(f'{A} >RESULTS:repair-sys.txt *>RESULTS:repair-sys-errors.txt repair Store:sys sysdemo --yes')
check('STATUS sys-repaired-after-prune repair-sys.txt ok', 'sys-repaired-after-prune')
L.append(f'{A} >RESULTS:verify-sys-repaired.txt verify Store:sys sysdemo --strict')
check('VERIFY sys-whole-after-repair verify-sys-repaired.txt', 'sys-whole-after-repair')
measure('end')

L += ['; An installation interrupted at a known point: as soon as apkg has',
      '; written its decision, the restart marker is written and flushed, and',
      '; the harness resets the machine at once (a power cut: nothing else is',
      '; flushed) while apkg is still placing the 300 files of many.',
      f'{A} >NIL: init Store:rec x86_64-aros-v1-native testinput:policy.json --yes',
      f'{A} >NIL: source-add Store:rec T testinput:chanrec $chan --yes',
      '; The root\'s journal is in its data drawer (apkg root-data).',
      f'Set data `{A} root-data Store:rec`',
      f'Run >NIL: <NIL: {A} >NIL: source-install Store:rec many --yes',
      'Set w 0',
      'Lab waiting',
      'If EXISTS $data/transaction/decision',
      '  Echo "reboot" >RESULTS:reboot2',
      f'  {A} >NIL: flush RESULTS:',
      '  Wait 300',
      '  Quit',
      'EndIf',
      'Set w `Eval $w + 1`',
      'If $w GT 30000 VAL',
      '  Echo "FAIL interruption-reached (no decision within 30000 checks)" >>RESULTS:results.txt',
      '  Echo "done" >RESULTS:done',
      '  Quit',
      'EndIf',
      'Skip waiting BACK', '',
      'Lab after2', 'Echo "started" >RESULTS:started2', 'Execute testinput:settings',
      f'Set data `{A} root-data Store:rec`',
      'List >RESULTS:transaction-after-reset.txt $data/transaction',
      'If EXISTS $data/transaction/decision',
      '  Echo "PASS transaction-pending-after-reset" >>RESULTS:results.txt',
      'Else',
      '  Echo "FAIL transaction-pending-after-reset" >>RESULTS:results.txt',
      'EndIf']
E.append('transaction-pending-after-reset')
L.append(f'{A} >RESULTS:inspect-pending.txt *>RESULTS:inspect-pending-errors.txt inspect Store:rec')
L.append(f'{A} >RESULTS:install-pending.txt *>RESULTS:install-pending-errors.txt source-install Store:rec many --yes')
check('STATUS other-changes-refused-while-pending install-pending.txt refused', 'other-changes-refused-while-pending')
L.append('Execute testinput:fill 0')
L.append(f'{A} >RESULTS:recover-full.txt *>RESULTS:recover-full-errors.txt recover Store:rec')
L.append(f'{A} >RESULTS:inspect-full.txt *>RESULTS:inspect-full-errors.txt inspect Store:rec')
L.append('Execute testinput:unfill')
L.append(f'{A} >RESULTS:recover-ok.txt *>RESULTS:recover-ok-errors.txt recover Store:rec')
check('RECOVERED recovery-acted-on-the-transaction recover-full.txt recover-ok.txt', 'recovery-acted-on-the-transaction')
L.append(f'{A} >RESULTS:inspect-end.txt *>RESULTS:inspect-end-errors.txt inspect Store:rec')
check('STATUS root-consistent-after-recovery inspect-end.txt ok', 'root-consistent-after-recovery')
L += ['If EXISTS $data/transaction',
      '  Echo "FAIL transaction-cleared" >>RESULTS:results.txt',
      'Else',
      '  Echo "PASS transaction-cleared" >>RESULTS:results.txt',
      'EndIf']
E.append('transaction-cleared')
L.append(f'{A} >RESULTS:list-rec.txt list Store:rec')
L.append(f'{A} >RESULTS:verify-rec.txt verify Store:rec many --strict')
check('WHOLEORABSENT interrupted-package-whole-or-absent list-rec.txt verify-rec.txt many', 'interrupted-package-whole-or-absent')
L.append(f'{A} >RESULTS:install-after.txt *>RESULTS:install-after-errors.txt source-install Store:rec many --yes')
check('STATUS install-works-after-recovery install-after.txt ok', 'install-works-after-recovery')
L.append(f'{A} >RESULTS:verify-rec-end.txt verify Store:rec many --strict')
check('VERIFY interrupted-package-installed-in-the-end verify-rec-end.txt many 1.0', 'interrupted-package-installed-in-the-end')
measure('rec')
L.append('Echo "done" >RESULTS:done')

out.mkdir(parents=True, exist_ok=True)
(out / 'run').write_text('\n'.join(L) + '\n')
(out / 'expected').write_text('\n'.join(E) + '\n')
