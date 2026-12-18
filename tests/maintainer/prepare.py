#!/usr/bin/env python3
"""Host side of the traditional maintainer test (test-maintainer.yml).

    prepare.py files OLD.sha256 NEW.sha256          print SetEnv lines: which
        shipped setting and system file the maintainer changes (one the newer
        snapshot keeps, one it changes) and a path only the newer one has
    prepare.py repo APKG-FUSION WORK VERSION        the maintainer's own
        repository with the application "hello" VERSION (keys made once in
        WORK/repo-keys and kept), published into WORK/repo
    prepare.py policy APPS-POLICY REPO-KEYS OUT     one policy trusting AROS
        Packages for applications and the maintainer's repository

The repository is what a maintainer with an own repository runs on Linux
(apkg-fusion's apkg-build and apkg-channel); scenario A needs none of it.
"""
import hashlib, json, re, subprocess, sys
from pathlib import Path


def run(*a):
    r = subprocess.run([str(x) for x in a], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{' '.join(map(str, a))}: {r.returncode}\n{r.stdout}{r.stderr}")
    return r.stdout


def lst(p):
    out = {}
    for line in open(p):
        h, _, name = line.strip().partition(" ")
        out[name.strip().lstrip("*").removeprefix("./")] = h
    return out


def files(old, new):
    a, b = lst(old), lst(new)
    skip = re.compile(r"^(Developer|boot|efi)/|\.info$|^Prefs/Presets/")
    # Text settings only (an appended line must not break a binary prefs
    # file the system reads at start), not the one the user changes.
    cfg = [n for n in a if n.startswith("Prefs/Env-Archive/DiskImage/") and n.endswith(".xml") and n in b]
    mod = [n for n in a if re.match(r"^(S|Prefs|Locale/Help|Tools)/", n) and not n.startswith("Prefs/Env-Archive/")
           and n in b and not skip.search(n) and "/" in n]
    def pick(xs, same):
        hit = [n for n in sorted(xs) if (a[n] == b[n]) == same]
        return hit[0] if hit else None
    new_only = sorted(n for n in b if n not in a and not skip.search(n) and n.count("/") >= 1)
    cd, md = pick(cfg, False), pick(mod, False)
    print(f"; settings the newer snapshot changes: {cd or 'none'}; other system files: {md or 'none'}", file=sys.stderr)
    out = {"cfgsame": pick(cfg, True), "cfgdiff": cd or pick(cfg, True),
           "modsame": pick(mod, True), "moddiff": md or pick(mod, True),
           "newpath": new_only[0], "newdir": new_only[0].rsplit("/", 1)[0]}
    for k, v in out.items():
        print(f"SetEnv {k} {v}")


def repo(src, work, version):
    eng = src / "build/apkg"
    keys = work / "repo-keys"
    keys.mkdir(parents=True, exist_ok=True)
    ids = keys / "identities.json"
    if not ids.exists():
        run(eng, "keygen", keys / "author.key")
        run(eng, "keygen", keys / "channel.key")
        ids.write_text(json.dumps({"authority": hashlib.sha256(b"maintainer-authority").hexdigest()[:32],
                                   "channel": hashlib.sha256(b"maintainer-channel").hexdigest()[:32]}))
    ident = json.loads(ids.read_text())
    w = work / f"hello-{version}"
    (w / "Hello").mkdir(parents=True, exist_ok=True)
    (w / "Hello/Hello").write_text(f'Echo "Hello {version}"\n')
    (w / "Hello.arospkg.toml").write_text(
        f'id = "hello"\nversion = "{version}"\nrevision = 1\nsummary = "A program of the distribution"\n'
        'category = "utility/misc"\nkind = "app"\narch = "x86_64"\nabi = "v1"\nsubdir = "Hello"\n'
        'depends = []\ndepends_checked = true\nrequires_system = []\n')
    pkg = w / "hello.pkg"
    run(sys.executable, src / "tools/apkg-build", w / "Hello", "--output", pkg, "--sign", keys / "author.key",
        "--authority", ident["authority"], "--runtime", "native", "--engine", eng)
    run(sys.executable, src / "tools/apkg-channel", pkg, "--directory", work / "repo", "--id", ident["channel"],
        "--sign", keys / "channel.key", "--engine", eng)
    print(f"SetEnv repochan {ident['channel']}")


def policy(apps, keysdir, out, src):
    eng = src / "build/apkg"
    p = json.loads(Path(apps).read_text())
    ident = json.loads((Path(keysdir) / "identities.json").read_text())
    pub = lambda k: json.loads(run(eng, "key-public", k))["public_key"]  # noqa: E731
    body = p["body"]
    body["authorities"].append({"id": ident["authority"], "keys": [{"algorithm": "ed25519",
                                "public_key": pub(Path(keysdir) / "author.key")}]})
    body["channels"].append({"id": ident["channel"], "keys": [{"algorithm": "ed25519",
                             "public_key": pub(Path(keysdir) / "channel.key")}]})
    body["authorities"].sort(key=lambda x: x["id"])
    body["channels"].sort(key=lambda x: x["id"])          # apkg wants them in id order
    Path(out).write_text(json.dumps(p, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "files":
        files(sys.argv[2], sys.argv[3])
    elif cmd == "repo":
        repo(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    elif cmd == "policy":
        policy(sys.argv[2], sys.argv[3], sys.argv[4], Path(sys.argv[5]))
