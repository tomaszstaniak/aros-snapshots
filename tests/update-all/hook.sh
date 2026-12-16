#!/bin/bash
# Runs on the test machine when the guest asks (RESULTS:hostN): publishes
# new versions into the two repositories, takes repository B away and
# back, slows the server and stops it in the middle of a download.
# Environment: W (work drawer with keys, tools and the two served
# channels), SERVE (a command that starts the server).
set -u
n=$1
cd "$W"
pkg() {  # pkg REPO NAME VERSION [DEPENDS] [BYTES]
  local repo=$1 name=$2 version=$3 depends=${4:-} bytes=${5:-}
  local d="$W/src/$name-$version-$repo"; rm -rf "$d"; mkdir -p "$d/Drawer"
  local subdir; subdir=$(echo "$name" | sed 's/./\U&/')
  mkdir -p "$d/$subdir"; rmdir "$d/Drawer"
  printf 'Echo "%s %s from %s"\n' "$name" "$version" "$repo" > "$d/$subdir/$subdir"
  [ -n "$bytes" ] && head -c "$bytes" /dev/urandom > "$d/$subdir/data"
  local dep='[]'; [ -n "$depends" ] && dep="[\"$depends\"]"
  printf 'id = "%s"\nversion = "%s"\nrevision = 1\nsummary = "Update all test"\ncategory = "Utilities"\nkind = "data"\nsubdir = "%s"\narch = "x86_64"\nabi = "v1"\ndepends = %s\ndepends_checked = true\n' \
    "$name" "$version" "$subdir" "$dep" > "$d/$subdir.arospkg.toml"
  python3 "$T/apkg-build" "$d/$subdir" --output "$d.pkg" --sign "$W/author.key" --authority "$AUTH" --runtime native --engine "$A" >/dev/null
  local id; id=$([ "$repo" = a ] && echo "$CHAN_A" || echo "$CHAN_B")
  python3 "$T/apkg-channel" "$d.pkg" --directory "$W/www-$repo" --id "$id" --sign "$W/channel-$repo.key" --engine "$A" >/dev/null
}
echo "hook $n" >> "$W/hook.log"
case $n in
  0) pkg a lib 1.0; pkg a alpha 1.0 "lib >= 1.0"; pkg a beta 1.0 "lib >= 1.0"; pkg b gamma 1.0 ;;
  1) pkg a lib 2.0; pkg a alpha 2.0 "lib >= 2.0"; pkg a beta 2.0 "lib >= 2.0"; pkg b gamma 2.0 ;;
  2) pkg a alpha 3.0 "lib >= 2.0"; pkg b gamma 3.0 ;;
  3) pkg a alpha 3.1 "lib >= 2.0" ;;                       # after the preview
  4) pkg b beta 4.0 "lib >= 2.0" ;;                        # only in the later source
  5) pkg a beta 4.0 "lib >= 2.0" ;;                        # after the preview: the earlier source has it now
  6) pkg a alpha 5.0 "lib >= 2.0"; pkg b gamma 5.0 ;;
  7) mv "$W/www-b" "$W/www-b.away" ;;                      # repository B unreachable
  8) mv "$W/www-b.away" "$W/www-b"; pkg a alpha 6.0 "lib >= 2.0" ;;
  9) pkg a beta 7.0 "lib >= 2.0" 8388608; touch "$W/slow" ;;
  10) sudo kill "$(cat "$W/pid")" ;;                       # the network goes away mid-download
  11) rm -f "$W/slow"; $SERVE ;;
esac
echo "hook $n done" >> "$W/hook.log"
