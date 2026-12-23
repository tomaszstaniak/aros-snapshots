# Moving from Kit 1.0.0

Your `distribution.toml`, `overlay/`, `packages/` and keys work without a
change. Do not make new keys: installed systems trust the ones you have.

1. Unpack this kit beside the old one.
2. If your drawer has its own copies of `bin/apkg` or `bin/PkgManager`,
   remove them, so that the ones of this kit are used.
3. Raise `version` in `distribution.toml` and build with what you published
   last:

       ./build-distribution.sh my-distribution out --previous published --test-build

   and with `--publish ./publish.sh` once you are content with it.

## What is new

**File names beyond ASCII.** `Locale/Catalogs/français`, `Żółw.guide` or names
taken from an Amiga archive can be in the overlay. Kit 1.0.0 stopped at the
first of them with `status=2` and did not say which it was.

If your overlay's names are UTF-8, which they are after `git clone` or on most
desktops, and they are meant for AROS programs that look for ISO-8859-1 or
another 8-bit set, add one line to `distribution.toml`:

    overlay_charset = "iso-8859-1"

Without it the names keep the bytes they have. The README explains the rest
under "File names beyond ASCII".

**Checks before the download.** A name that cannot be used is reported with its
path, its bytes and the reason before the snapshot is fetched. The finished
system is checked for names AROS cannot tell apart, and the ISO is read back.

## Systems installed from a Kit 1.0.0 ISO

If your release has only ASCII names, nothing changes for them.

apkg 1.0 does not read names beyond ASCII. As soon as your system channel has
one release with such names, an installed 1.0.0 system can no longer check that
channel by itself: it refuses the channel, changes nothing and goes on working
as it is. Your users then update it once from the boot ISO of the new release:

    Execute S:apkg-update-system DH0:

The ISO brings its own apkg 1.1, and the updated system has it too, so later
updates work in the usual way.

To spare them that, first publish one release made with this kit without such
names. Systems that take it have apkg 1.1 and can read the next release with
the names in it. A system that skipped it needs the ISO.

There is no way back from such a system to apkg 1.0: its records hold names the
older program cannot read.
