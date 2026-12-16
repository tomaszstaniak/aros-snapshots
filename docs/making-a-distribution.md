# Making a distribution ISO from a snapshot

`scripts/make-distribution.py` turns a snapshot into your own boot ISO. Your
system is registered with apkg under your keys, your software repository and
AROS Packages are set up, and the applications you chose are installed.
Users who install it get a system that apkg and PkgManager can update later.

This page is for distribution maintainers. It covers AROS x86_64 ABIv1 on PC.

## What you need

- Linux with Python 3.11 or later, xorriso, a C compiler, make, curl and git.
  apkg's packing tools refuse files that carry extended attributes, which
  macOS adds to new files, so build on Linux.
- A checkout of apkg-fusion, branch `integration-0.9.0`. The script builds
  the host `apkg` from it.
- The AROS builds of `apkg` and `PkgManager` you ship, made with
  `tools/build-pkgmanager-mainline.sh` of the same checkout.
- This repository, for the scripts.

## Start from the example

`examples/distribution/` is a complete distribution. Copy the drawer into
your own repository and change it there:

| Path | What it is |
|---|---|
| `distribution.toml` | The definition: name, version, snapshot, keys, sources, packages. |
| `overlay/` | Files copied over the system. The example sets a theme (`Prefs/Env-Archive/SYS/theme.var`) and adds `S/Distribution`. |
| `packages/Welcome/` and `packages/Welcome.arospkg.toml` | A package of your own, signed into your own repository. |
| `.gitignore` | Keeps your private keys and everything a build writes out of git. |

The build brings in or writes, beside the definition: `apkg-fusion/` (your
checkout, or change `apkg` to point at it), `bin/apkg` and `bin/PkgManager`,
`keys/`, `channel/`, `repository/`, `repository-packages/`, the ISO and a
working drawer.

## 1. Make your keys once

```sh
scripts/make-channel-keys.sh path/to/apkg-fusion my-aros/keys pc-x86_64 > keys.b64
```

The `keys` drawer holds your private signing keys. The first build adds the
key of your repository to it (`repository.key`, and its ids in
`identities.json`). Keep a copy of the whole drawer offline after that
build. If you lose it, your users have to trust a new key by hand.
`keys.b64` is the drawer as one line of text, for a CI secret; delete it
once you have stored it.

## 2. Describe your distribution

The example's `distribution.toml`:

```toml
name = "Example AROS"
version = "1.0"
snapshot = "snapshot-20261213-ac8f8469"
keys = "keys"
channel = "channel"
system_source = "https://example.org/example-aros/system/pc-x86_64"
overlay = "overlay"
apkg = "apkg-fusion"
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
  (`1.0`, `1.1`, `2026.12`): then aros-base asks for the apkg of the same
  version, and a system update brings the package manager along.
- `snapshot` is a release tag from this repository. The script downloads
  its ISO and checks it against the release checksums. With
  `iso = "file.iso"` you can use an ISO you already have.
- `keys` and `channel`: your keys, and the drawer your system channel is
  written to. The channel holds your system packages, `aros-base` and
  `apkg`.
- `system_source` is the address where you publish `channel`. Installed
  systems keep it as their update source (`apkg system-source SYS:` shows
  it). Leave it out and your systems have none.
- `overlay` is copied over the system: branding, settings, your own files.
- `apkg`, `apkg_aros`, `pkgmanager_aros`: the apkg-fusion checkout and the
  AROS programs shipped as `C:apkg` and `Utilities/PkgManager`.
- `trust` (optional) lists the policies of other publishers your systems
  accept, for a repository you add under `[[sources]]`.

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
`https://raw.githubusercontent.com/tomaszstaniak/arospkg-index/channel/x86_64-aros-v1-native`,
and trusted through its own policy (`policy-apps.json` or `policy.json` on
the same branch). Turn it off with `enabled = false`.

`system_packages` decides whether your systems also trust the AROS Packages
system authority, which signs reviewed system packages (for example Eleven)
that place files into the system itself. The default is `false`: AROS
Packages then supplies applications only, and only your keys can change the
system. Set it to `true` if you want your users to be able to install those
reviewed system packages. Application sources never supply a system package
either way; such a package is installed with `apkg channel-update`, and only
when the policy allows it.

The script refuses temporary addresses, such as the test hosts of the
nightly snapshot channel: an image meant for users names only addresses
that stay.

