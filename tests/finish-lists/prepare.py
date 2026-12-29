#!/usr/bin/env python3
"""prepare.py: writes `step` beside this file, Finish's check of aros-base for
a system installed from another one. See run."""
import importlib.util, sys
from pathlib import Path
here = Path(__file__).resolve().parent; scripts = here.parents[1] / 'scripts'
sys.path.insert(0, str(scripts))
spec = importlib.util.spec_from_file_location('make_distribution', scripts / 'make-distribution.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
(Path(sys.argv[1]) if len(sys.argv) > 1 else here).joinpath('step').write_text(
    '.KEY target/A\n.BRA {\n.KET }\nFailAt 21\n' + m.VERIFY_PART.format(part='aros-base', drawer=m.SETUP_DRAWER, strict=' --strict', progress='')
    + '\nLab undo\n')
