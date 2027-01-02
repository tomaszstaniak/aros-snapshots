#!/usr/bin/env python3
"""Puts the files of a snapshot into its GitHub release, one at a time, and
makes the release public once every file is there.

    release-assets.py state --tag TAG
    release-assets.py put --tag TAG --title TITLE --notes-file FILE --record FILE
                          [--exact] --group NAME=DIR [--group NAME=DIR ...]
    release-assets.py notes --tag TAG --notes-file FILE
    release-assets.py publish --record FILE [-- OPTIONS OF gh release edit]

state    prints none, draft or public.

put      makes the release as a draft, or goes on with the one that exists,
         and uploads the files that are not there. `gh release create` with
         files gives up at the first HTTP 408 and stops the other uploads
         with it, so each file is sent on its own and sent again after an
         error that may pass. Before each new attempt the release is read: a
         file that did arrive is not sent twice.

         A file the release holds is never replaced. A draft is finished only
         with the very bytes it was begun with: one file with another SHA-256,
         or one this run does not have, stops the run before anything is
         sent. In a public release a group
         that is there completely stays as it is, whatever its bytes; one
         that is there in part is finished under the same rule as a draft.
         The only thing ever deleted is the empty entry GitHub keeps for an
         upload that broke off (an empty "starter" without a digest), and only under
         the name of a file this run sends.

         --exact: a release that is public already is refused.

         The record (JSON) says what the release holds of this run:
           draft   the release is not public yet
           groups  NAME: "added" (sent or finished by this run, or in a draft)
                   or "kept" (was public before)
           names   every file of the release
           files   size and SHA-256 of the files of the added groups

publish  reads the release again, compares it with the record and only then
         takes the draft mark off. A release that is public already is fine.

Uses gh with GH_TOKEN and, outside a checkout, GH_REPO.
RELEASE_ATTEMPTS (6), RELEASE_WAIT (10: seconds before the second attempt,
doubled each time up to 120) and RELEASE_UPLOAD_TIMEOUT (900 seconds for one
attempt at one file) can be set for a test.
"""
import argparse, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path

ATTEMPTS = int(os.environ.get('RELEASE_ATTEMPTS', '6'))
WAIT = float(os.environ.get('RELEASE_WAIT', '10'))
UPLOAD_TIMEOUT = float(os.environ.get('RELEASE_UPLOAD_TIMEOUT', '900'))
RELEASES = 'repos/{owner}/{repo}/releases'


class Failed(Exception):
    """A gh command that failed; `passing` when another attempt may help."""
    def __init__(self, what, text):
        super().__init__(f'{what}: {text.strip() or "no message"}')
        codes = [int(c) for c in re.findall(r'\bHTTP (\d{3})\b', text)]
        self.status = codes[-1] if codes else None
        self.passing = (self.status is None or self.status in (408, 429) or self.status >= 500
                        or 'rate limit' in text.lower())


def stop(text):
    sys.exit(f'::error::{text}')


def say(text):
    print(text, flush=True)


