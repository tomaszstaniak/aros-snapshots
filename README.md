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

## Downloads and test coverage

| Target | Release tag | Required for publication |
| --- | --- | --- |
| PC x86_64 | `snapshot-<date>-<commit>` | Boot the ISO and pass the guest checks |
| Raspberry Pi AArch64 | `raspi-snapshot-<date>-<commit>` | Start Wanderer and open a Shell in QEMU raspi3b, separately for plain and SMP |

The targets publish independently. Look for the PC ISO or Raspberry Pi SD image, matching SDK, source archive with submodules, build manifest and checksums. Older releases may contain fewer files. See [tests and workflows](docs/testing.md) for additional installation and update checks.

## Reference snapshots

We propose selecting a tested snapshot each quarter and keeping its image, sources and SDK available for at least 12 months. A name such as `2026.12` would give developers and distributions a common baseline. Distributions could still choose any nightly snapshot. The 12 months refer to download availability. Binary compatibility can change as mainline evolves.
