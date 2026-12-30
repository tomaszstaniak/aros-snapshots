#!/usr/bin/env python3
"""prepare.py OUT21 OUT22 KIT KEYS DIR: the media of the steps in README.
OUTnn: results of build-distribution.sh, KIT: an unpacked kit with apkg/build/apkg."""
import importlib, json, shutil, sys, tempfile
from pathlib import Path

out21, out22, kit, keys, out = map(Path, sys.argv[1:])
here = Path(__file__).resolve().parent
sys.path.insert(0, str(kit / 'scripts'))
make = importlib.import_module('make-distribution')
apkg = (kit / 'apkg/build/apkg').resolve()
shutil.rmtree(out, ignore_errors=True)
for step in ('update', 'first', 'moved', 'withdrawn', 'own', 'clash', 'gone'):
    shutil.copytree(here / step, out / step)
    for tool in ('cap', 'capture', 'network', 'trust', 'list'):
        shutil.copy(here / tool, out / step)
    (out / step / 'id').write_text(json.loads((keys / 'identities.json').read_text())['repository']['channel'] + '\n')

# The command of 2.2 with a source-disable that fails: there is no such source.
command = out / 'clash/approve-broken'
make.run('xorriso', '-osirrox', 'on', '-indev', next(out22.glob('*.iso')), '-extract', '/S/apkg-approve-changes', command, quiet=True)
command.chmod(0o644)
text = command.read_text()
assert 'source-disable "{target}Packages"' in text
command.write_text(text.replace('source-disable "{target}Packages"', 'source-disable "{target}Nowhere"'))

# The user's own repository, signed with keys of the user.
own = out / 'own'
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    (t / 'keys').mkdir()
    make.run(apkg, 'keygen', t / 'keys/channel.key', quiet=True)
    (t / 'Mine').mkdir()
    (t / 'Mine/Mine.txt').write_text('My own package.\n')
    manifest = (kit / 'example/packages/Welcome.arospkg.toml').read_text()
    (t / 'Mine.arospkg.toml').write_text(manifest.replace('"welcome"', '"mine"').replace('"Welcome"', '"Mine"'))
    r = make.build_repository({'repository': {'name': 'Mine', 'endpoint': 'SYS:Mine', 'directory': str(t / 'repository'),
                                              'packages': ['Mine']}}, t, apkg, (kit / 'apkg').resolve(), t / 'keys', {})
    shutil.copytree(r['directory'], own / 'mine')
for step in ('own', 'clash'):
    (out / step / 'mine-id').write_text(r['channel'] + '\n')


def policy(result, name):
    return json.loads((result / name).read_text())


# What the user accepted on 2.0 (one list for both roots in kits up to
# 1.1.0-rc7), and the list with every key, made by hand.
(own / 'mine-policy.json').write_text(make.merge_policy([policy(out21, 'system-policy.json'), r['policy']]))
(own / 'all-policy.json').write_text(make.merge_policy([policy(out22, 'applications-policy.json'), r['policy']]))
