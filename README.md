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

Runtime tests run in QEMU. **Publication requires the PC guest checks or the Pi desktop and Shell check, depending on the target.** The PC workflow runs installation and update checks after the publication step. See [individual runs](https://github.com/tomaszstaniak/aros-snapshots/actions) for results and skipped checks.

| Check | PC x86_64 | Pi AArch64 | Nightly | On demand |
| --- | :---: | :---: | :---: | :---: |
| Boot the PC ISO and pass all six [guest checks](tests/guest/run) | ✓ | — | ✓ | ✓ |
| Boot the SD image, check the Wanderer desktop and open a Shell (plain and SMP separately) | — | ✓ | ✓ | ✓ |
| Install with InstallAROS, boot from disk and reinstall | ✓ | — | ✓ | ✓ |
| Review installer screenshots with a vision model when a key is available | ✓ | — | ✓ | ✓ |
| Build and run InputSim and Screenshot | ✓ | — | ✓ | ✓ |
| Register an existing installation with apkg, verify system files and repair damaged or missing files | ✓ | — | ✓ | ✓ |
| Update from an earlier snapshot and recover after a reset during the update | ✓ | — | ✓ | ✓ |
| Update a second system package alongside `aros-base` and reject conflicting file ownership | ✓ | — | ✓ | ✓ |
| Install an older snapshot, add user files, update from the newer ISO, interrupt, resume and verify the files after reboot | ✓ | — | — | ✓ |
| Build contrib and ports | ✓ | — | — | ✓ |
| Build a single contrib target from a selected repository and branch | ✓ | — | — | ✓ |

The six PC guest checks cover writing a file to `RAM:`, finding `muimaster.library` and `C:Copy`, opening `datatypes.library`, copying `SYS:S` and checking for `Startup-Sequence`, and getting a status line from `apkg inspect`.

Both nightly workflows can also run on demand. See [tests and workflows](docs/testing.md) for instructions and the checks you can run separately.

## Downloads

[Releases](https://github.com/tomaszstaniak/aros-snapshots/releases) use `snapshot-<date>-<commit>` for PC ISOs and `raspi-snapshot-<date>-<commit>` for Raspberry Pi SD images. The targets publish independently. Look for the matching SDK, source archive with submodules, build manifest and checksums. Older releases may contain fewer files.

## Reference snapshots

We propose selecting a tested snapshot each quarter and keeping its image, sources and SDK available for at least 12 months. A name such as `2026.12` would give developers and distributions a common baseline. Distributions could still choose any nightly snapshot. The 12 months refer to download availability. Binary compatibility can change as mainline evolves.
