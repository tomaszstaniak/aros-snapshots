# Using a snapshot

This page is for people who install a PC snapshot (AROS x86_64, ABIv1)
directly, without a distribution on top. It applies to snapshots whose
ISO comes with apkg set up; the release notes of a snapshot say so. The
first is `snapshot-20261213-ac8f8469-r2`, which carries apkg 1.0.0 as
`C:apkg`. Older snapshots, up to
`snapshot-20261213-ac8f8469`, install a system that apkg does not manage
yet.

## Which snapshot

Each PC release is named `snapshot-<date>-<commit>`: the date and the
first eight characters of the AROS mainline commit it is built from. A
later build of the same commit is a **revision**, named
`snapshot-<date>-<commit>-r2`, `-r3` and so on. A revision has the same
AROS sources; what changed is the snapshot's own part, such as apkg,
PkgManager or their setup, and its release notes say what. For apkg it is
a newer version of the system, so an installed snapshot updates to it.

A reference snapshot, `YYYY.MM`, is one tested nightly kept for at least a
year ([references](../references/README.md)). Take it when you want the
same base as others for longer; take the newest nightly for the newest
mainline.

## Installing

Start the ISO and install with InstallAROS. Nothing has to be typed
afterwards. The installed system is the registered system package
`aros-base` of the snapshot, with:

- **PkgManager** in `SYS:Utilities`, which lists the applications of
  AROS Packages (`https://apkg.cc/packages/x86_64-aros-v1-native`), the
  shared catalogue, and installs them into `SYS:Packages`;
- **apkg** as `C:apkg`, the same engine on the command line;
- the snapshot's channel (`https://apkg.cc/nightly/pc-x86_64`) named as
  the source of system updates;
- identities of its own for the system and the applications, so two
  installations from the same ISO are told apart.

`Type SYS:S/Release` shows the snapshot, its revision, the AROS commit,
the apkg engine and where system updates come from. `C:apkg list SYS:`
shows the installed system, for example `aros-base 20261213 revision 2`.

## Applications

PkgManager and its **Update all** work as described in
[using a distribution](using-a-distribution.md#installing-and-updating-applications).
In a Shell:

```text
apkg source-install SYS:Packages fastfetch --yes
apkg source-search SYS:Packages image
```

More software sources can be added beside AROS Packages, for example a
distribution's own repository. A source signed by another publisher must
first be trusted by the applications root (`apkg policy SYS:Packages
FILE`), which shows what changes and asks for confirmation.

## Updating the system

The system, with apkg and PkgManager, is updated from the ISO of a newer
snapshot or revision. Start it with the installed disk attached (here
`DH0:`) and type in a Shell:

```text
Execute S:apkg-update-system DH0:
```

It takes the newer `aros-base` from the snapshot's channel. On a machine
without a network, give it a copy of the channel instead, for example on
a USB stick: `Execute S:apkg-update-system DH0: CHANNEL=USB0:channel`.
Your settings, files, software sources and applications stay. A system
file you changed by hand is replaced by the snapshot's; settings under
`Prefs/Env-Archive` are kept. A file of your own at a path a newer
snapshot brings stops the update (status 14) before anything changes:
move it away and run the command again.

## Following another system channel

A distribution maintainer can point an installed snapshot to another
system channel, their own, once their packages are trusted by the
system's policy:

```text
apkg system-source SYS:
apkg system-source SYS: https://example.org/my-distribution/pc-x86_64 <channel id> --package aros-base
```

The first line shows the current source. Building a distribution, by hand
or with the kit, is described in [for distributions](for-distributions.md).

## When the system does not start

Start the ISO with the disk attached and run
`Execute S:apkg-repair-system DH0:`. It puts back the system files from
the snapshot's channel, so it needs the network or a copy of the channel
(`CHANNEL=`). The disk does not keep copies of the system's own files.

## UEFI installation on PC

On new installations made with the EFI-aware snapshot installer, GRUB starts on the EFI System Partition (ESP) and reads the kernel and modules from the matching AROS system partition on that disk. The ESP still holds the loader and its menu. Leave those files in place. If GRUB reports that it is using the EFI boot copy, the kernel may be older than the installed system. Check the partition layout before updating.

After InstallAROS finishes, check `SYS:System/apkg/finish.log` for `Finished: apkg manages`. On older media the installer could report success while this log showed missing files under `boot/grub`. Boot from the matching installation medium before retrying Finish. Updating system files alone does not replace a previously installed ESP menu. Back up the disk before changing the boot setup. Keep bootable recovery media available. System packages do not support application rollback.

Two installs from the same ISO share a marker. The default menu prefers the first AROS partition on GPT partition 3. For dual boot, give each menu entry its own GRUB root and matching AROS `bootdevice=` setting. Installing the bootloader again can overwrite a custom menu.
