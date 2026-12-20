#!/usr/bin/env python3
"""A staged system update whose store is lost, on the host, with apkg's own
commands only (no AROS, no update partition):

    tests/staging/pending_store.py --apkg-source APKG-FUSION [--keep DIR]

aros-base 1 is installed into a root. Update A (aros-base 2) is staged into
WORK; WORK/Store is removed before anything is applied; system-boot is run
(refusal expected). Then update B (aros-base 3, another channel) is staged
and system-boot is run again, once with A's channel reachable and once
without it (moved away), each from a copy of the same state. Before and
after each step the root's list, verify --strict, the root's transaction
drawer and every file of WORK (Pending included) are recorded. A last part
stages A normally, removes A's channel and applies offline, to see whether
system-boot needs the source.

Prints one line per observation and a JSON summary; exit 0 when it ran to
the end (the observations are the result, not a pass or fail).
"""
import argparse, hashlib, json, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]


def run(*a, ok=True):
    r = subprocess.run([str(x) for x in a], capture_output=True, text=True)
    if ok and r.returncode:
        sys.exit(f"{' '.join(map(str, a))}: {r.returncode}\n{r.stdout}{r.stderr}")
    return r


def tree(d, version):
    files = {"C/Tool": f"tool {version}\n", "Libs/x.library": f"lib {version}\n",
             "S/Startup-Sequence": "; startup\n", "Prefs/Env-Archive/Sys.prefs": "prefs\n",
             f"Docs/only-in-{version}": version + "\n"}
    if d.exists():
        shutil.rmtree(d)
    for n, t in files.items():
        (d / n).parent.mkdir(parents=True, exist_ok=True)
        (d / n).write_text(t)
    return d


