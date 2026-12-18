#!/usr/bin/env python3
"""A throwaway software source for tests of apkg 0.9 on AROS: what AROS
Packages cannot offer today on x86_64 ABIv1 (every package there is a ZIP
and in one version only). Made the way AROS Packages is made: authors'
archives, apkg-pack manifests, a catalogue copy, mkchannel.py, keys made
for the run. The archives are served from the test machine; the guest
downloads them over HTTPS and builds the packages itself, as with AROS
Packages.

    prepare.py source --engine-source APKG --arospkg AROSPKG --pyz APKG-PACK.pyz \
                      --work DIR --base-url https://example.org/apps

Writes:
  DIR/uploads/            the authors' archives, served at --base-url
                          (zipdemo-1.0.zip, zipdemo-1.1.zip, lhademo-1.0.lha)
  DIR/channel-1/          the channel with zipdemo 1.0 and lhademo 1.0
  DIR/channel-2/          the next publication: zipdemo 1.1, lhademo 1.0
  DIR/policy-apps.json    the source's policy (applications only)
  DIR/settings            SetEnv lines for guest scripts: testchan (the
                          channel id), testurl (where a channel is served)
Packages: zipdemo (subdir ZipDemo, config demo.prefs, a program
ZipDemo/ZipDemo printing its version) and lhademo (subdir LhaDemo).
Needs Python 3.11, the host apkg of --engine-source (built here), zip and
lha (lhasa or jlha) on the path.
"""
import argparse, json, os, shutil, subprocess, sys
from pathlib import Path


def run(*cmd, cwd=None):
    done = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"{' '.join(map(str, cmd))} failed:\n{done.stdout}{done.stderr}")
    return done.stdout


def drawer(top, name, version, config=None):
    d = top / name
    d.mkdir(parents=True)
    # A Shell script as the program: enough for apkg, which does not run it.
    (d / name).write_text(f'Echo "{name} {version}"\n')
    os.chmod(d / name, 0o755)
    if config:
        (d / config).write_text(f'; settings of {name}\nlevel=1\n')
    return d


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def write_lha(out, top, name):
    """An LHA archive of the files under top/name, header level 0, stored
    (-lh0-), names with backslashes as MS-DOS LHA writes them."""
    import struct
    blob = b''
    for f in sorted((top / name).rglob('*')):
        if not f.is_file():
            continue
        data = f.read_bytes()
        fname = str(f.relative_to(top)).replace('/', '\\').encode()
        body = (b'-lh0-' + struct.pack('<IIIBB', len(data), len(data), 0x5d920000, 0x20, 0)
                + bytes([len(fname)]) + fname + struct.pack('<H', crc16(data)))
        blob += bytes([len(body), sum(body) & 0xFF]) + body + data
    out.write_bytes(blob + b'\0')


def source(a):
    w = a.work.resolve()
    shutil.rmtree(w, ignore_errors=True)
    up, idx, author = w / 'uploads', w / 'index', w / 'author'
    for p in (up, idx / 'manifests', author):
        p.mkdir(parents=True)
    run('make', '-s', '-C', a.engine_source, 'build/apkg')
    pack = [sys.executable, a.pyz]
    archives = []
    for ident, name, version, fmt, config in (('zipdemo', 'ZipDemo', '1.0', 'zip', 'demo.prefs'),
                                               ('lhademo', 'LhaDemo', '1.0', 'lha', None),
                                               ('zipdemo', 'ZipDemo', '1.1', 'zip', 'demo.prefs')):
        tree = author / f'{ident}-{version}'
        drawer(tree, name, version, config)
        out = up / f'{ident}-{version}.{fmt}'
        if fmt == 'zip':
            run('zip', '-q', '-r', '-X', out, name, cwd=tree)
        elif subprocess.run(['lha', 'aq', str(out), name], cwd=tree, capture_output=True).returncode:
            write_lha(out, tree, name)     # an lha that only reads (lhasa): stored members
        mf = author / f'{ident}-{version}.arospkg.toml'
        lines = [f'id = "{ident}"', f'version = "{version}"', 'revision = 1',
                 f'summary = "Test package {name}"', 'category = "utility/misc"', 'license = "MIT"',
                 'kind = "app"', 'arch = "x86_64"', 'abi = "v1"', f'subdir = "{name}"',
                 'depends = []', 'depends_checked = true', 'requires_system = []']
        if config:
            lines.append(f'config = ["{config}"]')
        mf.write_text('\n'.join(lines) + '\n')
        archives.append((ident, version, out, mf))

    keys = w / 'keys'
    run('bash', a.arospkg / 'tools/make-channel-keys.sh', a.engine_source, keys)
    day = 10
    for n, batch in ((1, archives[:2]), (2, archives[2:])):
        for ident, version, out, mf in batch:
            run(*pack, 'check', '--manifest', mf, out)
            run(*pack, 'submit', f'{a.base_url}/{out.name}', '--manifest', mf, '--index', idx,
                '--use-local-copy', out)
        run(sys.executable, a.arospkg / 'tools/mkchannel.py', '--index', idx, '--engine-source', a.engine_source,
            '--keys', keys, '--out', w / 'channels', '--cache', w / 'cache', '--published-on', f'2026-12-{day}',
            '--use-local-copies', up)
        day += 1
        shutil.copytree(w / 'channels/x86_64-aros-v1-native', w / f'channel-{n}')
    shutil.copy(w / 'channels/policy-apps.json', w / 'policy-apps.json')
    chan = json.loads((keys / 'identities.json').read_text())['channels']['x86_64-aros-v1-native']
    shutil.rmtree(keys)
    (w / 'settings').write_text(f'SetEnv testchan {chan}\nSetEnv testurl {a.channel_url}\n')
    lha = (up / 'lhademo-1.0.lha').read_bytes()[2:7].decode('latin-1')
    print(json.dumps({'channel': chan, 'lha_method': lha, 'channel-1': str(w / 'channel-1'), 'channel-2': str(w / 'channel-2'),
                      'uploads': str(up)}))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('source')
    s.add_argument('--engine-source', required=True, type=Path)
    s.add_argument('--arospkg', required=True, type=Path)
    s.add_argument('--pyz', required=True, type=Path)
    s.add_argument('--work', required=True, type=Path)
    s.add_argument('--base-url', default='https://example.org/apps', help='where the archives are served')
    s.add_argument('--channel-url', default='https://example.org/chan', help='where the channel is served')
    a = ap.parse_args()
    if a.cmd == 'source':
        a.engine_source, a.arospkg, a.pyz = a.engine_source.resolve(), a.arospkg.resolve(), a.pyz.resolve()
        source(a)


if __name__ == '__main__':
    main()
