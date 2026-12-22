#!/usr/bin/env python3
"""Writes the text of a snapshot release from the test reports.

    release-notes.py --sha SHA --date ISO-DATE --target TARGET --run URL
                     --report "Title=report.json" [--report ...]
"""
import argparse, json

ap = argparse.ArgumentParser()
ap.add_argument('--sha', required=True)
ap.add_argument('--date', required=True)
ap.add_argument('--target', required=True)
ap.add_argument('--run', required=True)
ap.add_argument('--report', action='append', default=[])
a = ap.parse_args()

print(f'Mainline AROS (ABIv1) for {a.target}, built from '
      f'[aros-development-team/AROS@{a.sha[:8]}]'
      f'(https://github.com/aros-development-team/AROS/commit/{a.sha}) of {a.date}.')
print()
print('The ISO holds the core system as the mainline build makes it, with apkg, the package manager, as '
      '`C:apkg`, and PkgManager in `SYS:Utilities`. A system installed from it with InstallAROS is managed '
      'by apkg: applications come from AROS Packages, system updates from the snapshot channel. See [using a '
      'snapshot](https://github.com/tomaszstaniak/aros-snapshots/blob/main/docs/using-a-snapshot.md). '
      'contrib and the ports are not included.')
print()
print('It was started in QEMU and passed the checks below before it was published. '
      f'Nobody has tried it on real hardware. [Build and test run]({a.run}).')
for item in a.report:
    title, path = item.split('=', 1)
    with open(path) as f:
        report = json.load(f)
    print()
    print(f'### {title}')
    print()
    print('| Check | Result |')
    print('|---|---|')
    for c in report['checks']:
        print(f"| {c['name']} | {c['result']} |")
print()
print('Beside the ISO: the SDK (`-sdk.tar.xz`, the Developer drawer), the sources of the commit with '
      'their submodules (`-sources.tar.xz`), the checksum of every file of the built system '
      '(`-files.sha256`) and a manifest with the source revisions, the configure options and the '
      'SHA-256 of each file (`-manifest.json`). `SHA256SUMS` covers everything.')
