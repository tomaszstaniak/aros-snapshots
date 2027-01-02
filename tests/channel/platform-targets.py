"""Pack a tiny system and exercise the switch from old Pi metadata locally."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

scripts = Path(__file__).resolve().parents[2] / 'scripts'
engine = Path(sys.argv[1]).resolve()
pc = 'pc-x86_64'
pi = 'raspi-aarch64'
smp = pi + '-smp'


def pack(platform, version, *extra, refused=False):
    p = subprocess.run([sys.executable, scripts / 'make-system-channel.py',
                        '--platform', platform, '--version', version, '--apkg-source', engine,
                        '--tree', tree, '--keys', keys, '--channel', work / platform, *extra],
                       capture_output=True, text=True)
    if refused:
        assert p.returncode and 'requires --arch aarch64' in p.stderr, p
    elif p.returncode:
        sys.exit(p.stderr)


def entries(platform):
    path = work / platform
    current = (path / 'current').read_text().strip()
    doc = json.loads((path / 'snapshots' / current / 'channel.json').read_text())
    return sorted((e['descriptor']['body']['version'], e['descriptor']['body']['target'])
                  for e in doc['body']['entries'])


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    keys = work / 'keys'
    tree = work / 'tree'
    (tree / 'C').mkdir(parents=True)
    (tree / 'C/Copy').write_text('test')
    subprocess.run([scripts / 'make-channel-keys.sh', engine, keys, pc, pi, smp],
                   stdout=subprocess.DEVNULL, check=True)
    pack(pc, '20270101')
    assert entries(pc) == [('20270101', 'x86_64-aros-v1-native')]
    for platform in [pi, smp]:
        pack(platform, '20270101', '--arch', 'x86_64', refused=True)
        # Reproduce the old producer with a neutral platform name and the Pi identity.
        ids = keys / 'identities.json'
        identities = json.loads(ids.read_text())
        identities['channels']['old'] = identities['channels'].pop(platform)
        ids.write_text(json.dumps(identities))
        pack('old', '20270101', '--arch', 'x86_64')
        (work / 'old').rename(work / platform)
        identities['channels'][platform] = identities['channels'].pop('old')
        ids.write_text(json.dumps(identities))
        pack(platform, '20270102')
        assert entries(platform) == [('20270101', 'x86_64-aros-v1-native'),
                                     ('20270102', 'aarch64-aros-v1-raspi')]
        root = work / ('installed-' + platform)
        root.mkdir()
        subprocess.run([engine / 'build/apkg', 'channel-update', root, work / platform,
                        identities['channels'][platform], 'aros-base', '--policy', keys / 'policy.json',
                        '--target', 'aarch64-aros-v1-raspi', '--yes'], check=True)
        assert (root / 'C/Copy').read_text() == 'test'
        subprocess.run([sys.executable, scripts / 'prune-channel.py', '--directory', work / platform,
                        '--keep', '1', '--pi-history', '--id', identities['channels'][platform],
                        '--sign', keys / 'channel.key', '--apkg-source', engine], check=True)
        assert entries(platform) == [('20270102', 'aarch64-aros-v1-raspi')]
        print(platform, 'target and retention OK')
