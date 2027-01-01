# AROS Distribution Kit

This kit builds an installable AROS distribution for x86_64 PCs (mainline
AROS, ABIv1) without building AROS, apkg or PkgManager yourself. You bring a
`distribution.toml`, your own files and packages, and your signing keys. The
kit takes a system snapshot from aros-snapshots and builds three things:

- a boot ISO that installs your system with InstallAROS,
- your software repository (`repository/`), signed with your keys, if
  you want one: without `[repository]` in `distribution.toml` your users
  get their applications from AROS Packages only,
- your system channel (`channel/`), from which installed systems take
  their updates.

## Quick start

**You need** Linux with Python 3.11 or later, xorriso, curl, a C compiler,
make and zlib (Debian or Ubuntu:
`apt install python3 xorriso curl build-essential zlib1g-dev`).

**Do**

```sh
curl -LO https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-@KIT_VERSION@/aros-distribution-kit-@KIT_VERSION@.tar.gz
curl -LO https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-@KIT_VERSION@/aros-distribution-kit-@KIT_VERSION@.tar.gz.sha256
sha256sum -c aros-distribution-kit-@KIT_VERSION@.tar.gz.sha256
tar xzf aros-distribution-kit-@KIT_VERSION@.tar.gz
cd aros-distribution-kit-@KIT_VERSION@
cp -R example my-distribution
./make-keys.sh my-distribution/keys
./build-distribution.sh my-distribution out --test-build
```

**Check** that `out/` holds `example-aros-1.0.iso`. Start it in QEMU or
on a PC, install with InstallAROS, and after the first start PkgManager
in `SYS:Utilities` lists your programs and AROS Packages.

Then make it yours: name, version, addresses and files in
`my-distribution/` ([your first build](#your-first-build)), and build with
`--publish` instead of `--test-build`. Without a server of your own, take out
`[repository]` and `system_source` and build with neither option.

**Your own AROS build instead of a snapshot.** Replace the line
`snapshot = ...` in `distribution.toml` with
`iso = "/path/to/your-aros.iso"`. The kit takes the ISO a mainline
AROS x86_64 PC build writes, and your system is packed as it is. This is
how the managed snapshot is made from the plain mainline ISO.

## What the kit makes

`KIT.json` names the exact versions inside: the kit's version, apkg's
release and the arospkg commit of its engine, the AROS builds of `C:apkg` and `Utilities/PkgManager` with their SHA-256, and
the aros-snapshots commit of the scripts. `SHA256SUMS` covers every file.

## Getting the kit

This kit is published at

- https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-@KIT_VERSION@/aros-distribution-kit-@KIT_VERSION@.tar.gz
- https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-@KIT_VERSION@/aros-distribution-kit-@KIT_VERSION@.tar.gz.sha256

Check the archive against the `.sha256` file, then unpack it. `KIT.json`
names the apkg inside. A `distribution.toml`, an overlay and keys made for
Kit 1.0.0 work as they are; [MOVING-FROM-1.0.0.md](MOVING-FROM-1.0.0.md)
says what is new and how installed systems follow.
The kit refuses an ISO whose apkg setup it does not know and
tells you to use a newer kit.

## What is in the kit

| Path | What it is |
|---|---|
| `bin/apkg`, `bin/PkgManager` | apkg and PkgManager for AROS x86_64 ABIv1, shipped in your ISO |
| `apkg/` | the apkg engine source (from arospkg); the build makes the host `apkg` from it with `make` |
| `scripts/` | `make-distribution.py` and the scripts it uses |
| `example/` | a working distribution drawer: `distribution.toml`, an overlay, one package of your own |
| `make-keys.sh` | makes your keys, once |
| `build-distribution.sh` | builds a release |
| `MOVING-FROM-1.0.0.md` | what changes for a distribution made with Kit 1.0.0 |
| `build-distribution.yml` | the same as a GitHub Actions workflow for your own repository |

## Your first build

You need Linux with Python 3.11 or later, xorriso, curl, a C compiler,
make and zlib (on Debian or Ubuntu:
`apt install python3 xorriso curl build-essential zlib1g-dev`). The kit
is tested on Ubuntu 24.04. It does not work on macOS: apkg's package
builder refuses the extended attributes macOS adds to files.

1. Copy `example/` to a drawer of your own and edit `distribution.toml`:
   your distribution's name and version, the snapshot (a nightly's tag
   such as `"snapshot-20261213-ac8f8469"`; for a system that apkg
   manages from the first start, base on the managed snapshot
   `snapshot-20261213-ac8f8469-r2` once it is published; or the name of a published
   reference snapshot, `"YYYY.MM"`, listed in `references/README.md` of
   aros-snapshots), and the
   address where you will publish `repository/` (`[repository] endpoint`), or
   take `[repository]` out. If installed systems are to find new releases over the network, add the
   address of `channel/` (`system_source`); without it they are updated
   [from the boot ISO](#how-installed-systems-are-updated). Put your files into `overlay/`
   and your own packages into `packages/`. Every key is explained in
   `docs/making-a-distribution.md` of aros-snapshots.

   `[repository]` may also name who publishes it, as
   `publisher = "Example team"`. The kit writes `channels.json` into
   `repository/`, with the repository's name, publisher and channel, so
   people can add your repository by its `endpoint` address alone:
   `apkg source-add SYS:Packages ENDPOINT`, or in PkgManager
   **Settings > Preferences > Add...**. Your own installed systems list it
   already. On other systems apkg adds it only after the trust policy of
   `SYS:Packages` accepts your key.
2. Make your keys once:

       ./make-keys.sh my-distribution/keys

   Keep a copy of that drawer offline and never commit it. If you lose the
   channel key, every installed system has to be told to trust a new one.
   The line the script prints is the same keys in one string, for CI
   secrets.
3. Write a small script that copies a drawer to its address. It is
   called as `publish.sh repository DIR` and `publish.sh channel DIR`,
   twice for each: first with everything but the file `current`, then
   with `current` alone, so an installed system never sees the new index
   before the files it names. It only adds files; it never deletes any,
   because systems may still be reading the previous index. For example:

       #!/bin/sh
       case $1 in
         repository) rsync -a "$2/" me@my-server:/srv/www/packages/x86_64-aros-v1-native/ ;;
         channel)    rsync -a "$2/" me@my-server:/srv/www/system/pc-x86_64/ ;;
       esac

   Before each call the drawer is checked for your private keys; if any
   of their bytes were there, nothing would be published.