`arospkg`, the apkg 0.8 client from AROS Packages, cannot be installed into a
distribution. Its own registry in `SYS:Packages/db` stops apkg 0.9 from
changing that drawer, and its self-update would offer to replace `C:apkg`.

## 3. Your own repository

`[repository]` signs your packages into `directory`, a channel of its own,
with an authority that has no right to change the system. Each entry of
`packages` is a drawer with a manifest beside it, as `packages/Welcome` and
`packages/Welcome.arospkg.toml`.

Installed systems read your repository at `endpoint`, and the build reads
it there too, so publish it first:

```sh
python3 scripts/make-distribution.py my-aros/distribution.toml my-aros-1.0.iso --repository-only
```

Then upload `repository` to `endpoint` (any web server over HTTPS). Never
change a file there once it is published; upload new files first and
`current` last.

## 4. Build the ISO

```sh
python3 scripts/make-distribution.py my-aros/distribution.toml my-aros-1.0.iso
```

The script takes the snapshot's system and puts your overlay on top. It
packs the result as the system packages `apkg` and `aros-base` into
`channel`, registers both in the system and names `system_source`. It then
adds the sources and installs `packages.install` into `SYS:Packages`, all
with apkg. The ISO boots like the snapshot's, on BIOS and UEFI. The last
line shows its size and SHA-256, the root ids and the installed versions.

With `--local-repository` the image lists your repository by its local
drawer instead of `endpoint`. That is for test builds only: such an ISO
cannot reach your repository on another machine. apkg checks a source
against what its address serves, so build the repository with
`--repository-only`, publish it, and then build the ISO.

## 5. Building it again

Two builds from the same definition, keys and drawers hold the same system.
For that, everything the build reads is fixed:

- the snapshot, by its tag and the checksums of its release;
- AROS Packages, by `pin`: a published state of its `channel` branch, which
  fixes the catalogue and its policy. Every publication is tagged
  `channel-YYYYMMDD-HHMMSS`; the pin is the commit id of such a tag. List
  them with
  `git ls-remote --tags https://github.com/tomaszstaniak/arospkg-index 'channel-*'`.
  Without `pin` the build reads the catalogue as it is at that moment;
- each package by its version: `name=version-rREVISION`. apkg installs the
  newest version its sources offer, so the version comes from the pinned
  state of the catalogue. The script stops when the installed version is
  not the one you wrote;
- your own packages, by their manifests.

Beside the ISO the script writes `my-aros-1.0.iso.contents.json`: every
file of the image with its SHA-256 and apkg's records. Compare two builds:

```sh
python3 scripts/compare-distributions.py first.iso.contents.json second.iso.contents.json
```

What differs between two builds by design: each apkg root gets a new
`root_id`, the kept catalogue indexes record when they were fetched, and the
ISO records file times. A rebuild on another day also publishes into your
channel under another day. The comparison leaves these out.

The branch itself holds only the newest state; the tag keeps the pinned
commit. The authors' archives are read from the addresses in the
catalogue and checked against their SHA-256; an archive its author has
taken off their server can no longer be installed, even from a pinned
state.

## 6. Installing from your ISO

Users install with InstallAROS as usual and run nothing else. InstallAROS
copies a fixed list of drawers, and `SYS:.apkg` and `SYS:Packages` are not
among them. Your ISO therefore carries a copy of apkg's records in
`SYS:System/apkg`, which InstallAROS copies, and `SYS:System/apkg/Finish`,
which:

1. moves (renames) the records and the applications into place:
   `.apkg`, `.apkg-sources`, `Packages` with its registry,
   `Packages.apkg-sources`, and `Packages.apkg-objects` (the applications'
   files by digest, from which apkg repairs them offline) on the new
   system. From the boot medium the
   applications are copied with their protection bits instead, which
   InstallAROS leaves out;
2. gives both roots identities of their own (`apkg root-renew`);
3. checks the system with `apkg verify` for `aros-base` and `apkg`, and
   every preinstalled application; an application that does not verify
   is repaired (`apkg repair`, offline) and checked again;
4. removes the first-start step below and writes
   `SYS:System/apkg/finished`.

