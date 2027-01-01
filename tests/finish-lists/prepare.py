#!/usr/bin/env python3
"""prepare.py [DIR]: writes `step` (Finish's check of aros-base for a system
installed from another one) and Compare-Files to DIR or beside this file, for
run, and the lists of names/run to DIR/names. See both."""
import importlib, shutil, sys
from pathlib import Path
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1] / 'scripts'))
m = importlib.import_module('make-distribution')
to = Path(sys.argv[1]) if len(sys.argv) > 1 else here
names = to / 'names'
names.mkdir(parents=True, exist_ok=True)
for run in ('run', 'names/run', 'names/compare'):
    if to != here:
        shutil.copy(here / run, to / run)
(to / 'step').write_text(
    '.KEY target/A\n.BRA {\n.KET }\nFailAt 21\n' + m.VERIFY_PART.format(part='aros-base', drawer=m.SETUP_DRAWER, strict=' --strict', progress='')
    .replace('SYS:System/apkg/Compare-Files', 'TESTINPUT:Compare-Files') + '\nLab undo\n')
(to / 'step-failing').write_text((to / 'step').read_text().replace('TESTINPUT:Compare-Files', 'TESTINPUT:Compare-Failing'))
(to / 'Compare-Failing').write_text(m.COMPARE_FILES.format(name='Example', version='1', drawer=m.SETUP_DRAWER)
                                    .replace('C:Sha256Sum', 'C:Echo'))
for d in (to, names):
    (d / 'Compare-Files').write_text(m.COMPARE_FILES.format(name='Example', version='1', drawer=m.SETUP_DRAWER))

# What apkg would say, in Latin-1 as AROS shows it. PLAIN: names a script can
# handle; run makes them. ODD: names it cannot, some of them with commands.
PLAIN = ['Plain', 'Two Words/A  b', "It's; >here<|(x)#?~%&,b=c", '[configuration]', 'missing x', 'pass end', 'NOT', 'EQ', 'a [mode 644]']
ODD = ['A"b', 'A*Nb', 'A$apkgtarget', 'A`Delete SYS:canary`b', '" ;Delete SYS:canary', 'x\nDelete SYS:canary'.replace('\n', '" *N'), 'caf\xe9', 'caf\\xE9']


def rows(name, missing=(), changed=(), end=True):
    lines = ['Signature: verified', 'ok 2000', f'changed {len(changed)}', 'edited 0']
    lines += [f'missing {len(missing)}'] if end else []
    lines += [f'missing odd/{n}' for n in missing] + [f'changed odd/{n}' for n in changed]
    (names / name).write_bytes(('\n'.join(lines) + '\n').encode('latin-1'))


rows('same', missing=['gone', 'gone too [configuration]'], changed=PLAIN)
rows('missing', missing=PLAIN)
rows('unsafe', missing=ODD, changed=ODD)
rows('cut-off', changed=PLAIN, end=False)
rows('drawer', changed=['Two Words'])
rows('long', missing=[f'f{i}' for i in range(1100)])

# Both totals survived but the last detail row did not.
for kind in ('missing', 'changed'):
    name = 'short-' + kind
    rows(name, **{kind: ['gone', 'also gone']})
    path = names / name
    path.write_bytes(b''.join(path.read_bytes().splitlines(True)[:-1]))
