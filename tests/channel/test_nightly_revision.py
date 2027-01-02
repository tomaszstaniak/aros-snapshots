"""Offline publication planning. No repository write access or keys needed."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from nightly_revision import choose, channel_revisions

DAY = '20270101'
OLD = '92fa1470'
NEW = 'b6dad3ac'
PC = 'snapshot-'
PI = 'raspi-snapshot-'
FIRST = PC + DAY + '-' + OLD


def channel(path, number):
    data = json.dumps({'body': {'entries': [{'descriptor': {'body': {
        'name': 'aros-base', 'version': DAY, 'revision': str(number)}}}]}}).encode()
    digest = hashlib.sha256(data).hexdigest()
    d = path / 'snapshots' / digest
    d.mkdir(parents=True)
    (d / 'channel.json').write_bytes(data)
    (path / 'current').write_text(digest)
    return d


class Plan(unittest.TestCase):
    def test_same_day_different_commit(self):
        self.assertEqual(choose(DAY, NEW, PC, [FIRST], {1}), 2)
        self.assertEqual(choose(DAY, NEW, PC, [FIRST], set()), 2)
        self.assertEqual(choose(DAY, NEW, PC, [FIRST, FIRST+'-r2'], {1, 2}), 3)

    def test_previous_is_the_other_commit(self):
        old = subprocess.check_output([sys.executable, ROOT/'scripts/snapshot-tags.py',
                                       'previous', DAY+'-'+NEW+'-r2'],
                                      text=True, input=FIRST+'\n')
        self.assertEqual(old.strip(), FIRST)

    def test_existing_build_keeps_its_number(self):
        self.assertEqual(choose(DAY, OLD, PC, [FIRST], {1}), 1)
        self.assertEqual(choose(DAY, OLD, PC, [FIRST, FIRST+'-r2'], {1, 2}), 2)

    def test_manual_rebuild(self):
        self.assertEqual(choose(DAY, OLD, PC, [FIRST], {1}, '2'), 2)
        for sha, number in [(NEW, '1'), (NEW, '2'), (OLD, '3'), (OLD, '02')]:
            with self.assertRaises(ValueError):
                choose(DAY, sha, PC, [FIRST], {1}, number)

    def test_other_date_or_platform(self):
        self.assertEqual(choose('20270102', NEW, PC, [FIRST], set()), 1)
        self.assertEqual(choose(DAY, NEW, PI, [FIRST], set()), 1)
        self.assertEqual(choose(DAY, NEW, PI, ['raspi-'+FIRST], {1}), 2)

    def test_conflict_and_unreleased_channel(self):
        with self.assertRaises(ValueError):
            choose(DAY, NEW, PC, [FIRST, PC+DAY+'-'+NEW], {1})
        with self.assertRaises(ValueError):
            choose(DAY, NEW, PC, [FIRST], {1, 2})

    def test_damaged_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            d = channel(directory, 1)
            self.assertEqual(channel_revisions(directory, DAY), {1})
            (d / 'channel.json').write_text('{}')
            with self.assertRaises(ValueError):
                channel_revisions(directory, DAY)

    def test_workflow_step(self):
        for target in ['pc-x86_64', 'raspi-aarch64']:
            with self.subTest(target=target), tempfile.TemporaryDirectory() as tmp:
                t = Path(tmp)
                pi = target.startswith('raspi')
                for suffix in (['-'+target, '-'+target+'-smp'] if pi else ['']):
                    channel(t/('channel-check'+suffix)/'channel', 1)
                (t / 'src').mkdir()
                for name, script in {
                    'git': 'case "$*" in *log*) echo 20270101;; *) echo b6dad3ac;; esac',
                    'gh': 'echo '+('raspi-' if pi else '')+FIRST+'; exit "$RESULT"'
                }.items():
                    f = t / name
                    f.write_text('#!/bin/sh\n'+script+'\n')
                    f.chmod(0o755)
                for status in ['0', '1']:
                    out = t / ('outputs'+status)
                    env = dict(os.environ, PATH=tmp+':'+os.environ['PATH'], TARGET=target,
                               ROOT=tmp, RUNNER_TEMP=tmp, CHANNEL_HOST='test', RESULT=status,
                               GITHUB_STEP_SUMMARY=str(t/'summary'), GITHUB_REPOSITORY='a/b',
                               GITHUB_OUTPUT=str(out), REQUESTED='')
                    p = subprocess.run(['bash', 'scripts/plan-nightly.sh'], env=env, cwd=ROOT)
                    if status == '0':
                        self.assertEqual(p.returncode, 0)
                        self.assertEqual(out.read_text(), 'revision=2\n')
                    else:
                        self.assertNotEqual(p.returncode, 0)
                        self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()
