# AROS snapshots

Tested builds of mainline AROS (ABIv1) for PC (x86_64) and the Raspberry Pi (AArch64).

AROS has an official nightly build, but nobody checks whether a given night's build boots, installs or can be updated. Here the same commit is built again every night and tested in QEMU. If it passes, it goes to [Releases](https://github.com/tomaszstaniak/aros-snapshots/releases): `snapshot-<date>-<commit>` for PC, `raspi-snapshot-<date>-<commit>` for the Raspberry Pi. The two are built and published apart, so a failure on one does not hold back the other. If it fails, that night is skipped. Published files are never changed; a Raspberry Pi variant that failed one night can be added to its release by a later run of the same commit.

This is not a distribution and not a fork. The sources are mainline, unchanged. The one thing added to the system is apkg, the package manager, as `C:apkg`.

## Why use it

If you maintain a distribution, you can build on a snapshot instead of guessing which nightly is safe. You know the exact commit and what was tested on it. Which snapshot you pick is up to you. A good way: take a recent one, put your own software on it, use it for a while, and stay on it if nothing breaks. If something does, try the one before. Snapshots that distributions settle on can get an extra name, such as `2026.12`, so others can find them. [Building a distribution on a snapshot](docs/for-distributions.md) explains what a snapshot gives you and what your distribution adds.

If you are a user, you will most likely get a snapshot through your distribution, not from here. The aim is that your distribution can then move your system to a newer snapshot with apkg, without a reinstall and without touching your own files. That works in the tests already, but not yet on a real installed system.

If you work on AROS itself, the list of snapshots shows the last night something worked and the first night it didn't, with the commits. You can also run the same tests on your own ISO.

## Why apkg

Every snapshot is also packed as an apkg system package. apkg knows each file it put in place, so it can check the system, fix a damaged file and update to a newer snapshot while leaving everything else alone. If the power goes off in the middle of an update, it finishes after the restart. This is what lets a distribution update a system without a reinstall.

## What is tested every night

- The system starts from the ISO and passes the checks in `tests/guest`. Only this decides whether the snapshot is published.
- InstallAROS installs it on an empty disk, the system starts from that disk, and a second install over it works too.
- apkg takes over a copy of the system, verifies it and repairs a deleted and an overwritten file.
- apkg updates the previous snapshot to this one, with the machine reset in the middle of the update.
- A second system package, the way a library or an SDK would come, is installed beside `aros-base` into `Libs`, `Developer` and `C`, stays intact through the update of the system, and is updated itself. A package that claims a file of the system is refused.
- apkg takes over the system that InstallAROS installed.
- InputSim and Screenshot from `guest-tools` are built and run.

The Raspberry Pi build has two variants from the same commit, plain and SMP. Each is started on QEMU's raspi3b machine: the desktop must settle, look like Wanderer's and open a Shell window when asked. The tests above do not run on it yet. The release has the SD card image that was started, ready to write to a card.

Every release also has the SDK, the sources of the commit with their submodules, the checksum of every file of the system, and a manifest with the source revisions, the configure options and the SHA-256 of each file.

Everything runs in QEMU on GitHub's machines. Nothing has been tried on real hardware yet.

contrib and the ports are not on the ISO. They can be built on request, to see whether they still build.

## Workflows

- `Build AROS raspi-aarch64`: the nightly Raspberry Pi build, both variants, with the start test.
- `Build AROS pc-x86_64`: the nightly build and all the tests above. Can be started by hand for any commit, and with contrib and the ports.
- `Test an AROS boot ISO`: runs the tests against the ISO of an earlier run.
- `Test the installation of a snapshot`: the InstallAROS test on a published snapshot, with the disk on IDE or SATA.
- `Test the update between two snapshots`: the apkg update test between any two published snapshots.
- `Test installing a snapshot and updating it to a newer one`: the whole way of a user's system. InstallAROS installs the older snapshot, the user's own files go on it, apkg updates it to the newer snapshot from the newer boot ISO (with a reset in the middle), and the updated disk has to start, check out as the newer snapshot and still hold the user's files.
- `Build one contrib target`: the system plus one contrib target, from any contrib repository and branch.

The apkg keys are made for each run and thrown away. Nothing apkg publishes here is meant to be installed.

To run the guest test on your own machine against any AROS pc-x86_64 boot ISO (needs QEMU, mtools and xorriso):

```sh
python3 scripts/guest-test.py --iso aros-pc-x86_64.iso --tests tests/guest --out results
```
