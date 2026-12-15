# Snapshot tests and workflows

[AROS Snapshots](../README.md) publishes PC and Raspberry Pi builds independently. See [GitHub Actions](https://github.com/tomaszstaniak/aros-snapshots/actions) for individual results.

## PC (x86_64) nightly checks

- The system starts from the ISO and passes the checks in `tests/guest`. Only this decides whether the snapshot is published.
- InstallAROS installs it on an empty disk, the system starts from that disk, and a second install over it works too.
- apkg takes over a copy of the system, verifies it and repairs a deleted and an overwritten file.
- apkg updates the previous snapshot to this one, with the machine reset in the middle of the update.
- A second system package, the way a library or an SDK would come, is installed beside `aros-base` into `Libs`, `Developer` and `C`, stays intact through the update of the system, and is updated itself. A package that claims a file of the system is refused.
- The previous snapshot is installed with InstallAROS and gets the user's own files; this build's boot ISO takes the installed system over with apkg and updates it, with a reset in the middle; the updated disk starts, checks out as this build and still holds the user's files.
- InputSim and Screenshot from `guest-tools` are built and run.

The six PC guest checks cover writing a file to `RAM:`, finding `muimaster.library` and `C:Copy`, opening `datatypes.library`, copying `SYS:S` and checking for `Startup-Sequence`, and getting a status line from `apkg inspect`.

The installer screenshot review uses a vision model when a key is available. The results appear in the run summary.

## Raspberry Pi (AArch64) checks

The Raspberry Pi build has two variants from the same commit, plain and SMP. Each is started on QEMU's raspi3b machine. The desktop must settle and look like Wanderer's, then the system tests of [tests/guest](../tests/guest/run) are typed into a Shell, from a USB stick, with the results written to another. apkg is built into each variant with the LLVM toolchain of the same build. The release has the SD card image that was started, ready to write to a card.

## Release contents

The current workflows also produce the SDK, the sources of the commit with their submodules, the checksum of every file of the system, and a manifest with the source revisions, the configure options and the SHA-256 of each file.

Everything runs in QEMU on GitHub's machines. Nothing has been tried on real hardware yet.

contrib and the ports are not on the ISO. They can be built on request, to see whether they still build.

## Workflows

- `Build AROS raspi-aarch64`: the nightly Raspberry Pi build, both variants, with the system tests.
- `Build AROS pc-x86_64`: the nightly build and all the tests above. Can be started by hand for any commit, and with contrib and the ports.
- `Test an AROS boot ISO`: runs the tests against the ISO of an earlier run.
- `Test the installation of a snapshot`: the InstallAROS test on a published snapshot, with the disk on IDE or SATA.
- `Test the update between two snapshots`: the apkg update test between any two published snapshots.
- `Test installing a snapshot and updating it to a newer one`: the whole way of a user's system. InstallAROS installs the older snapshot, the user's own files go on it, apkg updates it to the newer snapshot from the newer boot ISO (with a reset in the middle), and the updated disk has to start, check out as the newer snapshot and still hold the user's files.
- `Test building a distribution from a snapshot`: builds `examples/distribution` twice with `scripts/make-distribution.py` and compares the two images, builds its next version, installs it with InstallAROS and checks that InstallAROS, or else the first start, finishes the installation of apkg (see the [distribution guide](making-a-distribution.md)).
- `Acceptance test of apkg with a distribution`: a distribution 1.0 and 1.1 with two different builds of apkg and PkgManager, from installation through an application update, a system and package manager update with a reset in the middle, to another application update with the new apkg.
- `Build one contrib target`: the system plus one contrib target, from any contrib repository and branch.

The apkg keys are made for each run and thrown away. Nothing apkg publishes here is meant to be installed.

To run the guest test on your own machine against any AROS pc-x86_64 boot ISO (needs QEMU, mtools and xorriso):

```sh
python3 scripts/guest-test.py --iso aros-pc-x86_64.iso --tests tests/guest --out results
```

A test passes only when every check named in the drawer's `expected` file has reported and none failed. A script that stops early fails on the checks it did not reach.
