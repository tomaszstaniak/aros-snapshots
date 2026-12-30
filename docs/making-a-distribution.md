# Making a distribution

This page is for distribution maintainers. It covers AROS x86_64 ABIv1 on
PC. It starts with the ten decisions you make before your first release,
each with a short answer and a link to the details further down.

To build first and read later, follow the kit's
[quick start](../kit/README.md#quick-start); for the next release,
[publish an update](publish-an-update.md).

## Ten decisions

### 1. Where do I get the base system?

From the [releases of AROS Snapshots](https://github.com/tomaszstaniak/aros-snapshots/releases).
Each one is a mainline AROS build of one commit, tested in QEMU, with its
ISO, SDK, sources, file list, manifest and checksums. PC releases are
called `snapshot-YYYYMMDD-commit`, Raspberry Pi releases
`raspi-snapshot-YYYYMMDD-commit`. Since 20261210 the PC ISO contains
`C:apkg`. The managed snapshot `snapshot-20261213-ac8f8469-r2` carries
apkg 1.0.0 as `C:apkg` and is managed by apkg.

You can also use an AROS you built yourself: put `iso = "your-aros.iso"`
in place of `snapshot` in `distribution.toml`, and the kit packs your
system as it is. The ISO must be an AROS x86_64 ABIv1 PC ISO as the
mainline build writes it. [Add apkg to an existing AROS build](https://github.com/tomaszstaniak/arospkg/blob/main/docs/add-apkg-to-your-aros.md)
also shows how to add apkg to such a system without building a
distribution.

### 2. Which snapshot do I choose?

The managed snapshot `snapshot-20261213-ac8f8469-r2`: its installed
systems are managed by apkg from the first start. Or a reference snapshot (named `YYYY.MM`; the first one is not published
yet), if you want a base that many others use too and that stays
downloadable for at least twelve months. A nightly, if
you need a fix that came later. Either way, read the checks the snapshot
passed in its release text, and install your ISO and update an older
installation before you publish (decision 9).

### 3. How does a reference snapshot differ from a nightly?

| | Nightly | Reference snapshot |
|---|---|---|
| Name | `snapshot-20261213-ac8f8469` | `YYYY.MM`, for example `2026.12` once published |
| Chosen | each night it builds, passes and is published | once a quarter, from the tested nightlies |
| Kept | as long as releases are kept | at least twelve months, in a release of its own |
| Files | built that night | the same nightly's files, copied and checked, nothing rebuilt |
| Changes later | no | no |
| ABI promise | none | none: a later snapshot may need programs rebuilt |

A reference snapshot is a nightly under a second, readable name. Each
target (PC, Pi, Pi SMP) can name a different nightly. The list is in
[references/](../references/README.md); programs read
[references/index.json](../references/index.json). The first reference
snapshot is not published yet.

A new reference snapshot updates nobody. Your distribution keeps its base
until you build a release on another one.

### 4. Can I make a distribution without the distribution kit?

Yes. [A distribution by hand](distribution-by-hand.md) shows the whole path
with apkg's own tools, curl, xorriso and python3: keys, a system package of
your tree, a signed channel, the ISO, the first registration of an
installed system and its updates. Nothing of this repository is needed.

### 5. How do I use the distribution kit?

Download the kit, copy its `example/` drawer, edit `distribution.toml` and
run `build-distribution.sh`. The kit brings the AROS builds of apkg and
PkgManager, so you build neither AROS nor apkg. Its `README.md` walks
through the first build and the next release. The kit is tested on Linux
(Ubuntu 24.04); it does not run on macOS. Distribution Kit 1.0.1 is at:
[aros-distribution-kit-1.0.1.tar.gz](https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-1.0.1/aros-distribution-kit-1.0.1.tar.gz)
([checksum](https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-1.0.1/aros-distribution-kit-1.0.1.tar.gz.sha256),
[release notes](https://github.com/tomaszstaniak/aros-snapshots/releases/tag/kit-1.0.1)).
Check the archive against its checksum before you unpack it.

Kit 1.0.1 carries apkg 1.0.0-r4 with PkgManager, builds the ISO with the
update and repair commands, the system policy and `SYS:S/Release`, and
accepts a reference snapshot by its name. Systems made with the earlier
kits 0.9.0-rc1 and 0.9.0-rc2 are updated from an ISO built with kit 1.0.0
the same way as any other system. The kit refuses an ISO whose apkg setup
it does not know and tells you to use a newer kit.

To work on the scripts or apkg themselves instead, see
[Building apkg and the scripts from source](building-apkg.md).

### 6. What do I keep in my own repository?

| Keep in git | Keep elsewhere |
|---|---|
| `distribution.toml` | `keys/`: offline, and as a CI secret; never in git |
| `overlay/` (theme, settings, your files) | `channel/` and `repository/`: on your server, and a copy of what you published last for the next build |
| `packages/` (your own programs and their manifests) | the ISOs: where users download them |
| `publish.sh`, and the kit's workflow if you build on GitHub Actions | |

The example's `.gitignore` already keeps the keys and every build result
out of git.

### 7. Where do applications, definitions and channels live?

| What | Where |
|---|---|
| Your definition, overlay and package sources | your git repository |
| Your system channel (`aros-base`, `apkg`) | your HTTPS server, at `system_source` |
| Your software repository (your packages) | your HTTPS server, at `[repository] endpoint` |
| AROS Packages applications | the catalogue at `https://apkg.cc/packages/<target>`; each archive stays on its author's server |
| On an installed system | applications in `SYS:Packages`, apkg's records in `SYS:.apkg` and `SYS:Packages/.apkg`, what the system is in `SYS:S/Release` |

### 8. How do I make the first release?

With the kit:

1. make your keys once (`./make-keys.sh my-aros/keys`) and keep a copy
   offline;
2. set `name`, `version = "1.0"`, `snapshot`, `system_source` and, if you
   have one, `[repository] endpoint` in `distribution.toml`;
3. put your files into `overlay/` and your programs into `packages/`;
4. build and publish: `./build-distribution.sh my-aros out --publish ./publish.sh`.
   Your repository goes out first, your channel at the end, each with the
   file `current` last;
5. offer `out/*.iso` for download, and install it once yourself.

The details of every setting are in [The definition](#the-definition).

### 9. How do I make the second release on another snapshot?

Change `snapshot` to the new one and raise `version`, change what else you
want, and build on what you published last:

```sh
./build-distribution.sh my-aros out --previous published --publish ./publish.sh
```

The channel then offers both releases. Before you announce it, install the
previous release, use it, and update it with the new ISO: that is what
your users will do. AROS Snapshots runs exactly this for three releases on
three snapshots, including an update that skips one
([its workflow](../.github/workflows/test-kit-lifecycle.yml)).

### 10. How does an existing user get the update?

Applications: PkgManager's **Update all**, from the running system, as soon
as your repository or AROS Packages offers them.

The system: from the boot ISO of the new release, with the installed disk
attached. `Tools/UpdateSystem` asks for the disk and does it. In a Shell (the
disk is `DH0:` here):

```text
Execute S:apkg-update-system DH0:
```

That updates `aros-base` and `apkg` together, keeps the user's files and
changed settings, removes the files your release dropped and can skip
releases (1.0 to 1.2). The command returns apkg's status: 0 when the
system was updated. If the machine stops in the middle, apkg finds the
unfinished update the next time it works on that disk and finishes or
undoes it; run the same command again. `Type SYS:S/Release` then shows the
new version, snapshot and AROS commit. [Using a distribution](using-a-distribution.md) is the page
for your users.

## The definition

The example's `distribution.toml`:

```toml
name = "Example AROS"
version = "1.0"
snapshot = "snapshot-20261213-ac8f8469"
keys = "keys"
channel = "channel"
# system_source = "https://your-server/system/pc-x86_64"
overlay = "overlay"
apkg = "apkg"
apkg_aros = "bin/apkg"
pkgmanager_aros = "bin/PkgManager"

[repository]
name = "Example AROS"
endpoint = "https://example.org/example-aros/packages/x86_64-aros-v1-native"
directory = "repository"
packages = ["packages/Welcome"]

[aros_packages]
enabled = true
system_packages = false
pin = "6a39b9c7e86804b06d17b29bddba716505b8cb62"

[packages]
install = ["limpet=0.16.2-r1", "eza=0.23.5-r4", "fastfetch=2.70.0-r7", "welcome=1.0-r1"]
```

Paths are relative to the file.

- `name` and `version` name your system. `version` is also the version of
  your system packages, so raise it for every update. Use dotted numbers
  (`1.0`, `1.1`, `2.0`): then aros-base depends on apkg of at least the
  same version (`apkg >= 1.1`), and a system update brings the package
  manager along. Your
  version is your own: it is neither the snapshot's date nor the ABI.
- `snapshot` is a nightly's tag, or the name of a published reference
  snapshot (`"YYYY.MM"`). The build downloads the ISO and
  checks it against the release's checksums, and for a reference snapshot
  also against the record the index names.
  With `iso = "file.iso"` you can use an ISO you already have.
- `keys` and `channel`: your keys, and the drawer your system channel is
  written to. The channel holds your system packages, `aros-base` and
  `apkg`.
- `system_source` is the address where you publish `channel`. Installed
  systems keep it as their update source (`apkg system-source SYS:` shows
  it). Leave it out and they are updated from the boot ISO, which then holds
  its release in `SystemUpdate`; `local_updates = true` puts it there with an
  address as well, `false` leaves it out. See "How installed systems are
  updated" in the kit's README.
- `display_version` (optional): the version people see, such as `"2.0 RC1"`.
- `[[withdrawn_sources]]` (optional): `name` and `channel` of a repository your
  distribution no longer has. `S:apkg-approve-changes` offers to take it off the
  list of installed systems, when it is there under that name and with that
  channel. An entry the user named otherwise stays.
- `overlay` is copied over the system: branding, settings, your own files.
- `overlay_charset` (optional, from kit 1.1.0) names the character set AROS is
  to have the overlay's file names in, for example `"iso-8859-1"`. The
  overlay's names must then be UTF-8. Without it a name keeps the bytes it has.
  See "File names beyond ASCII" in the kit's README.
- `apkg`, `apkg_aros`, `pkgmanager_aros`: the apkg source and the AROS
  programs shipped as `C:apkg` and `Utilities/PkgManager`. The kit fills
  these in itself.
- `trust` (optional) lists the policies of other publishers your systems
  accept, for a repository you add under `[[sources]]`.

### What the system says it is

Every build writes `SYS:S/Release` into the system, as part of `aros-base`,
so each system update replaces it. For example:

```text
Distribution: Example AROS
Version: 1.1
Base snapshot: snapshot-20261212-7cb8a16d
Reference snapshot: none (a nightly)
AROS commit: 7cb8a16d...
Platform: pc-x86_64 (x86_64, ABIv1)
apkg: apkg 1.0.0 (arospkg commit 964169f...)
System channel: 1d0c...
System updates from: https://example.org/example-aros/system/pc-x86_64
```

`C:apkg list SYS:` shows the installed `aros-base` and `apkg`. The build
records the same under `release` in its summary (the kit's `BUILD.json`),
with the exact nightly and commit a reference name resolved to.

### Where software comes from

Each installed system has three kinds of sources, and you choose each one:

| Source | What it gives | Set by |
|---|---|---|
| Your repository | Your own packages and configuration packages | `[repository]` |
| AROS Packages | The shared application catalogue (Limpet, eza, fastfetch and the rest) | `[aros_packages]`, on by default |
| Your system channel | `aros-base` and `apkg`, the system updates | `channel` and `system_source` |

More repositories can follow under `[[sources]]` with `name`, `endpoint`,
`channel` and, optionally, `enabled = false`. In PkgManager the sources
appear in this order: your repository, then `[[sources]]`, then AROS
Packages. When two of them offer the same version, the earlier one wins.

AROS Packages is listed on every system at its permanent address,
`https://apkg.cc/packages/x86_64-aros-v1-native` (it redirects to the
`channel` branch of github.com/tomaszstaniak/arospkg-index), and trusted through its own policy (`policy-apps.json` or `policy.json` on
the same branch). Turn it off with `enabled = false`. `[aros_packages]
address` (or the environment variable `AROS_PACKAGES_ADDRESS`) lists it at
another address that serves the same channel; the build still reads it
from GitHub.

`system_packages` decides whether your systems also trust the AROS Packages
system authority, which signs reviewed system packages (for example Eleven)
that place files into the system itself. The default is `false`: AROS
Packages then supplies applications only, and only your keys can change the
system. Application sources never supply a system package either way; such
a package is installed with `apkg channel-update`, and only when the policy
allows it.

The build refuses sample addresses (`example.org`) and temporary ones, such as the test hosts of the
nightly snapshot channel: an image meant for users names only addresses
that stay.

`arospkg`, the apkg 0.8 client from AROS Packages, cannot be installed into a
distribution. Its own registry in `SYS:Packages/db` stops apkg 1.0 from
changing that drawer, and its self-update would offer to replace `C:apkg`.
Users of arospkg 0.8.x keep using it; apkg 1.0 does not take over an
arospkg 0.8 installation.

### Your own repository

`[repository]` signs your packages into `directory`, a channel of its own,
with an authority that has no right to change the system. Each entry of
`packages` is a drawer with a manifest beside it, as `packages/Welcome` and
`packages/Welcome.arospkg.toml`. Installed systems read it at `endpoint`,
and the build reads it there too, so it is published before the ISO is
built. Never change a file there once it is published; upload new files
first and `current` last.

### The trust policy

The trust policy an installed system holds is fixed when the release is
built: your system channel, your repository, AROS Packages and the `trust`
files. There are two. `SYS:S/SystemPolicy` is the one of the system: an update
must name exactly the policy the installed system holds, so the kit takes it from
the last release in your channel, byte for byte, for as long as the keys of the
system channel are the same. `SYS:S/ApplicationsPolicy` is the one of
`SYS:Packages`; it follows your repositories. An installed system takes over a
change of either only when its user approves it, with `S:apkg-approve-changes`.
Up to kit 1.1.0-rc7 both were one, and a new repository made installed systems
refuse the release.

A key you only take out stays accepted. When the new release needs nothing that
the last list lacks, the last list is kept, so that systems update without a
question; the keys you no longer use are still in it. The next release that
needs a new key gets a new list with only the keys you have then. The user sees
the old ones as `Revoke` in `S:apkg-approve-changes`, and approving revokes them.
There is no setting yet that revokes a key and nothing else. In
`SYS:Packages` nothing is revoked by a release either; the applications of a
repository you withdrew can still be repaired.

## Builds you can repeat

Two builds from the same definition, keys and drawers hold the same system.
For that, everything the build reads is fixed:

- the snapshot, by its tag or reference name and the checksums of its
  release;
- AROS Packages, by `pin`: a published state of its `channel` branch.
  Every publication is tagged `channel-YYYYMMDD-HHMMSS`; the pin is the
  commit id of such a tag
  (`git ls-remote --tags https://github.com/tomaszstaniak/arospkg-index 'channel-*'`).
  Without `pin` the build reads the catalogue as it is at that moment;
- each package by its version: `name=version-rREVISION`. The build stops
  when the installed version is not the one you wrote;
- your own packages, by their manifests.

Beside the ISO the build writes `NAME.iso.contents.json`: every file of the
image with its SHA-256 and apkg's records. Compare two builds with
`scripts/compare-distributions.py first.iso.contents.json second.iso.contents.json`.
What differs by design: each apkg root gets a new `root_id`, the kept
catalogue indexes record when they were fetched, and the ISO records file
times. The comparison leaves these out.

An archive its author has taken off their server can no longer be
installed, even from a pinned state.

## Systems larger than one package

An apkg package holds at most 2 GiB. `make-distribution.py` keeps a system of
up to 1.5 GiB in `aros-base` alone and divides a larger one
(`scripts/system_parts.py`): AROS's own drawers stay in `aros-base`, and a
large drawer of the overlay becomes a package such as `aros-base-games`. Each
starts with at most 1 GiB, so that it can grow. `aros-base` depends on all of
them at the versions of its release, so one transaction installs or updates
the whole system.

The division is read back from the channel at the next release. Files stay in
their package, new files join the package of their drawer, and files move only
out of a package that has outgrown 1.5 GiB. The parts have versions of their
own (1, 2, 3 and so on), and a part whose files did not change keeps its
version and is not made again. A part is never dropped, because apkg does not
remove system packages; one that lost all its files keeps a small text file in
`SYS:System/Parts`.

The channel's list describes every release and can be at most 16 MiB. The
build stops with the numbers when the next release would not fit.

## What happens when users install

Users install with InstallAROS as usual and run nothing else. InstallAROS
copies a fixed list of drawers, and `SYS:.apkg` and `SYS:Packages` are not
among them. The ISO therefore carries a copy of apkg's records in
`SYS:System/apkg`, which InstallAROS copies, and `SYS:System/apkg/Finish`,
which:

1. moves the records and the applications into place: `.apkg`, which
   holds the system's registry and apkg's data of both roots (their
   sources, and the applications' files by digest), and `Packages` with
   its registry; from the boot medium the applications are copied with
   their protection bits instead;
2. gives both roots identities of their own (`apkg root-renew`);
3. checks the system with `apkg verify` for `aros-base`, the packages a large
   system is divided into, and `apkg`, and every preinstalled application; one that does not verify is repaired
   offline and checked again;
4. removes the first-start step and writes `SYS:System/apkg/finished`.

Finish also copies the drawers and files your overlay puts at the top of
`SYS:` that InstallAROS leaves out (in the example, `Documentation`): whole
drawers from the boot medium, and file by file from the overlay's list
(`SYS:S/apkg-copy-extras`) from an installed system, so files a user
added there are not taken along. InstallAROS copies `boot`, `C`, `Classes`, `Devs`, `Fonts`, `L`,
`Libs`, `Locale`, `Prefs`, `Rexxc`, `S`, `Storage`, `System`, `Tools`,
`Utilities`, `WBStartup` and `AROS.boot`, and `Extras` and `Demos` as its
options say. These two belong to the system's packages, so Finish copies
them when the user left them out. If ISOREMOVE emptied `Demos`, `Extras`,
`Storage` or `Rexxc`, Finish deletes the empty drawer, without `ALL`, so a drawer
with anything in it stays.

What belongs to the boot medium stays on it, also when your overlay brings it:
`disk.info` (the disc's icon), `.backdrop` (the icons on its desktop),
`mach_kernel`, `efi.img`, `boot.catalog` and the drawers `efi` and `.disk`. Finish
does not copy them, and they are in no package, so an update cannot replace the
icon a user gave the hard disk. The spelling does not matter: `Disk.info` in the
overlay replaces the snapshot's `disk.info`.

Files your overlay has in `Packages` belong to `aros-base`. Those that are not
programs are marked as configuration there: an update or a repair keeps a copy the
user changed. The application is installed into the same drawer and leaves them
alone. For the second stage `SYS:System/Defaults/Packages` holds them as you
made them.


InstallAROS runs it right after its last copy, through
`SYS:Tools/InstallAROS-Post-Install`. If that fails, or the system was
copied some other way, the first start of the installed system runs it
(`ENVARC:SYS/Packages/apkg-setup`). InstallAROS does not look at the result
of that script, so the script itself opens a requester when the
installation was not finished. `SYS:System/apkg/finish.log` says what
happened. A run cut off by a reset goes on at the next start where it
stopped. Finish deletes nothing it did not make. If a step fails, what
came from the copy goes back, a requester tells the user, and it is tried
again at the next start. By hand: `Execute SYS:System/apkg/Finish SYS:`.

### Installing from a USB stick

A computer that cannot start the ISO from a CD is usually installed from a
USB stick: the ISO is started in a virtual machine, InstallAROS installs the
distribution onto the stick, and the stick then starts the computer and
installs onto its hard disk with InstallAROS. The second installation works
the same way: the stick's `SYS:System/apkg/Prepare-Target`, run by the
post-install script before Finish, makes the new disk's seed from what apkg
keeps for the stick's system (`apkg root-export`): the registries, the
software sources, the trust policies, the system channel and the files of
the installed applications by digest. Finish then sets the applications up
again from those files with `apkg repair SYS:Packages --all`, offline, and
gives both roots identities of their own.

The hard disk gets the applications installed on the stick at that moment,
including ones added or updated there, and not ones removed there. Files
of the user in the applications' drawers, changed settings of applications
(the disk gets each package's own, or yours from `overlay/Packages`), the stick's history of changes,
PkgManager's cache and its identities stay on the stick, which is not
changed and can install any number of disks. Files of the distribution
itself, those in drawers of your own among them, reach the hard disk as they are on the stick, and ones deleted there are left out.
If the user changed or deleted files of the system on the stick, the new
system has them the same way, and `finish.log` names them; `Execute
S:apkg-repair-system` puts them back. The contents on the two disks are
compared; a file that differs, or that could not be compared, is named, and
the installer says so at the end. (A name with `"`, `*`, `$`, a backquote or a
character outside ASCII cannot be handed to a command by an AmigaDOS script,
so such a file is always named.) If a file of an application
has neither a copy in apkg's store nor its signed contents on the stick,
the installation names it in the new disk's `SYS:System/apkg/finish.log`
and stops without reporting success; repair the application on the stick
(`apkg repair SYS:Packages NAME`) and install again. A stick whose own
installation of apkg was not finished cannot be installed from.

InstallAROS calls the stick `AROS Live Drive` and the hard disk `AROS`. Keep
the two names different. InstallAROS reads the files to copy by the name of
the volume, so on a disk named like the stick it stops at the first file
("Error scanning AROS Live Drive:boot"). The stick is not changed, but it
does not start while a disk with its name is connected: start the computer
from the ISO, enter `Relabel DH0: AROS` in a Shell, then start the stick and
install again with the proposed name. Another disk in the
computer may have the name of the new one: InstallAROS gives the Kit's scripts
the device, and they work with that.

Both installations are tested in QEMU, not yet on physical computers. A
computer starts AROS from a stick only if AROS's USB drivers work with its
USB controller; on some PCs AROS sets a controller up twice and then finds
no USB devices ([AROS issue 2858](https://github.com/aros-development-team/AROS/issues/2858)).

## When an installed system does not start

The boot ISO of the same or a newer release is the rescue system. Start it
with the installed disk attached (here `DH0:`). `apkg verify` names every
file of the system that is not as your channel published it, and the
repair command puts those files back from your channel:

```text
C:apkg verify DH0: aros-base --strict
Execute S:apkg-repair-system DH0:
```

An installed system does not keep copies of the system's own files, so
repair needs your channel: a network, or a copy of the channel given as
`CHANNEL=`. `C:apkg repair DH0: aros-base --yes` without it stops with
"store holds no bytes" and changes nothing. Applications are repaired
offline from the copies apkg keeps in `SYS:.apkg`.

For a machine without a network, both update and repair accept `CHANNEL=`
and a drawer with a copy of your channel.

## Limits

- A running system cannot update its own files. System updates are made
  from the boot ISO of the new release with `S:apkg-update-system`. An
  automatic update through a separate update partition is a prototype, and
  applying an update staged on the running system from the boot ISO
  (`apkg system-boot`) does not pass its test on AROS x86_64 ABIv1 yet
  (it stops with status 6); do not rely on it.
- Writing the ISO onto a USB stick with dd (Rufus in DD mode) does not
  start AROS: the stick's boot menu comes, then AROS waits for a boot
  medium, as it reads ISO9660 only from CD and DVD drives
  ([AROS issue 2785](https://github.com/aros-development-team/AROS/issues/2785)). Install onto the
  stick with InstallAROS from a virtual machine instead (see Installing
  from a USB stick).
- The trust policies of an installed system do not change through an
  update. A new repository or publisher is accepted afterwards with
  `S:apkg-approve-changes SYS:`, new keys of the system channel before it, from
  the boot ISO. When the user has accepted keys of their own for `SYS:Packages`,
  a new publisher cannot be added beside them yet: apkg 1.1 replaces the whole
  list, so the command refuses.
- apkg keeps the files of what is installed in its store, for repair
  without a network, and the archives it fetched. An application or a
  system package therefore takes more than its own size on disk, and the
  store grows with every update. `apkg prune ROOT` (for example
  `apkg prune SYS:Packages`) removes what the installed versions do not
  need; nothing removes it automatically, and after a prune an earlier
  version can no longer be restored from the disk alone. Measured on AROS:
  a 5 MB application takes 15 MB once installed and 72 MB after five
  updates (each archive is kept whole, and the files each update replaced);
  `apkg prune` brings it down to 46 MB, as the replaced files stay. A
  system package takes about twice its size and does not grow with updates.
- apkg records each change before it makes it, and an update cut off by a
  reset is finished or undone later. We test this with resets in QEMU. A
  disk or file system that loses data it already reported as written can
  still leave files damaged; `apkg verify` finds them and repair puts them
  back.
- This page and the kit cover PC (x86_64). Raspberry Pi snapshots are
  built and tested by AROS Snapshots, but a distribution's channel for Pi
  is not covered yet.