def gh(*args, timeout=120):
    what = 'gh ' + ' '.join(args[:3])
    try:
        done = subprocess.run(['gh', *args], capture_output=True, text=True, errors='replace', timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Failed(what, f'no end after {timeout:g} seconds') from None
    if done.returncode:
        raise Failed(what, done.stderr + done.stdout)
    return done.stdout


def pause(attempt):
    time.sleep(min(WAIT * 2 ** (attempt - 1), 120))


def again(action):
    """action(), repeated after errors that may pass. For commands that do no
    harm when an earlier attempt worked and only its answer was lost."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return action()
        except Failed as e:
            if not e.passing or attempt == ATTEMPTS:
                raise
            print(f'{e}; once more ({attempt} of {ATTEMPTS})', file=sys.stderr, flush=True)
            pause(attempt)


def find(tag):
    """The release of a tag, drafts included (GitHub gives no draft by tag)."""
    pages = json.loads(again(lambda: gh('api', '--paginate', '--slurp', f'{RELEASES}?per_page=100')))
    found = {r['id']: r for page in pages for r in page if r['tag_name'] == tag}
    if len(found) > 1:
        stop(f'{tag}: {len(found)} releases have this tag ({", ".join(map(str, sorted(found)))}); look at them first')
    return next(iter(found.values()), None)


def read(release_id):
    return json.loads(again(lambda: gh('api', f'{RELEASES}/{release_id}')))


def create(tag, title, notes):
    for attempt in range(1, ATTEMPTS + 1):
        try:
            gh('release', 'create', tag, '--draft', '--title', title, '--notes-file', str(notes))
            error = None
        except Failed as e:
            if not e.passing:
                raise
            error = e
            say(str(e))
            pause(attempt)
        # Looked up after a failure too: the release may exist although the
        # answer was lost, and a second one must not be made.
        for look in range(1, ATTEMPTS + 1):
            release = find(tag)
            if release:
                return release
            if error:
                break
            pause(look)
        else:
            stop(f'{tag}: made, but GitHub does not list it')
    raise error


def local_files(groups):
    """group -> {name: (path, size, SHA-256)}"""
    out, seen = {}, {}
    for spec in groups:
        group, _, directory = spec.partition('=')
        if not group or not directory or group in out:
            stop(f'--group {spec}: NAME=DIR, each name once')
        files = {}
        for path in sorted(Path(directory).iterdir()):
            if not path.is_file() or path.is_symlink() or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', path.name):
                stop(f'{path}: not a plain file with a name GitHub keeps as it is')
            if path.name in seen:
                stop(f'{path.name} is in both {seen[path.name]} and {group}')
            if not path.stat().st_size:
                stop(f'{path} is empty')
            seen[path.name] = group
            with path.open('rb') as f:
                files[path.name] = (path, path.stat().st_size, hashlib.file_digest(f, 'sha256').hexdigest())
        if not files:
            stop(f'{directory}: no files for the group {group}')
        out[group] = files
    return out


def standing(asset, size, sha256):
    """none, broken (an upload that broke off), same or other"""
    if asset is None:
        return 'none'
    if asset['state'] == 'starter' and asset.get('size') == 0 and not asset.get('digest'):
        return 'broken'
    if asset['state'] != 'uploaded':
        stop(f"{asset['name']}: upload not complete. Unexpected state or contents. The entry was kept")
    return 'same' if asset['size'] == size and asset.get('digest') == f'sha256:{sha256}' else 'other'


def assets(release):
    return {a['name']: a for a in release['assets']}


def send(release_id, tag, path, size, sha256):
    name = path.name
    error = None
    for attempt in range(1, ATTEMPTS + 2):
        asset = assets(read(release_id)).get(name)
        now = standing(asset, size, sha256)
        if now == 'same':
            return
        if now == 'other':
            stop(f'{tag}: {name} arrived as {asset["size"]} bytes, {asset.get("digest")}, '
                 f'not {size} bytes, sha256:{sha256}; it is not replaced')
        if attempt > ATTEMPTS or (error and not error.passing and now != 'broken'):
            break
        if now == 'broken':
            say(f'{name}: an upload broke off; its empty entry is removed')
            try:
                again(lambda: gh('api', '-X', 'DELETE', f'{RELEASES}/assets/{asset["id"]}'))
            except Failed as e:
                if e.status != 404:
                    raise
        say(f'{name}: {size} bytes' + (f', attempt {attempt} of {ATTEMPTS}' if attempt > 1 else ''))
        try:
            gh('release', 'upload', tag, str(path), timeout=UPLOAD_TIMEOUT)   # no --clobber
            error = None
        except Failed as e:
            error = e
            say(str(e))
        if error and attempt < ATTEMPTS:
            pause(attempt)
    stop(f'{tag}: {name} could not be uploaded: {error or "GitHub does not list it"}. '
         'What arrived stays; running this job again goes on from there')


def compare(release, files, exact):
    """What is wrong with a release that should hold the files."""
    have = assets(release)
    wrong = [f'{n}: {s}' for n, f in files.items() if (s := standing(have.get(n), f['size'], f['sha256'])) != 'same']
    wrong += [f'{n}: an upload that broke off' for n, a in have.items() if n not in files and a['state'] != 'uploaded']
    if exact:
        wrong += [f'{n}: not a file of this run' for n in have if n not in files]
    return wrong


def put(a):
    groups = local_files(a.group)
    release = find(a.tag)
    made = release is None
    if made:
        release = create(a.tag, a.title, a.notes_file)
        say(f'{a.tag}: a new draft')
    else:
        say(f'{a.tag}: there already, {"a draft" if release["draft"] else "public"}, {len(release["assets"])} files')
    draft, have = release['draft'], assets(release)
    if a.exact and not draft:
        stop(f'{a.tag} is public; a public snapshot is never changed')

    # Everything is compared before anything is sent.
    result, wrong = {}, []
    for group, files in groups.items():
        there = {n: standing(have.get(n), size, sha) for n, (_, size, sha) in files.items()}
        if not draft and all(s in ('same', 'other') for s in there.values()):
            result[group] = 'kept'
            continue
        result[group] = 'added'
        wrong += [n for n, s in there.items() if s == 'other']
    if draft:
        wrong += [n for n in have if not any(n in f for f in groups.values())]
    if wrong:
        stop(f'{a.tag} holds files of another build: {", ".join(sorted(wrong))}. Nothing was sent, changed or deleted'
             + ('; look at the draft, and run again once it is gone' if draft else ''))
    if draft and not made:
        again(lambda: gh('release', 'edit', a.tag, '--notes-file', str(a.notes_file)))

    files = {n: f for g, fs in groups.items() if result[g] == 'added' for n, f in fs.items()}
    for path, size, sha in files.values():
        send(release['id'], a.tag, path, size, sha)

    record = {'id': release['id'], 'tag': a.tag, 'exact': draft, 'groups': result,
              'files': {n: {'size': size, 'sha256': sha} for n, (_, size, sha) in files.items()}}
    release = read(release['id'])
    wrong = compare(release, record['files'], draft)
    if wrong:
        stop(f'{a.tag} is not complete: {"; ".join(wrong)}')
    record |= {'draft': release['draft'], 'names': sorted(assets(release))}
    a.record.write_text(json.dumps(record, indent=1, sort_keys=True) + '\n')
    say(f'{a.tag}: {len(record["files"])} files compared by size and SHA-256, {len(record["names"])} in the release')


def publish(a):
    record = json.loads(a.record.read_text())
    tag = record['tag']

    def make_public():
        release = read(record['id'])
        wrong = compare(release, record['files'], record['exact'])
        if wrong:
            stop(f'{tag} is not complete and stays as it is: {"; ".join(wrong)}')
        if release['draft']:
            gh('release', 'edit', tag, '--draft=false', *a.options)
    again(make_public)
    if read(record['id'])['draft']:
        stop(f'{tag} is still a draft')
    say(f'{tag}: public, {len(record["files"])} files compared')


def state(a):
    release = find(a.tag)
    print('none' if release is None else 'draft' if release['draft'] else 'public')


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='command', required=True)
    for name in ('state', 'put', 'notes'):
        p = sub.add_parser(name)
        p.add_argument('--tag', required=True)
        if name != 'state':
            p.add_argument('--notes-file', required=True, type=Path)
        if name == 'put':
            p.add_argument('--title', required=True)
            p.add_argument('--record', required=True, type=Path)
            p.add_argument('--exact', action='store_true')
            p.add_argument('--group', required=True, action='append')
    p = sub.add_parser('publish')
    p.add_argument('--record', required=True, type=Path)
    p.add_argument('options', nargs='*')
    a = ap.parse_args()
    try:
        if a.command == 'notes':
            again(lambda: gh('release', 'edit', a.tag, '--notes-file', str(a.notes_file)))
        else:
            {'state': state, 'put': put, 'publish': publish}[a.command](a)
    except Failed as e:
        stop(str(e))


if __name__ == '__main__':
    main()
