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

**Settings for applications.** Files in `overlay/Packages/dockbar/` set up an
application that apkg installs. The README explains it under "Settings and
files for applications".

**The icon of the ISO stays on the ISO.** `overlay/disk.info` and
`overlay/.backdrop` used to be copied to every system installed from the disc.
Now an installed system has the icon AROS gives such a disk. On systems that
have your disc's icon already, an update leaves it, because apkg cannot know that
the user did not choose it. `Delete SYS:disk.info` brings back the one of AROS.
If the file was called `Disk.info` in your overlay, it was part of the
system's package, and the update removes it unless the user has changed it.

**Your logo in Fastfetch.** The README shows it under "Customising your
distribution", and `example/` has it.

**Updates without a server.** A distribution without `system_source` now has its
release on the boot ISO, and `Tools/UpdateSystem` on the ISO updates or repairs an
installed system in windows. If your `system_source` was never a real address,
take the line out. The README explains it under "How installed systems are
updated".

**Your repository can change.** A new `[repository]`, or a new address for it, no
longer stops system updates. The README explains it under "Adding or changing
your repository".

**Versions are checked first.** A version apkg cannot order, such as `2.0 RC1`,
stops the build with a proposal (`2.0-rc1`). `display_version` is for people.

**Sample addresses are refused** in a release build. `--test-build` accepts them.

**A quicker end of the installation.** The applications are checked in one pass,
and `finish.log` lists the files only when something does not match.

**Shorter paths.** New installations have `SYS:Packages/dockbar/Dockbar`, as
with apkg 0.8. Kit 1.0.0 and the first candidates of 1.1 installed
`SYS:Packages/dockbar/Dockbar/Dockbar`. Look for the long paths in your
overlay: in menus, docks, scripts and `S/User-Startup`. Installed systems keep
the long ones when they are updated.

**Leaving out parts of the snapshot** with `ISOREMOVE`, and no
`Fonts/fontcache` in the system: AROS writes that file itself.

**Systems above 2 GiB.** Kit 1.0.0 stopped with `apkg-build: authoring
status=2` when the system's files came to 2 GiB or more. This kit divides such
a system into several packages by itself. Your files, `distribution.toml` and
the update command stay as they are. The README explains it under "Large
distributions".

**Your own `Tools/InstallAROS-Post-Install`** keeps its bytes. Kit 1.0.0 damaged
letters beyond ASCII in it.

**Progress.** The end of an installation, an update and a repair say what they
are doing and how far they are. With Kit 1.0.0 the screen stood still, for a
large system for many minutes.

**Two disks with the same name.** With Kit 1.0.0 an update could change the
wrong disk when two connected disks had the same volume name, and end without
an error. The apkg of this kit stays on the device it was given and refuses a
name that two disks share. The ISO's apkg does the work, so an update from a
new ISO is safe for systems made with Kit 1.0.0 too.

**Messages.** A build that stops says why, with the package, its size and the
limit. Lines that begin with `note` are for your information and stop nothing.

**Checks before the download.** A name that cannot be used is reported with its
path, its bytes and the reason before the snapshot is fetched. The finished
system is checked for names AROS cannot tell apart, and the ISO is read back.

## Systems installed from a Kit 1.0.0 ISO

They are updated as before, from the boot ISO of the new release:

    Execute S:apkg-update-system DH0:

The ISO brings its own apkg 1.1 and the updated system has it too. This works
with and without names beyond ASCII.

One thing is lost until then. apkg 1.0 does not read names beyond ASCII. As
soon as your system channel has one release with such names, a system that
still has apkg 1.0 cannot read that channel from the network: it refuses it,
changes nothing and goes on working, but it no longer sees that a new release
exists. Tell your users about the new ISO yourself. Applications from your
repository and from AROS Packages are not affected.

If you want no such gap, first publish one release made with this kit without
such names. A system that took it has apkg 1.1 and reads the later ones.

apkg 1.0 also cannot manage applications that this kit's apkg installed: it
refuses the drawer `SYS:Packages` and leaves it as it is. The programs still
start, and a newer apkg manages them again.

There is no way back from a system with such names to apkg 1.0: its records
hold names the older program cannot read.

## This is a release candidate

The way the names are written in packages is new and may still change before
apkg 1.1 is final. Try it on a disk you can install again, and do not publish
a system channel with such names to your users yet. Without such names the
packages and channels are written as Kit 1.0.0 wrote them.