4. Build:

       ./build-distribution.sh my-distribution out --publish ./publish.sh

   The repository (if you have one) is built and published first, because
   apkg checks it at its published address while it builds the ISO; the
   channel is published at the end. `out/` then holds the ISO, `repository/`, `channel/`,
   `system-policy.json`, `applications-policy.json`, `build.log`, `BUILD.json` and `SHA256SUMS`. Offer the ISO for download.
   `BUILD.json` records under `release` what the system says about itself
   in `SYS:S/Release`: your name and version, the exact snapshot and AROS
   commit, the platform, apkg and the system channel.

   A distribution with neither `[repository]` nor `system_source` has nothing to
   put on a server, and is built without `--publish`.

   To try things out before you have a server, use `--test-build` instead
   of `--publish`: the ISO then lists your repository by the drawer on
   your machine, and nobody else can use it.

## Leaving out parts of the snapshot

Put a file called `ISOREMOVE` beside `distribution.toml` to leave out files
and drawers of the AROS snapshot. Write one path a line, from the system's top
drawer:

    # The demo programs and their icon
    Demos
    Demos.info

    Prefs/Presets/Icons/Mason

Empty lines and lines that begin with `#` are skipped. A drawer goes with
everything in it. An icon is a file of its own, so `Demos` alone leaves
`Demos.info` behind; the build tells you when that happens. The lines are plain
names: patterns such as `*` or `#?` have no meaning in them. `example/ISOREMOVE`
has a few common choices, all switched off.

The build removes these paths from the snapshot first and copies your `overlay/`
afterwards, so your overlay can bring a drawer back with files of your own.
Then it signs what is left as the system package. Updates and repairs therefore
never bring back what you left out. When you add a path to the list for a later
release, systems that update to it lose those files too; files that users put
into the same drawers stay, and so may drawers that are now empty.

The build prints the number of files, drawers and bytes each path took away. A
path that is not in the snapshot gives a warning and the build goes on, so the
same list works with the next nightly. A path that leads out of the system
(`..`, `/`, a device name, a link) stops the build before anything is removed.
The build also stops when the list takes away something the ISO needs to start
or to install, unless your overlay has that file.

