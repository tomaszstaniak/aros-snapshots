#!/bin/bash
# host.sh HOST-APKG WORK VERSIONS: the store test's steps on the host
# (Linux, apkg's POSIX file layer): the same packages and channels as the
# AROS run (packages.sh), sizes after every step (store.txt), and an
# installation interrupted by kill -9 as soon as apkg wrote its decision.
set -u
A=$1 W=$2 N=$3; cd "$W"; chan=$(cat chan.id); R=$W/roots; rm -rf "$R"; mkdir -p "$R"
st() { grep -o 'status=[0-9]* outcome=[0-9]*' "$1" | tail -n 1; }
# A root's data: its drawer in the home (apkg root-data, layout 2; on a host
# the home is the root's parent's .apkg) or its sibling drawers ROOT.apkg-*
# (the earlier layout).
size() { python3 - "$R" "$1" "$A" <<'PY' >> store.txt
import os, subprocess, sys
root, label, apkg = sys.argv[1:]
def walk(p):
    if os.path.isfile(p): return os.path.getsize(p)
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(p) for f in fs if not os.path.islink(os.path.join(d, f)))
roots = sorted({e.split('.')[0] for e in os.listdir(root)} - {''})
out = []
for r in roots:
    cat = {'files': 0, 'registry': 0, 'archives': 0, 'objects': 0, 'history': 0, 'other': 0}
    d = subprocess.run([apkg, 'root-data', os.path.join(root, r)], capture_output=True, text=True)
    data = d.stdout.strip() if d.returncode == 0 else ''
    if data and os.path.isdir(data):
        for e in os.listdir(data):
            cat[e if e in ('archives', 'objects', 'history') else 'other'] += walk(os.path.join(data, e))
    for e in os.listdir(root):
        p = os.path.join(root, e)
        if e == r:
            reg = walk(os.path.join(p, '.apkg')) if os.path.isdir(os.path.join(p, '.apkg')) else 0
            cat['registry'] += reg; cat['files'] += walk(p) - reg
        elif e.startswith(r + '.apkg-archives'): cat['archives'] += walk(p)
        elif e.startswith(r + '.apkg-objects'): cat['objects'] += walk(p)
        elif e.startswith(r + '.apkg-history'): cat['history'] += walk(p)
        elif e.startswith(r + '.'): cat['other'] += walk(p)
    out.append(f"{r}: " + ' '.join(f'{k}={v // 1024}K' for k, v in cat.items()) + f" total={sum(cat.values()) // 1024}K")
print(label.ljust(12), ' | '.join(out))
PY
}
# confirm ARGS...: an apkg command that wants --confirm DIGEST, run twice.
confirm() { local d; d=$("$A" "$@" 2>&1 | sed -n 's/.*--confirm \([0-9a-f]\{64\}\).*/\1/p' | head -n 1)
  if [ -n "$d" ]; then "$A" "$@" --confirm "$d"; else "$A" "$@"; fi; }
: > store.txt
"$A" init "$R/apps" x86_64-aros-v1-native policy.json --yes >/dev/null
"$A" init "$R/sys" x86_64-aros-v1-native policy.json --yes >/dev/null
size 0
for v in $(seq 1 "$N"); do
  [ "$v" = 1 ] || "$A" source-remove "$R/apps" T --yes >/dev/null
  "$A" source-add "$R/apps" T "$W/chan$v" "$chan" --yes >/dev/null
  "$A" source-install "$R/apps" app --yes > app-$v.txt 2>&1
  "$A" channel-update "$R/sys" "$W/chan$v" "$chan" sysdemo --policy policy.json --yes > sys-$v.txt 2>&1
  echo "version $v.0: app $(st app-$v.txt), sys $(st sys-$v.txt)"
  size "$v"
