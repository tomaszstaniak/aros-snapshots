# AROS Snapshots

The same AROS build can fix a network problem and break a graphics driver. Distribution maintainers need a way to check both before shipping the update. Users need a way to install it without reinstalling AROS.

**AROS Snapshots** gives distributions a tested starting point. **apkg** handles the upgrade from one snapshot to the next. Together they let [AROS mainline](https://github.com/aros-development-team/AROS) (ABIv1) move quickly while each distribution sets its own release schedule.

[Download snapshots](https://github.com/tomaszstaniak/aros-snapshots/releases) · [View test runs](https://github.com/tomaszstaniak/aros-snapshots/actions) · [Explore the distribution guide](docs/for-distributions.md) · [Use a distribution](docs/using-a-distribution.md)

## Why share a snapshot?

When a user reports that an application stopped working, the first question is often which version of AROS they ran. A snapshot gives everyone the same system image, the source revision behind it and a matching SDK. The application developer can reproduce the problem, and the distribution maintainer can compare the last working build with the first one that failed.

We build the same revision as the official nightly for each target and publish the builds that pass our checks. Fixes go back to mainline, so every distribution can pick them up in a later snapshot without maintaining its own fork.

## Reference snapshots

Once a quarter, one tested nightly gets a second, readable name such as `2026.12`. Developers can target its SDK and distributions can use the same release as their base. Maintainers can also choose any published nightly.

A reference snapshot is the nightly's own files, copied into a release of their own and kept for at least 12 months, with the tests the nightly passed. Nothing is built again and nothing changes after publication. A later snapshot may require applications or drivers to be rebuilt. The [list of reference snapshots](references/README.md) is empty until the first one, 2026.12, is published.

## How apkg updates an installed system

A fresh image works for a new installation. An existing machine already has the distribution's software, the user's settings and their files. apkg tracks which files belong to the base system, packaged as `aros-base`, so it can update those files while preserving the rest. If an update is interrupted, apkg can resume it.

We test this on **PC** in QEMU by booting the newer ISO and updating an older installation on disk. The PC ISO includes `C:apkg`. The update tests use temporary signing keys. We sign [nightly system channels](channels/nightly/channels.json) separately. Applications are available from [AROS Packages](https://github.com/tomaszstaniak/arospkg-index/tree/channel). The Raspberry Pi SD image includes `C:apkg` too, and the same system tests run on it in QEMU, but updating an installed Pi system is not tested yet.

## From mainline to a distribution

Suppose a new snapshot breaks a PiAROS driver. PiAROS can keep users on the current release while it tests a rebuilt driver. Once both work together, the plan is to offer the same system and driver to new and existing users through two routes.

```mermaid
flowchart TD
    A["AROS mainline"] --> B["AROS Snapshots builds and tests the nightly commit"]
    B --> C["PiAROS selects a snapshot"]
    C --> D["Combine aros-base with PiAROS packages and settings"]
    D --> E{"Do the distribution tests pass?"}
    E -->|No| F["Adjust packages or select another snapshot"]
    F --> C
    E -->|Yes| G["Publish an SD image for new installations"]
    E -->|Yes| H["Publish signed packages to the PiAROS stable channel"]
    H --> I["Existing users update through apkg"]
```

In this model, PiAROS decides when to publish an update to its stable channel. Users who want to follow mainline directly will also be able to choose `mainline-nightly`. See the [distribution guide](docs/for-distributions.md) for what works today and what's planned.

## What we test

Every published image has booted in QEMU. On **PC**, the system starts from the ISO and runs a [short Shell script](tests/guest/run) that checks file operations, system libraries and apkg. On **Raspberry Pi**, the same script runs from a USB stick. The plain and SMP images each have to pass on their own.

If you're choosing a PC snapshot for a distribution, check the [nightly results](https://github.com/tomaszstaniak/aros-snapshots/actions/workflows/build.yml) for that build. The ISO goes online before the installation and upgrade tests finish. Those tests cover what happens on disk, including whether apkg can repair a damaged installation or finish an update after a reset.

| Platform | Nightly coverage | On demand |
| --- | --- | --- |
| PC x86_64 | ISO boot, Shell and library checks, installation and reinstallation, installer screenshots, InputSim and Screenshot | Repeat the checks on a selected build or test an earlier ISO |
| PC x86_64 · apkg | System registration and repair, interrupted updates, package upgrades and file ownership conflicts | Test an upgrade between two releases and check that user files survive a reboot |
| PC x86_64 · software builds | — | Build contrib and ports or a single contrib target from a branch of your choice |
| Raspberry Pi AArch64 | SD boot on QEMU raspi3b, Wanderer desktop, Shell, library and apkg checks | Run both variants on a selected mainline revision |

[How to run the tests and read the results](docs/testing.md)

## Downloads

[Releases](https://github.com/tomaszstaniak/aros-snapshots/releases) use `snapshot-<date>-<commit>` for PC ISOs and `raspi-snapshot-<date>-<commit>` for Raspberry Pi SD images. The targets publish independently. Look for the matching SDK, source archive with submodules, build manifest and checksums. Older releases may contain fewer files.