def snapshot(tx, work):
    s = {}
    for base in (tx, work):
        if base.exists():
            for p in sorted(base.rglob("*")):
                if p.is_file():
                    rel = f"{base.name}/{p.relative_to(base)}"
                    s[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apkg-source", required=True, type=Path)
    ap.add_argument("--keep", type=Path)
    a = ap.parse_args()
    eng = a.apkg_source / "build/apkg"
    t = Path(tempfile.mkdtemp(prefix="pending-store-")) if not a.keep else a.keep
    t.mkdir(parents=True, exist_ok=True)
    keys, chan = t / "keys", t / "channel"
    out = {}

    def pub(v):
        r = run(sys.executable, HERE / "scripts/make-system-channel.py", "--tree", tree(t / f"tree-{v}", v),
                "--version", v, "--apkg-source", a.apkg_source, "--keys", keys, "--channel", chan)
        return json.loads(r.stdout.strip().splitlines()[-1])["channel_id"]

    cid = pub("1"); shutil.copytree(chan, t / "chan-1")
    pub("2"); shutil.copytree(chan, t / "chan-A")
    pub("3"); shutil.copytree(chan, t / "chan-B")
    policy = keys / "policy.json"

    def apkg(*args):
        r = run(eng, *args, ok=False)
        return r.returncode, (r.stdout + r.stderr).strip()

    def transaction(root):
        # The root's journal: in its data drawer (apkg root-data) in layout
        # 2, beside the root (ROOT.apkg-transaction) in the earlier layout.
        r = run(eng, "root-data", root, ok=False)
        if r.returncode == 0 and r.stdout.strip():
            return Path(r.stdout.strip()) / "transaction"
        return Path(str(root) + ".apkg-transaction")

    def state(root, work, label):
        rc, ls = apkg("list", root)
        rcv, ver = apkg("verify", root, "aros-base", "--strict")
        s = {"list": ls.splitlines()[-1] if ls else "", "verify_rc": rcv,
             "files": snapshot(transaction(root), work)}
        tool = (root / "C/Tool").read_text().strip() if (root / "C/Tool").exists() else None
        s["C/Tool"] = tool
        print(f"[{label}] list: {s['list']} | verify rc {rcv} | C/Tool: {tool}")
        print(f"[{label}] files: " + ", ".join(f"{k}" for k in s["files"]))
        return s

    def fresh(name):
        # Each root in a drawer of its own: on a host the root's data are in
        # its parent's .apkg (or beside it, earlier layout), so copying that
        # drawer copies the root with all its data and nothing of another.
        root, work = t / name / "root", t / f"{name}-work"
        root.parent.mkdir(parents=True, exist_ok=True)
        rc, txt = apkg("channel-update", root, t / "chan-1", cid, "aros-base", "--policy", policy,
                       "--target", "x86_64-aros-v1-native", "--yes")
        assert rc == 0, txt
        work.mkdir(parents=True, exist_ok=True)     # the staging drawer exists, as on Update:Work/Stage
        return root, work

    # 1-4: stage A, lose its store, system-boot refuses
    root, work = fresh("main")
    out["installed"] = state(root, work, "installed 1")
    rc, txt = apkg("system-stage", root, work, cid, "aros-base", t / "chan-A")
    print(f"[stage A] rc {rc}: {txt[-300:]}")
    if rc != 0:
        sys.exit("staging A did not work; nothing below would mean anything")
    out["stage_A"] = {"rc": rc, "out": txt[-300:]}
    pend_A = (work / "Pending").read_bytes() if (work / "Pending").is_file() else None
    if (work / "Pending").is_dir():
        pend_A = json.dumps(snapshot(work / "Pending", work / "Pending")).encode()
    out["after_stage_A"] = state(root, work, "after stage A")
    shutil.rmtree(work / "Store")
    print("[store] WORK/Store removed")
    rc, txt = apkg("system-boot", root, work, cid, "aros-base", "--policy", policy, "--yes")
    print(f"[boot 1] rc {rc}: {txt[-300:]}")
    out["boot_1"] = {"rc": rc, "out": txt[-400:]}
    out["after_boot_1"] = state(root, work, "after refused boot")
    rc, txt = apkg("inspect", root)
    out["inspect_after_boot_1"] = txt[-400:]
    print(f"[inspect] {txt[-200:]}")
    # 5-6: stage B
    rc, txt = apkg("system-stage", root, work, cid, "aros-base", t / "chan-B")
    print(f"[stage B] rc {rc}: {txt[-300:]}")
    out["stage_B"] = {"rc": rc, "out": txt[-400:]}
    out["after_stage_B"] = state(root, work, "after stage B")
    for p in sorted(work.rglob("*")):
        if p.is_file() and p.stat().st_size < 4096 and "Store" not in p.parts:
            print(f"[work file] {p.relative_to(work)}: {p.read_text(errors='replace')[:300]!r}")
    # 7-8: system-boot again, A's channel reachable / not reachable
    for reach in ("reachable", "unreachable"):
        # The root's drawer with its home (.apkg: journal, history, stores),
        # or with its sibling drawers in the earlier layout.
        r2, w2 = t / reach / root.name, t / f"{reach}-work"
        shutil.copytree(root.parent, r2.parent, symlinks=True)
        shutil.copytree(work, w2)
        moved = []
        if reach == "unreachable":
            for c in ("chan-A", "chan-B", "channel"):
                if (t / c).exists():
                    (t / c).rename(t / (c + ".away")); moved.append(c)
        rc, txt = apkg("system-boot", r2, w2, cid, "aros-base", "--policy", policy, "--yes")
        print(f"[boot 2, A {reach}] rc {rc}: {txt[-300:]}")
        out[f"boot_2_{reach}"] = {"rc": rc, "out": txt[-400:]}
        out[f"after_boot_2_{reach}"] = state(r2, w2, f"after boot 2, {reach}")
        for c in moved:
            (t / (c + ".away")).rename(t / c)
    # offline: stage A normally, remove every channel, apply
    r3, w3 = fresh("offline")
    rc, txt = apkg("system-stage", r3, w3, cid, "aros-base", t / "chan-A")
    for c in ("chan-A", "chan-B", "channel"):
        (t / c).rename(t / (c + ".away"))
    rc, txt = apkg("system-boot", r3, w3, cid, "aros-base", "--policy", policy, "--yes")
    print(f"[offline boot] rc {rc}: {txt[-200:]}")
    out["offline_boot"] = {"rc": rc, "out": txt[-300:]}
    out["after_offline_boot"] = state(r3, w3, "after offline boot")
    for c in ("chan-A", "chan-B", "channel"):
        (t / (c + ".away")).rename(t / c)
    print(json.dumps({k: v for k, v in out.items() if not isinstance(v, dict) or "files" not in v}, indent=1)[:6000])
    if not a.keep:
        shutil.rmtree(t)


if __name__ == "__main__":
    main()