done
confirm rollback-last "$R/apps" app > rb-app-1.txt 2>&1; echo "rollback app before prune: $(st rb-app-1.txt)"; "$A" list "$R/apps" | grep -i "app" || true
confirm rollback-last "$R/sys" sysdemo > rb-sys-1.txt 2>&1; echo "rollback sys before prune: $(st rb-sys-1.txt) $(grep -v '^status' rb-sys-1.txt | head -1)"
size rolled-back
"$A" source-install "$R/apps" app --yes > again-app.txt 2>&1; "$A" channel-update "$R/sys" "$W/chan$N" "$chan" sysdemo --policy policy.json --yes > again-sys.txt 2>&1
echo "updated again: app $(st again-app.txt), sys $(st again-sys.txt)"
size before-prune
"$A" prune "$R/apps" > prune-apps.txt 2>&1; "$A" prune "$R/sys" > prune-sys.txt 2>&1
echo "prune apps: $(cat prune-apps.txt | tr '\n' ' ')"; echo "prune sys: $(cat prune-sys.txt | tr '\n' ' ')"
size after-prune
confirm rollback-last "$R/apps" app > rb-app-2.txt 2>&1; echo "rollback app after prune: $(st rb-app-2.txt) $(grep -v '^status' rb-app-2.txt | head -1)"
confirm rollback-last "$R/sys" sysdemo > rb-sys-2.txt 2>&1; echo "rollback sys after prune: $(st rb-sys-2.txt) $(grep -v '^status' rb-sys-2.txt | head -1)"
"$A" verify "$R/apps" app --strict | tail -n 3 | tr '\n' ' '; echo
d=$(dirname "$(find "$R/apps" -path '*/App/f5' | head -n 1)"); echo "the application's drawer: ${d#$R/}"
rm -f "$d/f5"; echo damaged > "$d/f6"; "$A" verify "$R/apps" app --strict | grep -E '^(changed|missing) ' | tr '\n' ' '; echo
"$A" repair "$R/apps" app --yes > repair-app.txt 2>&1; echo "repair app after prune: $(st repair-app.txt)"
"$A" verify "$R/apps" app --strict | tail -n 3 | tr '\n' ' '; echo
rm -f "$R/sys/Libs/f9"; echo damaged > "$R/sys/Libs/f10"; "$A" verify "$R/sys" sysdemo --strict | grep -E '^(changed|missing) ' | tr '\n' ' '; echo
"$A" repair "$R/sys" sysdemo --yes > repair-sys.txt 2>&1; echo "repair sys after prune: $(st repair-sys.txt)"
"$A" verify "$R/sys" sysdemo --strict | tail -n 3 | tr '\n' ' '; echo
size end
# Interrupted installation: kill -9 as soon as the decision is written.
"$A" init "$R/rec" x86_64-aros-v1-native policy.json --yes >/dev/null
"$A" source-add "$R/rec" T "$W/chanrec" "$chan" --yes >/dev/null
data=$("$A" root-data "$R/rec" 2>/dev/null) && tx=$data/transaction || tx=$R/rec.apkg-transaction
"$A" source-install "$R/rec" many --yes > rec-install.txt 2>&1 &
pid=$!
python3 - "$tx/decision" "$pid" <<'PY'
import os, signal, sys, time
path, pid = sys.argv[1], int(sys.argv[2]); start = time.time()
while time.time() - start < 600:
    if os.path.exists(path):
        os.kill(pid, signal.SIGKILL); print(f'killed {time.time() - start:.2f} s after the start, at the decision'); break
    try:
        os.kill(pid, 0)
    except OSError:
        print('apkg finished before its decision was seen'); break
    time.sleep(0.0005)
PY
wait $pid 2>/dev/null
placed=$(find "$R/rec" -type f 2>/dev/null | wc -l)
echo "killed: decision $( [ -e "$tx/decision" ] && echo present || echo absent ), files placed $placed of 300"
"$A" inspect "$R/rec" > inspect-pending.txt 2>&1; echo "inspect while pending: $(st inspect-pending.txt)"
"$A" source-install "$R/rec" many --yes > install-pending.txt 2>&1; echo "another change while pending: $(st install-pending.txt)"
"$A" recover "$R/rec" > recover.txt 2>&1; echo "recover: $(st recover.txt)"
"$A" inspect "$R/rec" > inspect-end.txt 2>&1; echo "inspect after: $(st inspect-end.txt)"
"$A" list "$R/rec" | grep -q '^many' && "$A" verify "$R/rec" many --strict | tail -n 2 | tr '\n' ' '; echo
"$A" source-install "$R/rec" many --yes > install-after.txt 2>&1; echo "install after recovery: $(st install-after.txt)"
size rec
