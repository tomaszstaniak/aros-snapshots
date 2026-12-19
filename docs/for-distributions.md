# Building a distribution on an AROS snapshot

Suppose you want to ship Limpet with your distribution and let users install eza later. You can get both from AROS Packages. You only need to add Limpet to the list of applications on your ISO.

Start with a [PC snapshot](https://github.com/tomaszstaniak/aros-snapshots/releases) you’ve tested with your software, or a [reference snapshot](../references/README.md) kept for at least a year. Keep your settings, artwork and package list in your own repository. When a later snapshot fixes a bug you care about, change the snapshot, rebuild and test the result before offering it to users.

To start right away: the kit's [quick start](../kit/README.md#quick-start).
If you build AROS yourself, the kit takes your ISO instead of a snapshot,
and apkg alone can be added to your system without a distribution:
[add apkg to an existing AROS build](https://github.com/tomaszstaniak/arospkg/blob/main/docs/add-apkg-to-your-aros.md).

[Making a distribution](making-a-distribution.md) starts with the ten decisions of a first release and covers **AROS x86_64 ABIv1 on PC**. We test Raspberry Pi SD images in QEMU too, but the installer and disk update procedure here are specific to PC.

## Where updates come from

An apkg **channel** is a signed list of packages and versions that a publisher offers at a particular address. One channel can carry hundreds of applications. Names like *nightly* and *stable* tell users how you choose which versions to publish. Each channel has its own ID. The trust policy tells apkg which keys can sign the channel and its packages.

A distribution can use several channels at once.

| Channel | Who publishes it | What it provides |
| --- | --- | --- |
| [Snapshots nightly](../channels/nightly/channels.json) | AROS Snapshots | A tested mainline system packaged as `aros-base` for each target |
| Your distribution’s system channel | You | Your build of `aros-base`, including your settings, and the `apkg` package |
| [AROS Packages](https://apkg.cc/packages/x86_64-aros-v1-native) (one address per target, `https://apkg.cc/packages/<target>`) | Catalogue maintainers | Applications that users can install and update through PkgManager |

You can host your system channel on your own HTTPS server. A new nightly leaves your users on the system version you published. Meanwhile, they can update applications from AROS Packages without waiting for your next ISO.

## Choosing applications for the ISO

In your `distribution.toml`, the top-level `channel` setting names the local drawer where the build writes **your system updates**. Each `[[sources]]` entry describes a repository that apkg **reads applications from**. Within that entry, `endpoint` is the address and `channel` is the publisher’s channel ID.

AROS Packages is served at `https://apkg.cc/packages/<target>`. For a PC snapshot, use `x86_64-aros-v1-native`: the address is `https://apkg.cc/packages/x86_64-aros-v1-native` and the channel ID is `091dcba5ce29888f9f28970319dac1df`. The `policy-apps.json` file lets you trust the catalogue for applications without granting permission to replace system files.

With AROS Packages enabled, put this section in your file to ship Limpet.

```toml
[packages]
install = ["limpet"]
```

The build installs Limpet in `SYS:Packages` and records it in apkg’s database. Users can find eza in PkgManager after refreshing the catalogue. To include both on the next ISO, change the same line to `install = ["limpet", "eza"]`. Use the package IDs from the [catalogue](https://github.com/tomaszstaniak/arospkg-index/tree/main/manifests).

## Adding an application to the catalogue

If you already publish a ZIP on Aminet, AROS Archives or your own server, you can keep it there. [Submit a package manifest](https://github.com/tomaszstaniak/arospkg-index#submitting-a-package) with the archive URL, target architecture, ABI and installation details. Once the submission passes review and appears in the channel for your target, any distribution using that channel can include the application by ID.

When someone installs the application, apkg downloads the archive from the author’s server and checks the package it reconstructs against the signed catalogue. Neither the author nor the distribution maintainer needs to run a separate channel for that application.

## Adding software that only your distribution ships

Suppose you maintain a game launcher and want to update it between system releases. Publish it in your own signed application repository. Once you’ve added that source to the distribution, include the launcher’s ID in `packages.install` alongside Limpet. Users can then update the launcher through PkgManager while keeping their current system.

Use `overlay` for files you want to maintain as part of the system, such as a theme or default settings. Software that writes to system drawers such as `C:` or `LIBS:` needs a separately reviewed system package. The application list above installs into `SYS:Packages`.

## Shipping a system update

Build the new ISO with the same signing keys, a newer snapshot tag and a higher distribution version. Publish the new channel files first and the `current` pointer last. That way, users can fetch every file the new index refers to as soon as they see it.

For a PC system update, boot the newer distribution ISO and [update the installed disk](making-a-distribution.md). If the update is interrupted, boot the ISO again and resume it. apkg refuses to replace the running system’s files.

System fixes go into [AROS mainline](https://github.com/aros-development-team/AROS). To pick up a fix, choose a snapshot that includes it. Older snapshots receive no backports.

## Guides for each reader

- **Application authors**: keep your archive where it is and
  [submit a manifest](https://github.com/tomaszstaniak/arospkg-index#submitting-a-package)
  to AROS Packages. The author tool apkg-pack checks your archive and
  manifest before you submit.
- **Distribution maintainers**: [making a distribution](making-a-distribution.md)
  with the distribution kit, which brings apkg and PkgManager ready built,
  or [by hand, with apkg's tools only](distribution-by-hand.md).
- **People working on apkg or the scripts**: [building apkg and the
  scripts from source](building-apkg.md).
- **Users of a distribution**: [installing, applications, system updates
  and rescue](using-a-distribution.md).
