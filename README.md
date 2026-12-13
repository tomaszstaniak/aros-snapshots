# AROS Snapshots

AROS Snapshots builds and tests [AROS mainline](https://github.com/aros-development-team/AROS) (ABIv1) so distributions can choose when to adopt changes. Each snapshot ties a system image to a specific upstream commit. Application developers can build against the matching SDK.

[Download snapshots](https://github.com/tomaszstaniak/aros-snapshots/releases) · [View test runs](https://github.com/tomaszstaniak/aros-snapshots/actions) · [Explore the distribution guide](docs/for-distributions.md)

## From mainline to a distribution

We build the same commit as the official nightly for each target, test it in QEMU and publish the builds that pass the checks for that target. System fixes go upstream. Distributions can pick up a fix by moving to a newer snapshot without maintaining a fork or backporting changes.

Here's how a distribution such as PiAROS could use snapshots and apkg. The distribution controls both the initial image and subsequent updates.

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

For example, if a new snapshot breaks a PiAROS driver, users stay on the current release. PiAROS can test a rebuilt driver with the new system and ship both together when ready. Mainline development continues throughout.

## What apkg does today

The PC ISO includes `C:apkg`. In QEMU we package the base system as `aros-base`, boot the newer ISO and use apkg to update an older installation. The tests check that the updated disk boots, user files survive and an interrupted update can finish after a reset.

The test channels use temporary signing keys. Distribution channels and user choice between a stable channel and `mainline-nightly` are planned. Raspberry Pi currently has boot tests only.

## What we test

Every published image has booted in QEMU. On **PC**, the system starts from the ISO and runs a [short Shell script](tests/guest/run) that checks file operations, system libraries and apkg. On **Raspberry Pi**, the test looks for the Wanderer desktop and opens a Shell. The plain and SMP images each have to pass on their own.

If you're choosing a PC snapshot for a distribution, check the [nightly results](https://github.com/tomaszstaniak/aros-snapshots/actions/workflows/build.yml) for that build. The ISO goes online before the installation and upgrade tests finish. Those tests cover what happens on disk, including whether apkg can repair a damaged installation or finish an update after a reset.

| Platform | Nightly coverage | On demand |
| --- | --- | --- |
| PC x86_64 | ISO boot, Shell and library checks, installation and reinstallation, installer screenshots, InputSim and Screenshot | Repeat the checks on a selected build or test an earlier ISO |
| PC x86_64 · apkg | System registration and repair, interrupted updates, package upgrades and file ownership conflicts | Test an upgrade between two releases and check that user files survive a reboot |
| PC x86_64 · software builds | — | Build contrib and ports or a single contrib target from a branch of your choice |
| Raspberry Pi AArch64 | SD boot, Wanderer and Shell on QEMU raspi3b | Run both variants on a selected mainline revision |

[How to run the tests and read the results](docs/testing.md)

## Downloads

[Releases](https://github.com/tomaszstaniak/aros-snapshots/releases) use `snapshot-<date>-<commit>` for PC ISOs and `raspi-snapshot-<date>-<commit>` for Raspberry Pi SD images. The targets publish independently. Look for the matching SDK, source archive with submodules, build manifest and checksums. Older releases may contain fewer files.

## Reference snapshots

Each quarter, we select a tested mainline snapshot and give it a year-month label such as `2026.12`. This gives distribution maintainers and application developers a common baseline.

Distributions can also choose any published nightly.

We keep each reference image, its sources and its SDK available for download for at least 12 months. Later snapshots may introduce incompatible ABI changes.
