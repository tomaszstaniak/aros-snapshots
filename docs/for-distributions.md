# Building a distribution on a snapshot

The [README](../README.md#from-mainline-to-a-distribution) shows the proposed release process. The installation and apkg tests below run on PC x86_64. Raspberry Pi testing covers startup in QEMU and a check that apkg runs.

## Who does what

```
mainline AROS → snapshot (this repository) → your distribution → your users
```

- Mainline decides what is in the code.
- This repository builds the commit of each official nightly, tests it, and publishes it if it passes. It picks nothing and changes nothing in the sources.
- Your distribution picks a snapshot, adds its own software and settings, and decides when its users get a newer system.
- Your users pick a distribution and decide when to install an update.

## What a snapshot gives you

Choose a build from [Releases](https://github.com/tomaszstaniak/aros-snapshots/releases). Current workflows produce a PC boot ISO or a Raspberry Pi SD image, plus the SDK, source archive, manifest and checksums. Check the release notes for the upstream commit and available variants.

The system on the PC ISO and on the Raspberry Pi SD image includes apkg, the package manager, as `C:apkg`. The apkg version is fixed for each snapshot and tested with it. apkg comes with no channel set up: where updates come from is your decision.

The whole system is also an apkg package called `aros-base`. This is what lets apkg check the system, repair damaged system files and update it to a newer snapshot. Two parts of the ISO are not in it: `Developer`, the SDK, and the boot loader. How a disk starts is set up by the installer, so an update does not touch GRUB's `core.img`, and keeps a changed `grub.cfg`. On the Raspberry Pi a changed `config.txt` is kept too.

## Proposed distribution workflow

1. **A channel.** A channel is a drawer of files: a signed index and the package archives. It can sit on any web server, on GitHub Pages, or on a CD or a disk. Your channel is signed with your own key, and your users' systems trust that key.
2. **The system package.** You take `aros-base` of the snapshot you picked and publish it on your channel.
3. **Your own software**, packed as apkg packages and published on the same channel.
4. **Your ISO.** The snapshot's ISO plus your channel settings, your public key and your software.

To move your users to a newer snapshot, you publish its `aros-base` on your channel. Nothing reaches your users until you do that.

## How an update would reach users

1. apkg sees a newer `aros-base` on your channel.
2. It replaces only the system files that changed. Files that belong to your other packages, and files the user made, stay as they are. Settings under `Prefs/Env-Archive` that the user changed are kept.
3. After an interruption, boot the update environment again so apkg can finish the transaction.

A system cannot replace its own files while it is running. For now the update is done from a started boot ISO of the newer snapshot, with the installed disk beside it. The `Test installing a snapshot and updating it to a newer one` workflow does exactly this.

## Ready and not ready

Ready and tested every night:

- apkg on the ISO, reading channels from drawers (a CD, a disk, a network share) and over HTTPS, with the certificate checked;
- packing the system as `aros-base`;
- taking over a system, verifying it and repairing damaged files;
- updating from the previous snapshot, with a power cut in the middle.

Not ready yet:

- **Our own channel.** Snapshots are not yet published as a channel, and the keys used in tests are thrown away after each run. A channel with a kept key comes next.
- **A template for your channel.** There is no ready script yet for taking `aros-base` into your channel under your key.
- **Packages outside `SYS:Packages/`.** An ordinary package installs into its own drawer under `SYS:Packages/`. Software that has to go into the system, such as libraries or an SDK, can be a second system package beside `aros-base`, as long as no file belongs to both. What it cannot do yet: be removed, add an assign or a line to `S:User-Startup` without owning the whole file, or keep protection bits and comments.
- **Updating the running system.** It is not possible today, because files in use cannot be replaced. Updating from a started boot ISO is the supported way for now.

## Fixes

There are no backports. A fix reaches a snapshot once it is in mainline and the nightly with it passes the tests. You take it by moving to that snapshot.
