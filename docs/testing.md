# Snapshot tests and workflows

[AROS Snapshots](../README.md) publishes PC and Raspberry Pi builds independently. See [GitHub Actions](https://github.com/tomaszstaniak/aros-snapshots/actions) for individual results.

## Every night: PC (x86_64)

Workflow `Build AROS pc-x86_64`. It can also be started by hand for any
commit, with contrib and the ports, or as a trial with another apkg
commit, which is never published.

Every night's build of a new mainline commit is published automatically
when every check below passes; a build that fails one is not. This is the
normal state of the project, for PC and Raspberry Pi. The repository
variable `NIGHTLY_PUBLISH` is `true` for it; removing it, for example
while a release is prepared, pauses publication, and the builds are then
only made and tested.

The PC build compiles AROS from source with GCC 15.2.0 and Rust 1.98.1.
The automatic source selector can pick an official build still in progress.
A manual run with an explicit commit skips that selector. Check the snapshot
manifest for the actual source revision and configure options.

- The final ISO must contain nonempty copies of `Devs/Drivers/nvk.nvdd`, `nouveau.nvdd`, `nvgfx.hidd`, `vulkan.hidd` and `Libs/vulkan.library` matching this build. Run `bash tests/check-pc-vulkan.sh` to test the check with xorriso.
- The system starts from the ISO and passes the checks in `tests/guest`.
- InstallAROS installs it on an empty disk, the system starts from that disk, and a second install over it works too.
- apkg takes over a copy of the system, verifies it and repairs a deleted and an overwritten file.
- apkg updates the previous snapshot to this one, with the machine reset in the middle of the update.
- A second system package, the way a library or an SDK would come, is installed beside `aros-base` into `Libs`, `Developer` and `C`, stays intact through the update of the system, and is updated itself. A package that claims a file of the system is refused.
- The previous snapshot is installed with InstallAROS and gets the user's own files; this build's boot ISO updates the installed system, with a reset in the middle; the updated disk starts, checks out as this build and still holds the user's files. A snapshot that came with apkg set up (from `snapshot-20261213-ac8f8469-r2` on) is updated as a user does it, with the ISO's `S:apkg-update-system` and the trust policy it was installed with; a channel with other keys must be refused and change nothing. An older one is first taken over by apkg.
- InputSim and Screenshot from `guest-tools` are built and run.

The six PC guest checks cover writing a file to `RAM:`, finding `muimaster.library` and `C:Copy`, opening `datatypes.library`, copying `SYS:S` and checking for `Startup-Sequence`, and getting a status line from `apkg inspect`.

The installer screenshot review uses a vision model when a key is available. The results appear in the run summary.

## Every night: Raspberry Pi (AArch64)

Workflow `Build AROS raspi-aarch64`.

The Raspberry Pi build has two variants from the same commit, plain and SMP. Each is started on QEMU's raspi3b machine. The desktop must settle and look like Wanderer's, then the system tests of [tests/guest](../tests/guest/run) are typed into a Shell, from a USB stick, with the results written to another. apkg is built into each variant with the LLVM toolchain of the same build. The release has the SD card image that was started, ready to write to a card.

## Release contents

The current workflows also produce the SDK, the sources of the commit with their submodules, the checksum of every file of the system, and a manifest with the source revisions, the configure options and the SHA-256 of each file.

Everything runs in QEMU on GitHub's machines. Nothing has been tried on real hardware yet.

contrib and the ports are not on the ISO. They can be built on request, to see whether they still build.

## Tests run on demand

These run when the kit, apkg or the scripts change, or by hand. They are
not part of every nightly, so a nightly has not necessarily passed them.
Each one is a workflow of this repository; its last runs are on its page
under [Actions](https://github.com/tomaszstaniak/aros-snapshots/actions).

Distributions and their updates:

- `Test a maintainer's lifecycle with the published kit`: a distribution's
  three releases on three snapshots, made with a kit archive as a
  maintainer would, published to a server over HTTPS, installed with
  InstallAROS, used (an application, the user's data, library and a
  changed setting), updated release by release and once straight from the
  first to the third, skipping one. After each update the mainline files
  that differ between the snapshots (changed, removed and new) are
  compared by SHA-256 with the snapshot of the release, and
  `SYS:S/Release`, `apkg list`, the user's files and the sources are
  checked.
- `Test a distribution moving from one kit to the next`: the first release
  made with kit 0.9.0-rc1, the next ones with a newer kit
  from the same drawer and keys; the ISO's update and repair commands with
  their return codes, a medium with another trust policy and damaged
  archives on the server refused without harm, and a release built from a
  reference snapshot by name.
- `Test a distribution made by hand`: the path of
  [a distribution by hand](distribution-by-hand.md), with apkg's tools,
  curl and xorriso only: two releases on two snapshots, installed,
  registered, used and updated.
- `Make and test the distribution kit`: builds the kit and uses it on a
  clean machine: two releases, the second installed and started.
- `Test building a distribution from a snapshot`: builds the example twice
  and compares the images, installs the next version and checks that the
  package manager's installation is finished.
- `Test a distribution with its repository over HTTPS` and
  `Test Update all through PkgManager`: applications from several
  repositories (the distribution's own and AROS Packages) over HTTPS,
  updated with PkgManager's Update all, with refusals reported.
- `Acceptance test of apkg with a distribution`: two releases with two
  builds of apkg and PkgManager, from installation to an update of the
  package manager itself, with a reset in the middle.

apkg on AROS:

- `Test the store over many updates, prune, rollback, and a real recovery`:
  an application and a system package installed and updated five times,
  with the size of every part of apkg's store measured after each step;
  rollback before and after `apkg prune`, repair after it; and an
  installation cut off by a reset right after apkg decided, checked to be
  pending, recovered first with the disk full and then with space.
- `Test running out of space`: installing and updating applications and a
  system package on a full disk: the status apkg returns, the state it
  leaves, and the same operation once space is freed.
- `Test moving installed nightlies to a newer apkg engine`: a system and an
  application root written by the nightly's `C:apkg`, moved to a build
  with a newer engine, read, repaired and updated by it.
- `Test apkg moving out of aros-base`, `Test a system update staged on the
  running system`, `Test a system package from an author's archive
  (Eleven)`, `Test signed ZIPs (apkg native-signed-zip) on AROS`,
  `Test the channel publisher`: one part of apkg each.

Snapshots:

- `Test the installation of a snapshot`, `Test the update between two
  snapshots`, `Test installing a snapshot and updating it to a newer one`,
  `Test an AROS boot ISO`: the nightly tests above, on any published
  snapshot.
- `Test the release uploader`: how the nightlies put their files into a
  GitHub release, against a stand-in for `gh`: uploads that break off, a
  draft finished by a later run, a draft of another build and a public
  release left as they are.
- `Test reference snapshots`: promotion of real nightlies into a drawer,
  the refusals (incomplete files, no test evidence, a second promotion),
  publishing through a draft release stopped and resumed (never
  published), the index pushed by two targets at once, the index rebuilt
  from the releases, and a distribution built from a reference name.
- `Build one contrib target`: the system plus one contrib target, from any
  contrib repository and branch.
- `Test the Smart File System under load (without apkg)`: a fresh SFS
  partition, or a drawer on the system volume, filled with system drawers
  and one large file in several variants (size, file count, order, quick
  or full format), asked about, flushed and reset at once.

- `Test recovering an installed system from a boot ISO`: a distribution
  made with the public kit, its kernel damaged on a throwaway copy, shown
  not to start, then repaired from the ISO of the same release (with and
  without a network, and without the system's own store), updated from the
  next release's ISO, or repaired with the public snapshot ISO and the
  policy the system holds (another policy refused); each copy started from
  its own disk afterwards and checked.
- `Test a staged system update whose store is lost (host)`: apkg's staging
  commands on Linux when the staging store disappears.

Experimental:

- `Prototype of an automatic system update`: an update environment on a
  partition of its own, started once by GRUB, applying an update the
  running system prepared, finishing one cut off by a reset, repairing a
  system whose kernel was damaged, and falling back to a rescue entry
  after three failed starts. It is a prototype; no release uses it.
- `Prototype of an automatic system update, a series on one partition`:
  three updates one after the other on one update partition, a staging
  store lost after staging, the environment made again from nothing, and
  a system whose kernel and environment are both damaged recovered from a
  boot ISO alone.

The apkg keys are made for each run and thrown away. Nothing apkg publishes here is meant to be installed.

To run the guest test on your own machine against any AROS pc-x86_64 boot ISO (needs QEMU, mtools and xorriso):

```sh
python3 scripts/guest-test.py --iso aros-pc-x86_64.iso --tests tests/guest --out results
```

A test passes only when every check named in the drawer's `expected` file has reported and none failed. A script that stops early fails on the checks it did not reach.

## PC installation under UEFI

The regular `install-test.py` run uses BIOS. For a PC snapshot with apkg, also run the separate UEFI test with an x86_64 EDK II firmware file, QEMU, xorriso and mtools. Use a new output directory.

```sh
python3 scripts/efi-install-test.py --iso "$ISO" --uefi "$OVMF_CODE" --out "$OUT"
```

This test creates a disposable 8 GiB q35 disk. It boots a USB CD-ROM, creates GPT, FAT32 ESP and SFS partitions, then runs InstallAROS with the framebuffer menu entry. The UI steps assume 800×600. Increase `--install-wait` on a slow TCG host. A successful installer screen alone is insufficient. The test checks the Finish log, hides the ESP copy of `/boot` on the temporary image, boots without the installation ISO and requires a finished registration and strict verification of aros-base.

To test a change to the boot payload, use an isolated signing identity and successive channel sequences. Check the compressed kernel and each module on the system partition after each update, then cold boot with the ESP copy still hidden. Test recovery by signing the previous payload at a higher revision. An application rollback cannot undo a system transaction.
