#!/usr/bin/env python3
"""Asks a vision model yes/no questions about pictures of the guest screen.

    screen-check.py --checks tests/install-screens.txt --dir results
                    [--summary summary.md] [--strict]

Each line of the checks file is "picture | expected | question", where
expected is yes or no. The picture is a PNG in --dir. The model is told to
answer with one word. A check passes when the answer is the expected one.

The key is read from OPENCODE_API_KEY. Without a key nothing is asked and
the exit code is 0. With --strict a failed check gives exit code 1;
otherwise the result is only reported, because the answer of a model is
not as repeatable as a check on files.
"""
import argparse, base64, json, os, sys, time, urllib.error, urllib.request, uuid

URL = os.environ.get('SCREEN_CHECK_URL', 'https://opencode.ai/zen/go/v1/messages')
MODEL = os.environ.get('SCREEN_CHECK_MODEL', 'minimax-m3')
SESSION = str(uuid.uuid4())


def ask(key, question, picture):
    if picture:
        with open(picture, 'rb') as f:
            data = base64.b64encode(f.read()).decode()
        content = [{'type': 'text', 'text': 'Look at this screenshot. Answer ONLY with "YES" or "NO". ' + question},
                   {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': data}}]
    else:
        content = [{'type': 'text', 'text': 'Answer ONLY with "YES" or "NO". ' + question}]
    body = json.dumps({'model': MODEL, 'max_tokens': 50,
                       'messages': [{'role': 'user', 'content': content}]}).encode()
    request = urllib.request.Request(URL, data=body, headers={
        'Content-Type': 'application/json', 'anthropic-version': '2023-06-01',
        'x-api-key': key, 'x-opencode-session': SESSION, 'User-Agent': 'screen-check/1.0'})
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(request, timeout=120) as reply:
                answer = json.load(reply)
            text = ' '.join(part.get('text', '') for part in answer.get('content', [])
                            if part.get('type') == 'text').strip().upper()
            if text.startswith('YES'): return 'yes', text
            if text.startswith('NO'): return 'no', text
            return None, text[:80] or 'empty answer'
        except urllib.error.HTTPError as e:
            note = f'HTTP {e.code}: {e.read(300).decode(errors="replace")}'
            if e.code < 500 and e.code != 429:
                return None, note
        except OSError as e:
            note = str(e)
        time.sleep(5 * attempt)
    return None, note


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--checks')
    ap.add_argument('--dir')
    ap.add_argument('--probe', action='store_true', help='one question without a picture, to test the key')
    ap.add_argument('--summary')
    ap.add_argument('--strict', action='store_true')
    a = ap.parse_args()

    key = os.environ.get('OPENCODE_API_KEY', '')
    if a.probe:
        answer, note = ask(key, 'Is seven greater than three?', None)
        print(f'model: {MODEL}, answer: {answer or note}')
        sys.exit(0 if answer == 'yes' else 1)
    lines = ['### Pictures of the screen, judged by a vision model', f'- model: {MODEL}', '']
    failed = 0
    if not key:
        lines.append('No key: the pictures were not checked.')
    else:
        lines += ['| Picture | Question | Expected | Answer | Result |', '|---|---|---|---|---|']
        with open(a.checks) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                picture, expected, question = [p.strip() for p in line.split('|', 2)]
                path = os.path.join(a.dir, picture)
                if not os.path.exists(path):
                    answer, note = None, 'picture missing'
                else:
                    answer, note = ask(key, question, path)
                ok = answer == expected
                failed += not ok
                lines.append(f"| {picture} | {question} | {expected} | {answer or note} | {'PASS' if ok else 'FAIL'} |")
    text = '\n'.join(lines) + '\n'
    print(text)
    if a.summary:
        with open(a.summary, 'a') as f:
            f.write(text)
    sys.exit(1 if a.strict and failed else 0)


if __name__ == '__main__':
    main()
