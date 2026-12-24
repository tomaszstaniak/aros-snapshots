"""The packages of a distribution's system in its channel: what the last
release holds, and whether the next one fits."""
import json, os, re
import system_parts


def path_of(wire):
    return wire if isinstance(wire, str) else os.fsdecode(bytes.fromhex(wire['value']))


def version_key(entry):
    """The order apkg gives versions (src/apkg/version.c), then revisions."""
    body = entry['descriptor']['body']
    m = re.fullmatch(r'([0-9]+(?:\.[0-9]+)*)(?:-(test|preview|rc)([0-9]+))?(?:-r([0-9]+))?', body['version'])
    if not m:
        return ((), 0, '', 0, 0, body['version'], int(body['revision']))
    numbers = [int(x) for x in m[1].split('.')]
    return (tuple(numbers + [0] * (8 - len(numbers))), 0 if m[2] else 1, m[2] or '', int(m[3] or 0), int(m[4] or 0), '',
            int(body['revision']))


def read(channel):
    """The channel's current list, or None for a channel that is empty."""
    current = channel / 'current'
    if not current.exists():
        return None
    return json.loads((channel / 'snapshots' / current.read_text().strip() / 'channel.json').read_text())


def newest(channel, target):
    """{name: entry} of the newest aros-base and of the packages it needs
    from the same division."""
    document = read(channel)
    best = {}
    for e in document['body']['entries'] if document else []:
        body = e['descriptor']['body']
        if body['target'] == target and (body['name'] == system_parts.BASE or body['name'].startswith(system_parts.BASE + '-')):
            if body['name'] not in best or version_key(e) > version_key(best[body['name']]):
                best[body['name']] = e
    return best


def files_of(entry):
    """{path: (sha256, mode, config)} of a package."""
    return {path_of(f['path']): (f['sha256'], int(f['mode']), 'config' in f)
            for f in entry['descriptor']['body']['files'] if f['type'] == 'file'}


ROOM = system_parts.RECORD_MAX - (64 << 10)


def size_of(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode())


def keep(channel, need):
    """How many releases of each package may stay in the channel's list so
    that NEED more bytes fit (apkg-channel --keep): None when all of them may,
    0 when not even two may."""
    document = read(channel)
    if document is None or size_of(document) + need <= ROOM:
        return None
    groups = {}
    for e in document['body']['entries']:
        body = e['descriptor']['body']
        groups.setdefault((body['authority'], body['name'], body['target']), []).append((version_key(e), size_of(e) + 1))
    sizes = [[n for _, n in sorted(g, key=lambda x: x[0], reverse=True)] for g in groups.values()]
    for number in range(max(map(len, sizes)) - 1, 1, -1):
        if sum(sum(g[:number]) for g in sizes) + 4096 + need <= ROOM:
            return number
    return 0


def full(channel, need):
    """What to say when NEED more bytes do not fit into the channel's list
    (or None). The list holds the descriptions of every release."""
    document = read(channel)
    if document is None:
        return None
    size = size_of(document)
    if size + need <= ROOM:
        return None
    releases = sum(1 for e in document['body']['entries'] if e['descriptor']['body']['name'] == system_parts.BASE)
    return (f'the system channel describes {releases} releases in {size >> 10} KiB, and this one needs about {need >> 10} KiB '
            f'more; apkg reads a list of at most {system_parts.RECORD_MAX >> 10} KiB. Nothing was changed in your channel')
