#!/usr/bin/env python3
"""A realistic overlay with names in several character sets, and the list
name-probe checks on AROS. Needs a disk that keeps any bytes (Linux).

    make-overlay.py OVERLAY LIST ICON [--release 2]

ICON is any .info of AROS. --release 2 is the next release of the same files:
one changed, one gone, one new.
"""
import argparse, os, shutil, struct, zlib
from pathlib import Path

# The Amiga's Polish set (AmigaPL): Latin-1 with the Polish letters over some
# of its places. Python has no codec for it.
AMIGAPL = dict(zip('ĄĆĘŁŃÓŚŹŻąćęłńóśźż', b'\xc2\xca\xcb\xce\xcf\xd3\xd4\xda\xdb\xe2\xea\xeb\xee\xef\xf3\xf4\xfa\xfb'))


def encode(text, charset):
    if charset == 'amigapl':
        return bytes(AMIGAPL.get(c) or ord(c) for c in text)
    return text.encode(charset)


def chunk(name, data):
    return name + struct.pack('>I', len(data)) + data + b'\0' * (len(data) % 2)


def catalog(language, text):
    strings = struct.pack('>II', 1, len(text) + 1) + text + b'\0'
    strings += b'\0' * (-len(strings) % 4)
    body = b'CTLG' + chunk(b'FVER', b'$VER: retro.catalog 1.0 (23.12.2026)\0') + chunk(b'LANG', language + b'\0') \
        + chunk(b'CSET', bytes(32)) + chunk(b'STRS', strings)
    return b'FORM' + struct.pack('>I', len(body)) + body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('overlay', type=Path); ap.add_argument('list', type=Path); ap.add_argument('icon', type=Path)
    ap.add_argument('--release', type=int, default=1)
    a = ap.parse_args()
    icon = a.icon.read_bytes()
    base, files, extra = os.fsencode(a.overlay), {}, []

    def language(name, charset, text):
        raw = encode(name, charset)
        said = encode(text, charset) + (b' 2' if a.release == 2 else b'')
        files[b'Locale/Catalogs/' + raw + b'/retro.catalog'] = catalog(raw, said)
        extra.append(('C', raw, b'retro.catalog', said))
        guide = b'Locale/Help/' + raw + b'/Retro.guide'
        files[guide] = b'@database Retro\n@node Main "' + raw + b'"\n' + encode(text, charset) + b'\n@endnode\n'
        extra.append(('G', guide))

    for charset in ('iso-8859-1', 'utf-8'):
        language('français', charset, 'Bonjour à tous')
        language('Español', charset, 'Buenos días, señor')
        language('català', charset, 'Bon dia, català')
    language('polski', 'iso-8859-2', 'Dzień dobry, żółwiu')
    language('čeština', 'iso-8859-2', 'Dobrý den')
    for charset in ('utf-8', 'iso-8859-2', 'amigapl'):
        turtle = b'Dokumenty/' + charset.encode() + b'/' + encode('Żółw', charset)
        files[turtle] = encode('zażółć gęślą jaźń\n', charset)
        files[turtle + b'.info'] = icon
        files[turtle + b'.guide'] = b'@database Turtle\n@node Main "Turtle"\nturtle\n@endnode\n'
        extra += [('I', turtle), ('G', turtle + b'.guide')]
    euro = encode('Prix en € - cœur', 'iso-8859-15')
    files[b'Dokumenty/' + euro] = b'euro\n'                       # a drawer InstallAROS leaves out
    files[encode("L'été à Nîmes.txt", 'iso-8859-1')] = b'top\n'   # a file at the top of SYS:
    files[encode('Größe/Übung (ß).txt', 'iso-8859-1')] = b'top drawer\n'
    files[b'Prefs/Env-Archive/Retro/' + encode('Préférences', 'iso-8859-1')] = b'configuration\n'
    files[b'Storage/' + encode('é' * 107, 'iso-8859-1')] = b'longest name\n'
    if a.release == 2:
        files[b'Dokumenty/' + euro] = b'euro, changed\n'
        del files[encode("L'été à Nîmes.txt", 'iso-8859-1')]
        files[encode('Nouveautés.txt', 'iso-8859-1')] = b'new in release 2\n'
    if a.overlay.exists():
        raise SystemExit(f'{a.overlay} exists')
    for name, data in files.items():
        path = os.path.join(base, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
    lines = [f'F {n.hex()} {zlib.crc32(d)}' for n, d in sorted(files.items())]
    lines += [' '.join([e[0], *(p.hex() for p in e[1:])]) for e in extra]
    a.list.write_text('\n'.join(lines) + '\n')
    print(f'{len(files)} files, {sum(not n.isascii() for n in files)} with names beyond ASCII')


if __name__ == '__main__':
    main()
