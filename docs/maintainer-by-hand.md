# Preparing a distribution on AROS, the traditional way

This page is for people who already make AROS distributions by installing
a system, adjusting it on AROS and handing out a disk image. You can keep
working that way and give your users system and application updates
through apkg. You need no Linux machine, no keys, no channel of your own
and no compiler. The [Distribution Kit](making-a-distribution.md) is an
optional alternative for building your own ISOs, channels and releases.

What works with the published snapshots and what needs the managed
snapshot `snapshot-20261213-ac8f8469-r2` (being prepared for release) is
marked in each step.

## 1. Pick a snapshot and install it

Download a PC x86_64 ABIv1 ISO from the
[releases](https://github.com/tomaszstaniak/aros-snapshots/releases), check
it against the release's `SHA256SUMS`, start it and install it with
InstallAROS as usual.

- **Snapshots up to `snapshot-20261213-ac8f8469`:** the installed system
  has `C:apkg`, but apkg does not manage it: there is no `SYS:.apkg`, no
  PkgManager and no list of software sources. Its `C:apkg` (engine
  20406a6) cannot give a copied system an identity of its own (step 5),
  and it cannot read an applications root whose source list a newer apkg
  wrote (it accepts no space in a source name, as in "AROS Packages").
  Use apkg 1.0.0 and its PkgManager for the applications.
- **`snapshot-20261213-ac8f8469-r2`:** carries apkg 1.0.0 as `C:apkg`, with
  PkgManager and the two scripts used in step 5, and is managed by apkg
  from the first start. If you start from it, most of steps 2 and 5 are
  already done; see [using a snapshot](using-a-snapshot.md).

## 2. Let apkg manage the system and the applications

Start the snapshot's boot ISO again with your installed disk attached
(it appears as `AROS:` beside the ISO's `SYS:`), and register the
installed files as the package `aros-base` of the Snapshots channel:

    apkg channel-update AROS: CHANNEL-ADDRESS CHANNEL-ID aros-base --policy POLICY --target x86_64-aros-v1-native --takeover --yes
    Copy POLICY AROS:S/SnapshotsPolicy

`--takeover` accepts the files that are already there. Keep the policy on
the disk: every later update names it. The channel id and policy are in
[channels/nightly](../channels/nightly). Then create the applications
root with AROS Packages as its source:

    apkg init AROS:Packages x86_64-aros-v1-native policy-apps.json --yes
    apkg source-add AROS:Packages "AROS Packages" https://apkg.cc/packages/x86_64-aros-v1-native 091dcba5ce29888f9f28970319dac1df --yes

`policy-apps.json` is on the `channel` branch of
[arospkg-index](https://github.com/tomaszstaniak/arospkg-index/tree/channel).

- The address of the system channel of snapshots is
  `https://apkg.cc/nightly/pc-x86_64`. Use apkg 1.0.0 for this step, not
  the `C:apkg` of the 20261212 snapshot, which refuses HTTPS channels.

## 3. Make it your distribution, on AROS

Start the installed system and adjust it the way you always have:
PkgManager for applications from AROS Packages, programs, libraries,
classes, wallpapers, settings, your own drawers, lines in
`S:User-Startup`.

What a later system update does with your changes:

| You changed | After a system update |
|---|---|
| Settings the system ships (`Prefs/Env-Archive/...`) | kept |
| Your own files, drawers, programs, libraries, classes, wallpapers | kept |
| Lines in `S:User-Startup` | kept |
| Applications installed with PkgManager, the software sources | kept, and they keep updating |
| Other files of the system (not settings) | replaced by the snapshot's version |
| A file of yours at a path a newer snapshot adds | the update stops before changing anything (status 14) and your file stays; move it, then update |

So keep your changes in your own files and drawers, in `S:User-Startup`
and in settings. Do not edit system files you want to keep, and do not
put your files at paths the system may use later (a drawer of your own is
safe).

## 4. Your own software repository (optional)

You can add a repository of your own beside AROS Packages; PkgManager
shows the applications of all sources in one list. Building a signed
repository needs apkg's `apkg-build` and `apkg-channel` on a
computer with Python; see [A distribution by hand](distribution-by-hand.md).

## 5. Prepare the system for copying, then make the image

Every installation apkg manages has an identity (`root_id`) for the system
root `SYS:` and one for the applications root `SYS:Packages`. Copies of
one image must not share them. As the very last step before shutting the
system down to make the image, run:

    Execute S:apkg-prepare-copy

It removes the identity records apkg keeps beside the roots and arranges a
one-time step for the next start: each copy started from the image gives
itself new identities (`apkg root-renew SYS: --if-copied` and the same for
`SYS:Packages`), writes what it did to `SYS:System/apkg-copy/renew.log`
and removes the step. Later starts keep the identities.

Do not start the prepared system again before the image is made. If you
do, it renews its own identities, and you run `S:apkg-prepare-copy` again.

Without this step: a system copied file by file onto a newly formatted
volume is recognised as a copy by `root-renew --if-copied`, but a
byte-for-byte image of a system that has already renewed its identities is
not; such copies keep the same identities.

- The snapshots up to `snapshot-20261213-ac8f8469` do not have
  `S:apkg-prepare-copy`, and their `C:apkg` has no `root-renew`.
- `snapshot-20261213-ac8f8469-r2` has both.

## 6. Updating your users' systems

A system update comes from the boot ISO of a newer snapshot, because apkg
does not replace the system it runs from. Start the newer ISO with the
installed disk attached and run:

    apkg channel-update AROS: CHANNEL-ADDRESS CHANNEL-ID aros-base --policy AROS:S/SnapshotsPolicy --yes

The update brings the newer `C:apkg` along with the rest of the system.
Applications are updated from the running system, in PkgManager
(**Update all**) or with `apkg`.

Your users update to whatever the Snapshots channel offers when they run
the update; you decide when by telling them which ISO to use. If you need
a system of your own that only you update, use your own system channel:
[A distribution by hand](distribution-by-hand.md) or the
[Distribution Kit](making-a-distribution.md).

## Limits

- Repair of a damaged system needs the boot ISO and the network: the
  installed system's store holds no copy of the system files.
- System updates of Raspberry Pi installations are not covered.
- The update replaces system files you changed (step 3).