InstallAROS stops with questions when a drawer it copies is missing. So a drawer
you leave out whole, such as `Demos`, stays on the boot ISO as an empty one. The
installed system does not have it: the last step of the installation deletes
it, and only if it is empty. This is done for `Demos`, `Extras`, `Storage` and
`Rexxc`. Other drawers, such as `Fonts`, stay as empty ones, because the start
of AROS uses them. A drawer also stays while its icon does: list `Demos.info`
together with `Demos`.

People can install from such a system too, for example from a USB stick. The
icon `Tools/InstallAROS` then starts a small script that makes the missing
drawers, starts InstallAROS and deletes them again. InstallAROS itself is not
changed; the program is called `Tools/InstallAROS-Program` in such a system.
Start it with the icon, or in a Shell with `Execute SYS:Tools/InstallAROS`.

A system installed from an earlier release keeps its empty drawer when it is
updated. Nothing puts files back into it, and the user can delete it.

Names beyond ASCII follow the rule for the overlay, described next: with
`overlay_charset`, write `ISOREMOVE` in UTF-8 and the kit converts the names.
Without it, each name must have the bytes the snapshot has.

## Customising your distribution

Your own look is a matter of files in the overlay. These three are the ones
most distributions begin with. The last two are in `example/`, ready to change. Build `example/` as it is with
`--test-build` to see them.

### The icon of the ISO

    overlay/disk.info

This is the icon AROS shows for the boot disc. It stays on the disc. A USB
stick or a hard disk installed from it gets the icon AROS has for that kind of
disk, and if its user chooses another one, updates leave it alone. `Disk.info`
means the same file.

