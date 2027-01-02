# AROS Snapshots

The same AROS build can fix a network problem and break a graphics driver. Distribution maintainers need a way to check both before shipping the update. Users need a way to install it without reinstalling AROS.

**AROS Snapshots** gives distributions a tested starting point. **apkg** handles the upgrade from one snapshot to the next. Together they let [AROS mainline](https://github.com/aros-development-team/AROS) (ABIv1) move quickly while each distribution sets its own release schedule.

[Download snapshots](https://github.com/tomaszstaniak/aros-snapshots/releases) · [View test runs](https://github.com/tomaszstaniak/aros-snapshots/actions) · [Explore the distribution guide](docs/for-distributions.md) · [Use a snapshot](docs/using-a-snapshot.md) · [Use a distribution](docs/using-a-distribution.md)

## Which guide do I need?

| I want to | Guide |
|---|---|
| install programs on my AROS | [Install apkg](https://github.com/tomaszstaniak/arospkg#install) |
| add apkg to an AROS I build myself | [Add apkg to an existing AROS build](https://github.com/tomaszstaniak/arospkg/blob/main/docs/add-apkg-to-your-aros.md) |
| make a distribution from a snapshot | [Build a distribution](kit/README.md#quick-start) |
| ship updates of my distribution | [Publish an update](docs/publish-an-update.md) |
| get my program into AROS Packages | [Publish an application](https://github.com/tomaszstaniak/arospkg/blob/main/docs/guide/aros-packages.md#quick-start) |
| run my own package repository | [Create a repository](https://github.com/tomaszstaniak/arospkg-index/blob/main/docs/create-a-repository.md) |

The snapshot and the Distribution Kit are the easiest way to build a
distribution. apkg itself does not need them: it works on an AROS you build
yourself, and the kit can start from your own ISO.

## Why share a snapshot?

When a user reports that an application stopped working, the first question is often which version of AROS they ran. A snapshot gives everyone the same system image, the source revision behind it and a matching SDK. The application developer can reproduce the problem, and the distribution maintainer can compare the last working build with the first one that failed.

We build the same revision as the official nightly for each target and publish the builds that pass our checks. Fixes go back to mainline, so every distribution can pick them up in a later snapshot without maintaining its own fork.

## From mainline to installed systems

```mermaid
flowchart TD
    A["AROS mainline"] --> B["Nightly snapshot: built, started and tested"]
    B --> C["Reference snapshot: one tested nightly per quarter, kept a year"]
    B --> D["A distribution picks a snapshot"]
    C --> D
    D --> E["Its own files, settings and applications"]
    E --> F["Boot ISO for new installations"]
    E --> G["Signed system channel and application repository"]
    F --> H["New installation"]
    F --> I["Existing installation updated from the new ISO"]
    G --> I
```

Take a PC distribution that ships a theme, a few settings and two applications of its own. Its maintainer picks a snapshot, puts the distribution's files over it and builds a boot ISO, a signed system channel and an application repository. New users install from the ISO. Users of the previous release boot the new ISO and update their installed system from the channel. The update replaces the system's files and keeps the user's files, settings and applications.

Each distribution is independent. Its maintainer decides which snapshot to use and when to release, keeps the signing keys and hosts the channel on their own server. A newer nightly or reference snapshot changes nothing for existing users until the distribution releases a build made from it.

There are two ways to build a distribution:

- [by hand](docs/distribution-by-hand.md), with apkg's public tools, curl and xorriso;
- with the [distribution kit](kit/README.md) (Distribution Kit 1.0.1, at `https://github.com/tomaszstaniak/aros-snapshots/releases/download/kit-1.0.1/aros-distribution-kit-1.0.1.tar.gz`, with a `.sha256` file beside it), which does the same steps and checks from one configuration file. It is optional.

Both are tested on Linux. See [making a distribution](docs/making-a-distribution.md) for the ten decisions of a first release.

## What works today

| Part | State |
| --- | --- |
| PC x86_64 nightly snapshots | Built, tested and published automatically every night when mainline has a new commit, after all their tests passed: ISO, SDK, sources, file list, manifest, checksums |
| Managed snapshot `snapshot-20261213-ac8f8469-r2` (PC, AROS x86_64 ABIv1) | Published: after InstallAROS the system is the registered `aros-base` of the snapshot, managed by apkg, with apkg 1.0.0 as `C:apkg`, PkgManager, AROS Packages and the snapshot's channel for system updates; nothing to type ([using a snapshot](docs/using-a-snapshot.md)) |
| Revisions of a snapshot (`-r2`, `-r3`, ...) | A later build for the same AROS date, which apkg can install as an update |
| Raspberry Pi AArch64 nightly snapshots (plain and SMP) | Built, tested in QEMU and published automatically every night when mainline has a new commit, after their tests passed; nobody has tried them on a real Pi |
| Updating an installed PC distribution to a release on a newer snapshot | Tested in QEMU, including an update that skips a release: every changed, removed and new mainline file checked by SHA-256, the user's files, settings and applications kept |
| Distribution Kit 1.0.1 | Published (1.0.1 fixes updates with two disks of one name and the installation from a USB stick whose system files were changed): builds the ISO, system channel and repository from one configuration file; the ISO has the update and repair commands and `SYS:S/Release`, and reference snapshots can be named. Systems made with kits 0.9.0-rc1 and 0.9.0-rc2 update from an ISO built with kit 1.0.0 the same way. The kit refuses an ISO whose apkg setup it does not know, with a message to use a newer kit |
| Reference snapshots | Tooling ready; none published yet ([list](references/README.md)) |
| apkg 1.0.0 (with PkgManager) | Published, from [arospkg](https://github.com/tomaszstaniak/arospkg) (its `engine/` drawer); the kit and the managed snapshot carry it. Nightlies 20261210 to 20261213 carry an earlier engine commit (20406a6). Users of arospkg 0.8.x keep using it: apkg 1.0 does not take over an arospkg 0.8 installation (`SYS:Packages/db`) |
| Automatic system update through an update partition | Experimental prototype, tested in QEMU only |
| Updating an installed Raspberry Pi through a channel | Not tested yet |

## Reference snapshots

Once a quarter, one tested nightly gets a second, readable name in the form `YYYY.MM`. Developers can target its SDK and distributions can use the same release as their base. Maintainers can also choose any published nightly.

A reference snapshot is the nightly's own files, copied into a release of their own and kept for at least 12 months, with the tests the nightly passed. Nothing is built again and nothing changes after publication. A later snapshot may require applications or drivers to be rebuilt. The [list of reference snapshots](references/README.md) shows what is published; it is empty until the first one.

## How apkg updates an installed system

A fresh image works for a new installation. An existing machine already has the distribution's software, the user's settings and their files. apkg tracks which files belong to the base system, packaged as `aros-base`, so it can update those files while preserving the rest. apkg records each change before it makes it; an update cut off by a reset is finished or undone the next time apkg runs on that system.

We test this on **PC** in QEMU by booting the newer ISO and updating an older installation on disk. The PC ISO includes `C:apkg`. The update tests use temporary signing keys. We sign [nightly system channels](channels/README.md) separately. Applications are available from AROS Packages, at `https://apkg.cc/packages/<target>`, for example `https://apkg.cc/packages/x86_64-aros-v1-native`. The system channel of snapshots is `https://apkg.cc/nightly/pc-x86_64`. The Raspberry Pi SD image includes `C:apkg` too, and the same system tests run on it in QEMU, but updating an installed Pi system is not tested yet.

### Automatic updates (experimental)

A prototype applies a system update without a boot medium: the running system prepares the update, and a small update environment on a partition of its own applies it at the next start, then starts the system again. It has worked in QEMU, including an update cut off by a reset. It is not part of any release, it needs an extra partition, and nothing else depends on it: the update from the boot ISO stays the standard way, on a single partition.

## What we test

Every published image has booted in QEMU. On **PC**, the system starts from the ISO and runs a [short Shell script](tests/guest/run) that checks file operations, system libraries and apkg. On **Raspberry Pi**, the same script runs from a USB stick. The plain and SMP images each have to pass on their own.

Each nightly run also installs the PC snapshot on a disk and updates the previous snapshot to it with apkg. A snapshot is published only after all of these tests pass. The [nightly results](https://github.com/tomaszstaniak/aros-snapshots/actions/workflows/build.yml) show what each build passed. Longer scenarios, such as a distribution's three releases or running out of disk space, run when the kit or apkg changes, not every night. [What each test covers](docs/testing.md).

## Downloads

[Releases](https://github.com/tomaszstaniak/aros-snapshots/releases) use `snapshot-<date>-<commit>` for PC ISOs and `raspi-snapshot-<date>-<commit>` for Raspberry Pi SD images. For each target, the first build for an AROS commit date uses revision 1. Later builds on that date add `-r2`, `-r3` and so on. Two commits can share a date. A rebuild of the same commit needs an explanation of what changed in the snapshot tools or packages. The targets publish independently. Look for the matching SDK, source archive with submodules, build manifest and checksums. Releases before 20261212 have only the ISO and checksums; `C:apkg` is on the PC ISO from 20261210.
