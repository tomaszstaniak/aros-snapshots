#!/usr/bin/env python3
"""prepare.py: writes `step` and Compare-File(s) beside this file, Finish's check of aros-base for
a system installed from another one. See run."""
import importlib.util, sys
from pathlib import Path
here = Path(__file__).resolve().parent; scripts = here.parents[1] / 'scripts'
sys.path.insert(0, str(scripts))
spec = importlib.util.spec_from_file_location('make_distribution', scripts / 'make-distribution.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
to = Path(sys.argv[1]) if len(sys.argv) > 1 else here
(to / 'step').write_text(
    '.KEY target/A\n.BRA {\n.KET }\nFailAt 21\n' + m.VERIFY_PART.format(part='aros-base', drawer=m.SETUP_DRAWER, strict=' --strict', progress='')
    .replace('SYS:System/apkg/Compare-File', 'TESTINPUT:Compare-File') + '\nLab undo\n')
for name, text in (('Compare-Files', m.COMPARE_FILES), ('Compare-File', m.COMPARE_FILE)):
    (to / name).write_text(text.format(name='Example', version='1', drawer=m.SETUP_DRAWER)
                           .replace('SYS:System/apkg/Compare-File', 'TESTINPUT:Compare-File'))