`overlay/.backdrop` stays on the disc too. It lists the icons that lie on the
desktop, and the one of the snapshot puts InstallAROS there. For icons on the
desktop of the installed system, keep the list under another name in a drawer
of yours and copy it in [your own post-install script](#your-own-post-install-script):

    Copy "SYS:Documentation/desktop-icons" "${INSTALLEDSYS}.backdrop"

### Your dock

Install Dockbar with `[packages] install` and give it your settings:

    overlay/Packages/dockbar/docks.config

Set up the dock in a running system, quit Dockbar and copy the file from
`SYS:Packages/dockbar`. The next section says how such files behave when the user
changes them or the program is updated.

### Your logo in Fastfetch

Fastfetch reads its settings from `ENVARC:fastfetch/config.jsonc`. Put that file
and your picture into the overlay:

    overlay/Prefs/Env-Archive/fastfetch/config.jsonc
    overlay/Prefs/Presets/Logos/ExampleAROS.png

The file names the picture:

    "logo": {
        "type": "kitty-direct",
        "source": "SYS:Prefs/Presets/Logos/ExampleAROS.png",
        "width": 26
    }

Any format works for which the system has a picture datatype. `width` is in
columns of text. Take the whole file from `example/`: it also lists the lines
Fastfetch prints, and you can change them. Nothing in
`SYS:Packages/fastfetch` is replaced, so Fastfetch updates as usual and your
logo stays.

Pictures need Limpet. In the ordinary Shell window Fastfetch shows its small AROS
logo in their place. A logo made of text is shown in both:

    "logo": { "type": "file", "source": "SYS:Prefs/Presets/Logos/ExampleAROS.txt" }

Limpet greets the user with it in every new window when it is told to. This is
`overlay/Prefs/Env-Archive/Limpet/Session.conf`, also in `example/`:

    session_start=fastfetch
    fastfetch=SYS:Packages/fastfetch/fastfetch
    fastfetch_look=file
    fastfetch_config=ENVARC:fastfetch/config.jsonc

The second line is needed because programs in `SYS:Packages` are not in the
Shell's path. In a Shell, `apkg run fastfetch` starts it. Without
`fastfetch_look=file` Limpet asks Fastfetch for a preset of its own, with the AROS
logo, and your `config.jsonc` is not read.

The files are settings, not parts of the programs: updates of Fastfetch and Limpet
leave them alone, and what the user sets in Limpet's Preferences wins.

`fastfetch -c aros-logo` still shows the AROS logo, because it asks for a preset of
the package.

## Settings and files for applications

Applications are installed in drawers of `SYS:Packages`, each under the name
apkg knows it by, such as `SYS:Packages/dockbar`. Files for them go into the same place in your
overlay:

    overlay/Packages/dockbar/docks.config
    overlay/Packages/dockbar/dock.pins
    overlay/Packages/dockbar/WidgetState/...

The application comes from its own package, with `[packages] install`. You do not
change the package. `example/` does this with a dock of its own for Dockbar.

The easiest way to make such files is to use the program: install your system
in a virtual machine, set the application up, quit it and copy the files it
wrote. A file that names a disk, such as `DH0:`, will not fit other
computers; `SYS:` does.

There are three sources of settings, and the later one wins:

1. what the application's author ships in the package,
2. your file from the overlay,
3. what the user changes afterwards.

An update of the application, an update of your distribution and a repair all
keep a file the user has changed. A file the user has not changed follows your
next release. If the user deletes your file, `apkg repair` of the system brings it back.

The overlay can also replace an application's icon, for example
`Packages/dockbar/Dockbar.info` with tool types of your own. It cannot replace a
program or any other file the package is signed with: the build stops and names
the file. To ship a changed program, make it a package of your `[repository]`.

Drawers of your own are fine too:

    overlay/Packages/MyTools/Tool
    overlay/Packages/MyTools/Tool.info
    overlay/Packages/MyTools/ReadMe

They are part of your system package, not separate applications, so PkgManager
does not list them. Programs in them always follow your release; for the other
files the rules above hold. If something should be updated or removed on
its own, make it a package.

When someone installs from a USB stick onto a hard disk, the disk gets your
settings as you made them, not what the user of the stick changed. Files over
256 KB and programs are copied as they are on the stick.

Applications installed with Kit 1.1.0-rc5 or older have one more drawer in
their path (`SYS:Packages/dockbar/Dockbar/Dockbar`) and keep it when they are updated. Your
settings in `Packages/dockbar` do not reach them; new installations have
the short path, `SYS:Packages/dockbar/Dockbar`.

The build leaves `Fonts/fontcache` out of the ISO, also when your overlay has one.
AROS writes this file itself from the fonts it finds.

## File names beyond ASCII

A name on AROS is a row of bytes. AROS shows them as ISO-8859-1 unless the
user has set up another 8-bit character set, and a program finds a catalog
only when the drawer's name has the very bytes of the language's name: for
`français` in ISO-8859-1 the byte `E7`, not the two bytes UTF-8 has.

If your overlay comes from git or a desktop system, its names are most
likely UTF-8. Say which character set AROS is to have them in:

    overlay_charset = "iso-8859-1"

The kit then writes every overlay name in that set and refuses a letter the
set does not have. The sets are ISO-8859-1 to 5, 7, 9, 10 and 13 to 16; one
overlay has one set. The content of your files is never changed.

Without `overlay_charset` names are written with the bytes they have on your
disk. On Linux that can be any set, such as names unpacked from an Amiga
archive, also different ones side by side.

Before anything is downloaded or published the build stops, and names the
file, when a name has a control character, `:`, `\` or `"`, is longer than
100 bytes, differs from another only in upper and lower case, belongs to
apkg, or is an `.ameta` file. At the end it reads the names back from the
ISO.

## Large distributions

There is nothing to set for a system of several gigabytes. An apkg package
holds at most 2 GiB, so above 1.5 GiB the kit divides the system files between
several packages: `aros-base` keeps the system, and large drawers of yours get
packages of their own, such as `aros-base-games` or `aros-base-extras-media`.
The build prints the list. `aros-base` needs all of them, so installing and
updating work as with one package, with the same commands.

The next release keeps the division. A new file goes to the package its drawer
is in, and a package whose files did not change is not made again, so your
users do not download it again. That works only if you build with
`--previous`, which continues your channel.

Installing such a system takes longer at the end. After the last copy
InstallAROS shows "Running post-install script" for some minutes while the
rest of your drawers is copied and every file is checked. A window called
"Finishing the installation" says what is being done and how far it is. Tell
your users not to switch the computer off while it is open. An update and a
repair show the same in the Shell they were started from.

Limits, checked before the snapshot is downloaded:

- One file can be at most 1.5 GiB.
- The list of all files of the system can be at most 16 MiB, which is roughly
  55,000 files. Put a drawer with very many small files into an archive, or
  offer it as a package of your repository.
- The build needs free space in `TMPDIR` (or `/tmp`) of about six times
  the size of the overlay and 2 GiB more, and with `--previous` three times the
  size of the `channel/` you give it. It says so when there is too little.

The list of your system channel has the same limit, and it holds every release.
When it is full, the kit removes the oldest releases from the new `channel/`;
at least two stay. Systems of any age still update, because an update always
goes to the newest release. The drawer you gave with `--previous` is not changed.

## Your own post-install script

InstallAROS runs `SYS:Tools/InstallAROS-Post-Install` after its last copy, with
the new system's volume in `$INSTALLEDSYS`. If your overlay has that script,
the kit keeps it byte for byte, in the character set you wrote it in, and adds
steps for apkg before its first line and after its last one. The last line does
not need a line end.

Leave your script with `Skip` to a label at its end. `Quit` ends the whole
script, including the steps after yours; the new system then finishes its
installation when it starts for the first time. The build warns you about
`Quit`. Do not copy `SYS:Packages` in your script: the kit's own steps bring it
to the new system, and a copy made earlier is in their way. Your script should
not change files that belong to the system, because the check that follows
compares them with their package.

InstallAROS says "Congratulations" even when a post-install script fails. If the
installation of the applications did not finish, a requester says so before
that page and names the log, `SYS:System/apkg/finish.log` on the new system.

## The next release

Raise `version` in `distribution.toml`, change what you want, and build
with what you published last time, so the new release is added to it:

    ./build-distribution.sh my-distribution out --previous published --publish ./publish.sh

`published/` is a copy of the last `out/`; its `channel/` and `repository/` are
what counts. Without a server of your own leave `--publish` out, but keep that
copy: a release built without it starts a new channel, and installed systems do
not take it.

Keep the same keys. Installed systems accept system files signed with them and
with no others.

New and updated applications appear in PkgManager on the running system. The
system itself is updated from another disk, which the next section describes.

### Version numbers

apkg decides by `version` and `revision` what is newer. A version is numbers
with dots, and a release before the final one has `-test1`, `-preview1` or `-rc1`
after them. Each of these replaces the one before it:

| `version` | `revision` | |
|---|---|---|
| `"1.9"` | | |
| `"2.0-rc1"` | | a release candidate of 2.0 |
| `"2.0-rc2"` | | |
| `"2.0"` | | the final one is newer than its candidates |
| `"2.0"` | `2` | the same version built again, for example with a corrected file |
| `"2.0.1"` | | |

The build stops before it downloads anything when apkg could not order the
version, as with `2.0 RC1` or `2.0 alpha`, and says what to write instead. It
also stops when your channel already has a newer release. `-test`, `-preview` and
`-rc` of one version have no order between them: stay with one of the three
until the final version.

If you want people to read something else, add it:

    version = "2.0-rc1"
    display_version = "2.0 RC1"

`display_version` is what `SYS:S/Release` and PkgManager show for the
distribution. The list of packages and the order of updates go by `version`.

## How installed systems are updated

The system on a disk is updated while another system runs, as a rule the boot ISO
of the new release. Applications and the user's files and changed
settings stay.

| Your `distribution.toml` | The boot ISO holds the release | Over the network |
|---|---|---|
| neither line | yes | no |
| `system_source = "https://..."` | no | yes |
| `system_source` and `local_updates = true` | yes | yes |

Without `system_source` you need no server. The ISO has the drawer `SystemUpdate`
with the signed packages of its release; it is not installed on any disk. It
makes the ISO larger by about the size of your system. When the ISO would grow
over 4 GiB, the build leaves the drawer out and says so. Then give your users a
copy of `out/channel` too, for example on a USB stick, or write
`local_updates = true` to have it on the ISO all the same.

**What your users do.** Start the computer from the new ISO and open
`Tools/UpdateSystem`. It asks whether to update or repair and where the release is
(this medium, a drawer or another disk, the network if you have an address). If
this medium holds no release, it says so and asks again. Then it finds the
installed systems by itself and shows for each one its device, such as `DH0:`, and
what is installed there, before it changes anything. *Repair* puts back system
files that were changed or deleted.

In a Shell the same is

    Execute S:apkg-update-system DH0:
    Execute S:apkg-repair-system DH0:

from the ISO itself, or from your address if the ISO does not hold the release. To
name the place:

    Execute S:apkg-update-system DH0: CHANNEL=DU0:channel
    Execute S:apkg-update-system DH0: NETWORK

**A computer without a DVD drive.** AROS does not start from an ISO written to a
USB stick as an image. Make the stick with InstallAROS from the new ISO, in a
virtual machine or on another computer. InstallAROS does not copy the release,
so copy it too:

    Copy "Example AROS:SystemUpdate" DU0:SystemUpdate ALL

(the first name is your ISO's volume, `DU0:` the stick). Started from that stick,
everything works as from the ISO: *This medium* in `Tools/UpdateSystem` is then the
stick.

Before the first change the update reads the signed list and every package of the
release and checks them. The return code is 0 when all of it is done. Otherwise the
reason is above in the window; run the command again once the cause is fixed (a
full disk, no network): it finishes or undoes what was started. A repair goes on
with the other packages when one cannot be repaired, names it, and does not
return 0.

All three ways use the same signatures. A medium on which that check finds a
damaged or changed package, one with other keys, a disk that holds no such
system, and the system that is running are refused before the first change. The
check is no backup: a drive can also fail later, while the update is written.

Give the name of the device, such as `DH0:`. Two connected disks can both be
called `AROS:`, for example a computer's own disk and a USB stick with the same
system. That name is then refused. `Info` in a Shell shows which device is which;
the second of two partitions called `DH0` is `DH0.1:`.

**Systems made with earlier kits**, from 0.9.0-rc1 on, are updated the same way
from an ISO built with this kit. It does not matter which address was written into
them. A system whose `S/Release` names a sample address such as `example.org` gets
the real one, or the ISO, with the update.

The build refuses sample addresses (`example.org` and the like) unless you
build with `--test-build`.

## Adding or changing your repository

You can add `[repository]` in a later release, move it to another address, or
take it out. The system is updated as always. The list of repositories belongs
to the installed system and its user, so a system update does not change it. After
the update your users run, on the updated system,

    Execute S:apkg-approve-changes SYS:

It compares the system with the release and asks before each change:

- **a new publisher**: it shows the key your applications are signed with. Nothing
  is accepted without a yes;
- **a new address** with the same keys: it reads the new address first. If that
  fails, the old one stays. A repository the user switched off stays switched
  off; if that did not work, the command says so and does not return 0;
- **an entry of the user's own** stays as it is: a repository of theirs that has
  your repository's name, or yours under a name they gave it. The command says so;
- **a new `system_source`**: PkgManager then looks for system updates there;
- **a repository you no longer have**: list it in `distribution.toml`, and the
  command offers to take it off the list. Applications from it stay installed, and
  can be repaired and removed:

      [[withdrawn_sources]]
      name = "Example AROS"
      channel = "84482dc1f057cafe8aedd60c360be6d4"

  `channel` is the repository's `channel_id` in `BUILD.json` of the last release
  that had it.

Repositories and keys the user added stay in every case. One combination cannot be
done yet: a user who has accepted keys of their own for `SYS:Packages`, and a
release with a new publisher. apkg 1.1 can only replace the whole list of keys, so
the command says so and changes nothing. The system update is not affected. Such a
user can make one list with both, `applications-policy.json` of your release and
their own, as [Create a repository](https://github.com/tomaszstaniak/arospkg-index/blob/main/docs/create-a-repository.md)
shows for `policy-combined.json`, accept it with `apkg policy SYS:Packages FILE`,
and run the command again. The same happens when you drop a `trust` file, so leave
the one of a repository you withdraw in `distribution.toml`.

If you ever lose the key of the *system channel* and make new ones, installed
systems refuse your next release until their users accept the new keys, from its
boot ISO: `Execute S:apkg-approve-changes DH0:`. The build warns you when this is
so. Nobody can check for them that the new keys are yours, so publish the reason.

## On GitHub Actions

Copy `build-distribution.yml` to `.github/workflows/build.yml`. Save the line
printed by `make-keys.sh` as the `DISTRIBUTION_KEYS` secret. For later builds
keep the previous `channel/` and any `repository/` under `published/`.

For offline distributions leave **Publish** unchecked. Download the build
artifact from the workflow run. If you configure a server, commit your
`publish.sh`, add any secrets it needs (such as `PUBLISH_SSH_KEY`) and select
**Publish**. A build with a server configured stops if publishing is disabled. The keys are unpacked into a private temporary drawer and
removed after the build. The build fails if any of their bytes reach the
results.

## What the kit depends on

The kit downloads only two things. It fetches the system snapshot you name
from the releases of github.com/tomaszstaniak/aros-snapshots, checked
against their SHA256SUMS (a reference snapshot through
`references/index.json` of that repository). Set `AROS_KIT_CACHE` to a drawer to
keep the snapshot for your next build. The kit fetches the applications you install from
AROS Packages, the shared catalogue, at the state `[aros_packages] pin`
names. Leave AROS Packages out (`enabled = false`) and install only from
your own repository if you want nothing else. Your repository, your
channel and your keys stay with you, on your own servers.
