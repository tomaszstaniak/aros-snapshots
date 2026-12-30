"""Runs the AmigaDOS scripts this kit writes on the host, with stand-ins for
the few commands they use. It is for tests of what a script decides; how AROS's
own Shell reads it is tested in a guest. Variables go into a line before it is
split, as in the Shell, so a quote in a value does close an argument."""
import hashlib, re
from pathlib import Path


class Quoted(str):
    """An argument in quotes: never a keyword of the command."""


class Shell:
    def __init__(self, top, volumes, commands, answer=False):
        self.top, self.commands, self.answer = Path(top), commands, answer
        self.volumes = {k.upper(): Path(v) for k, v in volumes.items()}     # 'RAM:' -> drawer
        for d in self.volumes.values():
            d.mkdir(parents=True, exist_ok=True)
        self.vars, self.rc, self.said, self.unknown = {}, 0, [], ()

    def path(self, name):
        volume, _, rest = name.partition(':')
        return self.volumes[volume.upper() + ':'] / rest

    def words(self, line):
        line = re.sub(r'\$\{(\w+)\}|\$(\w+)', lambda m: self.vars.get((m[1] or m[2]).lower(), m[0])
                      if (m[1] or m[2]) != 'RC' else str(self.rc), line)
        words, redirect = [], {}
        for how, quoted, plain in re.findall(r'(\*>|>>|>|<)?(?:"((?:\*.|[^"*])*)"|([^\s"]+))', line):
            word = re.sub(r'\*(.)', lambda m: {'N': '\n'}.get(m[1].upper(), m[1]), plain or quoted)
            word = word if plain else Quoted(word)
            if how:
                redirect[how] = word
            else:
                words.append(word)
        return words, redirect

    def condition(self, w):
        if w[0] == 'NOT' and not isinstance(w[0], Quoted):
            return not self.condition(w[1:])
        if w[0] == 'WARN':
            return self.rc >= 5
        if w[0] == 'EXISTS':
            return self.path(w[1]).exists()
        a, how, b = w[:3]
        a, b = (int(a), int(b)) if w[3:] == ['VAL'] else (a.lower(), b.lower())
        return {'EQ': a == b, 'GT': a > b, 'GE': a >= b}[how]       # AROS has no LT

    def run(self, text, limit=200000):
        lines = [l.strip() for l in text.splitlines()]
        lines = [l if not l.startswith((';', '.')) else '' for l in lines]
        at = 0
        while at < len(lines):
            limit -= 1
            assert limit, 'the script does not end'
            line, at = lines[at], at + 1
            if not line or line.split()[0] == 'Lab':
                continue
            words, redirect = self.words(line)
            name, args = words[0], words[1:]
            if name == 'If':
                if not self.condition(args):
                    at = self.leave(lines, at, True)
                self.rc = 0
            elif name == 'Else':
                at, self.rc = self.leave(lines, at, False), 0
            elif name == 'EndIf':
                self.rc = 0
            elif name == 'Skip':
                start = 0 if 'BACK' in args else at
                at, self.rc = next(i for i in range(start, len(lines)) if lines[i].split()[:2] == ['Lab', args[0]]) + 1, 0
            else:
                if '<' in redirect:
                    assert args.pop() == '?', line
                    first = self.path(redirect['<']).read_text().split('\n')[0]
                    args += [first.strip(' ')] if name == 'Set' else first.split()
                if name in self.unknown:        # as measured in AROS
                    self.rc, out = 0, f'{name}: object not found\n'
                else:
                    self.rc, out = self.command(name, args, line)
                for how in ('>', '>>'):
                    if how in redirect and redirect[how].upper() != 'NIL:':
                        with open(self.path(redirect[how]), 'a' if how == '>>' else 'w') as f:
                            f.write(out)
                if redirect.get('*>', 'NIL:').upper() != 'NIL:':
                    self.path(redirect['*>']).write_text('')
                if '>' not in redirect and '>>' not in redirect:
                    self.said.append(out)
        return ''.join(self.said)

    def leave(self, lines, at, to_else):
        depth = 0
        while True:
            word, at = (lines[at].split() or [''])[0], at + 1
            if depth == 0 and (word == 'EndIf' or to_else and word == 'Else'):
                return at
            depth += (word == 'If') - (word == 'EndIf')

    def command(self, name, args, line):
        if name in ('FailAt', 'Stack', 'Wait', 'Protect'):
            return 0, ''
        if name == 'Set':
            self.vars[args[0].lower()] = ' '.join(args[1:])
            return 0, ''
        if name == 'Echo':
            return 0, ' '.join(args) + '\n'
        if name == 'Eval':
            return 0, f'{int(args[0]) + int(args[2])}\n'
        if name == 'Ask':
            return (5 if self.answer else 0), ''
        if name == 'Type':
            there = self.path(args[0])
            return (0, there.read_text()) if there.exists() else (20, '')
        if name == 'Copy':
            if not self.path(args[0]).exists():
                return 20, ''
            self.path(args[1]).write_bytes(self.path(args[0]).read_bytes())
            return 0, ''
        if name == 'Delete':
            there = self.path(args[0])
            if not there.exists():
                return 5, ''
            there.unlink()
            return 0, ''
        if name in ('Search', 'C:Search'):
            if not self.path(args[0]).exists():
                return 20, ''
            found = []
            for n, l in enumerate(self.path(args[0]).read_text().split('\n')[:-1], 1):
                if re.search('[^' + args[1][2:], l) if 'PATTERN' in args else args[1].lower() in l.lower():
                    found.append(l if 'NONUM' in args else f'{n:6} {l}')
            return (0 if found else 5), '' if 'QUIET' in args else ''.join(l + '\n' for l in found)
        if name == 'Cut':
            by = args[args.index('SEPARATOR') + 1] if 'SEPARATOR' in args else ' '
            first, _, last = args[args.index('WORD') + 1].partition('-')
            return 0, by.join(args[0].split(by)[int(first) - 1:int(last) if last else None]) + '\n'
        if name == 'C:Sha256Sum':
            try:
                return 0, hashlib.sha256(self.path(args[0]).read_bytes()).hexdigest() + '\n'
            except OSError:      # AROS's own says which file on the way
                return 10, ''
        return self.commands[name](args, line)