InstallAROS runs it as soon as it has copied the system: after its last
copy it executes `SYS:Tools/InstallAROS-Post-Install` of the boot medium,
with the new system's volume in `$INSTALLEDSYS`, and the script adds this
step to that file. If it fails there, or the system was copied some other
way, the first start of the installed system runs it instead:
`S:Startup-Sequence` starts `SYS:System/apkg/S/Package-Startup` through
the variable `ENVARC:SYS/Packages/apkg-setup`.

What happened is in `SYS:System/apkg/finish.log`. Each step moves only
what is still in the copy, and `SYS:System/apkg/progress` records that a
run began, so a run cut off by a reset or a power cut goes on at the next
start where it stopped. Those records reach the disk before anything they
describe moves. `finished` is written only when everything verifies, and
only after that is anything cleaned up.

Finish deletes nothing it did not make. It records the drawers it makes
for itself (`Packages.apkg-new` while it copies from the boot medium,
`Packages.apkg-old` while it takes that copy back) before they exist, and
only a recorded one is ever deleted. A drawer of the user's by one of those
names stops Finish before it touches anything, and the log says so.

If a step fails, what came from the copy goes back into it, a requester
tells the user at the start, and it is tried again at the next start. If
even that cannot be done, Finish stops: nothing more is moved or deleted,
`progress` stays, and the log lists where apkg's records are. It can also
be run by hand:

```text
Execute SYS:System/apkg/Finish SYS:
```

## 7. The next version

For version 1.1, in your definition:

1. raise `version` to `1.1`;
2. choose a newer `snapshot`, a newer `pin` and the package versions it
   offers, if you want them;
3. change the overlay and your packages as you like, raising the version of
   each changed package in its manifest;
4. build with the same `keys`, `channel` and `repository`
   (`--repository-only` first when your packages changed, then publish
   `repository`);
5. publish `channel` at `system_source`, new files first and `current` last.

The channel then offers 1.0 and 1.1. aros-base 1.1 requires at least apkg
1.1 (`apkg >= 1.1`), so one transaction updates the system and the package
manager; a newer apkg satisfies it as well. A running
system cannot replace its own files yet, so users update from the boot ISO
of 1.1 with their installed disk attached (here as `DH0:`):

```text
Execute S:apkg-update-system DH0:
```

The script is on every ISO the build makes, with your `system_source` and
channel identity filled in; it trusts `SYS:S/SystemPolicy`, your system
channel's policy, which the build puts into the image. For a machine
without a network, add `CHANNEL=` and a drawer holding a copy of your
channel. If the machine stops in the middle, the same command finishes the
update. The commands behind it, for your own tools:
`C:apkg channel-update DH0: <system_source> <channel id> aros-base --policy SYS:S/SystemPolicy --yes`. Applications are updated
from the running system with PkgManager or
`C:apkg source-install SYS:Packages <name> --yes`.

## 8. When an installed system does not start

The boot ISO of the same or a newer version is the rescue system. Start it
with the installed disk attached (here `DH0:`). `apkg verify` names every
file of the system that is not as your channel published it, and
`--repair` puts those files back from the channel:

```text
C:apkg verify DH0: aros-base --strict
Execute S:apkg-repair-system DH0:
```

The channel can be a drawer on the medium, so this works offline.

## Without building apkg yourself

The AROS distribution kit holds everything above ready to use: the AROS
builds of apkg and PkgManager, the apkg source for the host tool, these
scripts, the example, a script that builds a release
(`build-distribution.sh`) and a GitHub Actions workflow for your own
repository, in which your keys stay a CI secret. Its `README.md` walks
through the first build and the next release. Download:
[aros-distribution-kit-0.9.0-rc1.tar.gz](https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-0.9.0-rc1/aros-distribution-kit-0.9.0-rc1.tar.gz)
([checksum](https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-0.9.0-rc1/aros-distribution-kit-0.9.0-rc1.tar.gz.sha256),
[release notes](https://github.com/tomaszstaniak/aros-snapshots/releases/tag/kit-0.9.0-rc1)).

## Limits of this release

- A running system cannot be updated. System updates are made from the boot
  ISO of the newer version.
- This guide and the kit cover PC (x86_64). Raspberry Pi images are built
  and tested by AROS Snapshots, but installing and updating a Pi system
  with a distribution's channel is not covered yet.
- apkg installs the newest version a source offers. Exact versions come from
  pinning AROS Packages to a commit; the script checks them.
