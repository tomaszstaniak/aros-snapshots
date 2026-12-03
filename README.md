# AROS snapshots

Test builds of mainline AROS ([aros-development-team/AROS](https://github.com/aros-development-team/AROS), ABIv1) on GitHub-hosted runners.

The `Build AROS pc-x86_64` workflow takes a commit of the AROS repository, builds the cross toolchain and the system, makes the boot ISO, starts it in QEMU and runs `tests/guest/run` inside the started system. A run fails when the system does not reach the desktop or a check fails. Each run reports the commit it built, how long the parts took, the size of the system tree and the result of every check.

The workflow runs every night on the commit of the official pc-x86_64 nightly build, so a snapshot and the nightly of the same day are built from the same sources. The commit is read from the check run the nightly build reports on GitHub (`scripts/nightly-commit.sh`). The workflow can also be started by hand for any commit. contrib and the ports are built only when asked for, in separate jobs, one port at a time, with a table of what built and which files it added.

A nightly build that started and passed `tests/guest` is published under [Releases](https://github.com/tomaszstaniak/aros-snapshots/releases) as `snapshot-<date>-<commit>`, with the boot ISO, its checksum and the checksums of every file of the system. The date and the commit are those of the AROS sources. A published snapshot is never replaced. Which snapshot a distribution builds on is the distribution's choice.

The `Test an AROS boot ISO` workflow runs a test script against the ISO of an earlier run without building anything. `tests/selftest-fail` holds a script with one failing check, to confirm that a failed check turns a run red.

The same run packs the built system (everything outside `Developer`) as the apkg system package `aros-base`, publishes it into a signed channel and tests it inside the started system: a second disk is partitioned and formatted, the system is copied to it, apkg takes the copy over, verifies it, and repairs a deleted and an overwritten file. `scripts/apkg-system-test.sh` does all of it and also runs locally. The keys are made for each run; nothing published here is meant to be installed.

`tests/apkg-update` is the update from one build to the next, with the power cut in the middle: the copy of an older build is taken over, the update to a newer build is started, the machine is reset as soon as apkg begins to place files, and after the restart apkg has to finish the update and the system has to verify as the newer build. Each run does this from the newest published snapshot older than the build; `scripts/apkg-update-test.sh` runs it locally from two boot ISOs. The apkg tests come after the publication of the ISO and do not hold it back.

`Test the update between two snapshots` runs the same update test on any two published snapshots without building the system.

Every run also installs the system from the ISO on an empty hard disk with InstallAROS, starts it from the disk, installs once more over it and starts it again. The installer is driven from the keyboard and every page stays at its defaults. `Test the installation of a snapshot` runs this on a published snapshot. It can put the hard disk on the SATA (AHCI) controller of a q35 machine instead of IDE.

The disk installed by InstallAROS is then started once more and apkg takes the running system over as `aros-base` and verifies it (`tests/apkg-installed`). This step does not hold back a snapshot.

Two programs from `guest-tools` (InputSim and Screenshot) are built with the compiler of the same run and checked in the started system: one types commands into a new Shell window, the other writes a PNG of the screen. This step does not hold back a snapshot.

`Build one contrib target` builds the system and one make target of contrib from any contrib repository and branch.

To run the guest test on your own machine against any AROS pc-x86_64 boot ISO (needs QEMU, mtools and xorriso):

```sh
python3 scripts/guest-test.py --iso aros-pc-x86_64.iso --tests tests/guest --out results
```

The snapshots are unchanged mainline builds that started in QEMU and passed the checks listed in each release. They have not been tried on real hardware.
