# Making a distribution ISO from a snapshot

`scripts/make-distribution.py` turns a snapshot into your own boot ISO. Your
system is registered with apkg under your keys, your software repositories
are set up, and the applications you chose are installed. Users who install
it get a system that apkg and PkgManager can update later.

This page is for distribution maintainers. It covers AROS x86_64 ABIv1 on PC.

## What you need

- Linux or macOS with Python 3.11 or later, xorriso, a C compiler, make and curl.
- A checkout of apkg-fusion, branch `integration-0.9.0`. The script builds
  the host `apkg` from it.
- The AROS builds of `apkg` and `PkgManager` you want to ship, if you ship
  newer ones than the snapshot has.
- This repository.

## 1. Make your keys once

```sh
scripts/make-channel-keys.sh path/to/apkg-fusion keys pc-x86_64 > keys.b64
```

The `keys` drawer holds your private signing keys. Keep a copy offline. If
you lose them, your users have to trust a new key by hand. `keys.b64` is the
same drawer as one line of text, for a CI secret. Delete it once you have
stored it.

## 2. Describe your distribution

Make a drawer with a file `distribution.toml`:

```toml
name = "My AROS"
version = "1.0"
snapshot = "snapshot-20261213-ac8f8469"
keys = "keys"
channel = "channel"
overlay = "overlay"
apkg = "path/to/apkg-fusion"
apkg_aros = "bin/apkg"
pkgmanager_aros = "bin/PkgManager"
trust = ["aros-packages-policy.json"]

[[sources]]
name = "AROS Packages"
endpoint = "https://example.org/aros-packages"
channel = "0123456789abcdef0123456789abcdef"

[packages]
install = ["limpet"]
```

- `snapshot` is a release tag from this repository. The script downloads
  its ISO and checks it against the release checksums. With `iso = "file.iso"`
  you can use an ISO you already have.
- `overlay` is a drawer whose files are copied over the system: your
  branding, settings, `S:User-Startup`, your own files. Leave it out if you
  have none.
- `trust` lists the policies of other publishers your users' systems
  accept, for example the one of the repository you add below.
- `sources` are the software repositories PkgManager shows. They are added
  in this order.
- `packages.install` lists the applications installed into the ISO's
  `SYS:Packages`.

## 3. Build the ISO

```sh
python3 scripts/make-distribution.py my-aros/distribution.toml my-aros-1.0.iso
```

The script takes the snapshot's system and puts your overlay on top. It then
packs the result as two signed system packages in `channel`:

- `aros-base`: the system;
- `apkg`: the package manager on its own, so it can be updated without a
  new system.

Next it registers both in the system and installs the applications. The ISO
it writes boots like the snapshot's, on BIOS and UEFI. The last line shows
the ISO's size and SHA-256.

## 4. Installing from your ISO

InstallAROS copies a fixed list of drawers and leaves apkg's records behind.
After InstallAROS, and before restarting, run from the ISO:

```text
Execute S:apkg-finish-install DH0:
```

This copies apkg's records and `SYS:Packages` to the new system and checks
it. Tell your users about this step, or run it from your own installer.

## 5. Publishing updates

Your `channel` drawer is where your users' systems get updates from.
Publish it on your web server over HTTPS. Never change a file there once it
is published. Upload new files first and `current` last.

For a new version, run the script again with the same `keys` and `channel`,
a newer `snapshot` and a higher `version`. Then publish the drawer again.
Your users can update in two ways:

- boot the new ISO with their installed disk attached and run
  `C:apkg channel-update DH0: <your channel> <channel id> aros-base --policy <your policy> --yes`,
  then the same for `apkg`;
- update applications from within the system with PkgManager or
  `C:apkg source-install SYS:Packages <name> --yes`.

The channel id is in `keys/identities.json` under `pc-x86_64`. The policy is
the `policy.json` the script writes into its working drawer.

## What is tested

The `Test building a distribution from a snapshot` workflow builds an
example distribution and installs it with InstallAROS. It then runs
`S:apkg-finish-install`, starts the disk and checks that the system verifies
and keeps the distribution's files. The acceptance workflow goes through
the whole cycle with an application and an update from 1.0 to 1.1.

## Limits of this release

- Updating the running system is not possible. Updates are made from the
  boot ISO of the newer version.
- Each installation from one ISO has the same apkg root identity.
- The shared repository AROS Packages, made from the existing catalogue, is
  not published yet. apkg installs its applications from the authors' own
  ZIP and LHA archives, so nothing has to be uploaded again.
