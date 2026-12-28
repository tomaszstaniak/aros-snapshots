#!/usr/bin/env python3
"""Checks the public documentation against the repository and, with
--apkg, against apkg's own help. Run from the repository's top:

    python3 tests/docs/check_docs.py [--apkg PATH-TO-HOST-APKG] [--online]

- relative links and #anchors resolve;
- no em dashes, no names that do not exist (store-prune), no claim that
  the kit runs on macOS;
- a reference snapshot name appears only as an example while
  references/index.json lists none;
- workflow names in docs/testing.md are workflows of this repository;
- every `apkg COMMAND` / `C:apkg COMMAND` in the docs is a command of the
  apkg in .github/apkg-ref (with --apkg);
- with --online, every https link to this repository's releases answers.
"""
import argparse, json, re, subprocess, sys, urllib.request
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
DOCS = [TOP / 'README.md', TOP / 'kit/README.md', TOP / 'channels/README.md', TOP / 'references/README.md',
        *sorted((TOP / 'docs').glob('*.md'))]
problems = []


def say(path, line, text):
    problems.append(f'{path.relative_to(TOP)}:{line}: {text}')


def anchors(path):
    out = set()
    for line in path.read_text().splitlines():
        m = re.match(r'#+ (.*)', line)
        if m:
            a = re.sub(r'[^\w\- ]', '', m.group(1).strip().lower()).replace(' ', '-')
            out.add(a)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apkg')
    ap.add_argument('--online', action='store_true')
    a = ap.parse_args()
    index = json.loads((TOP / 'references/index.json').read_text())
    published = {r['name'] for r in index.get('references', [])}
    workflows = {re.search(r'^name: (.*)$', p.read_text(), re.M).group(1).strip()
                 for p in (TOP / '.github/workflows').glob('*.yml')}
    # Since apkg 1.1 the short help omits the system and authoring commands.
    help_text = subprocess.check_output([a.apkg, '--help-all'], stderr=subprocess.STDOUT, text=True) if a.apkg else ''
    commands = set(re.findall(r'(?:^|[\s|:(])([a-z][a-z-]+)(?= ROOT| PATH| FOLDER| URL| KEYFILE| PROFILE| JSONFILE| PUBLIC-KEY| descriptor| \[|\s*$|\s*\|)', help_text, re.M))
    commands.update(re.findall(r'^  ([a-z][a-z-]+)(?= )', help_text, re.M))
    commands |= {'--version', '--help', 'keygen', 'key-public'}
    urls = set()
    for path in DOCS:
        text = path.read_text()
        fenced = False
        for n, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith('```'):
                fenced = not fenced
                continue
            code = [line] if fenced or line.startswith('    ') else [c for c in re.findall(r'`([^`]+)`', line) if re.match(r'(C:)?apkg ', c)]
            if '\u2014' in line:
                say(path, n, 'em dash')
            if 'store-prune' in line:
                say(path, n, 'apkg has no store-prune: apkg prune ROOT')
            if re.search(r'Linux (or|and) macOS|macOS (or|and) Linux', line):
                say(path, n, 'macOS is not a tested build host')
            for name in re.findall(r'\b(20[0-9]{2}\.(?:0[1-9]|1[0-2]))\b', line):
                if name not in published and not re.search(r'once published|for example|not published|YYYY\.MM|made-up|is published', line):
                    say(path, n, f'reference snapshot {name} named as if published')
            for target in re.findall(r'\]\(([^)\s]+)\)', line):
                if target.startswith('https://github.com/tomaszstaniak/aros-snapshots/releases'):
                    urls.add(target)
                if re.match(r'[a-z]+:', target) or target.startswith('mailto'):
                    continue
                file, _, anchor = target.partition('#')
                dest = (path.parent / file).resolve() if file else path
                if not dest.exists():
                    say(path, n, f'broken link {target}')
                elif anchor and dest.suffix == '.md' and anchor not in anchors(dest):
                    say(path, n, f'no heading for #{anchor} in {file or path.name}')
            if a.apkg:
                for c in code:
                    for cmd in re.findall(r'(?:^|[\s/])(?:C:)?apkg ([a-z][a-z-]+|--[a-z]+)', c):
                        if cmd not in commands:
                            say(path, n, f'apkg has no command {cmd}')
        if path.name == 'testing.md':
            for name in re.findall(r'`((?:Test|Build|Make|Acceptance|Prototype)[^`]+)`', text):
                name = re.sub(r'\s+', ' ', name)
                if name not in workflows:
                    say(path, 0, f'no workflow named "{name}"')
    if a.online:
        for u in sorted(urls):
            try:
                urllib.request.urlopen(urllib.request.Request(u, method='HEAD'), timeout=30)
            except Exception as e:
                say(TOP / 'README.md', 0, f'{u}: {e}')
    for p in problems:
        print(p)
    print(f'{len(problems)} problems in {len(DOCS)} files')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
