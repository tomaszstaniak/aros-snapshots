# Building apkg and the scripts from source

This page is for people who work on apkg, PkgManager or the distribution
scripts. A distribution maintainer does not need it: the
[distribution kit](making-a-distribution.md#5-how-do-i-use-the-distribution-kit)
brings everything ready built, and [a distribution by hand](distribution-by-hand.md)
needs only apkg's host tools.

## What you need

- Linux with Python 3.11 or later, xorriso, a C compiler, make, curl and
  git. apkg's packing tools refuse files that carry extended attributes,
  which macOS adds to new files, so build distributions on Linux.
- A checkout of [arospkg](https://github.com/tomaszstaniak/arospkg): apkg's
  engine is its `engine/` drawer. `.github/apkg-repo` of this repository
  names the repository, `.github/apkg-ref` the commit the kit and the tests
  use. The nightly PC build takes `C:apkg` from `.github/apkg-ref-nightly-pc`.
  Raspberry Pi uses `.github/apkg-ref-nightly`.
- For the AROS programs: an AROS x86_64 ABIv1 cross compiler (GCC 15.2.0 for the PC snapshot)
  and the SDK of a snapshot (its `-sdk.tar.xz`).

## The host apkg

```sh
make -C arospkg/engine build/apkg
```

`build/apkg` makes keys, reads and checks packages and channels and
manages a root on the host. `tools/apkg-build` packs a drawer with its
manifest into a signed package, `tools/apkg-channel` adds packages to a
signed channel.

## apkg and PkgManager for AROS

```sh
AROS_V1_TC=path/to/toolchain AROS_V1_SDK=path/to/Developer OUT=bin \
  sh arospkg/engine/tools/build-pkgmanager-mainline.sh
```

`bin/apkg` and `bin/PkgManager` are what a distribution ships as `C:apkg`
and `Utilities/PkgManager`.

## make-distribution.py without the kit

The kit runs this script for you. Called directly, from a checkout of this
repository:

```sh
scripts/make-channel-keys.sh path/to/arospkg/engine my-aros/keys pc-x86_64 > keys.b64
python3 scripts/make-distribution.py my-aros/distribution.toml my-aros-1.0.iso --repository-only
# publish my-aros/repository at its endpoint, current last
python3 scripts/make-distribution.py my-aros/distribution.toml my-aros-1.0.iso
# publish my-aros/channel at system_source, current last
```

In `distribution.toml`, `apkg` names the engine drawer of the checkout, `apkg_aros` and
`pkgmanager_aros` the AROS programs. With `--local-repository` the image
lists your repository by its local drawer instead of its address: for test
builds only. `keys.b64` is the keys drawer as one line, for a CI secret;
delete it once stored.

## Making the kit

`.github/workflows/kit.yml` builds the kit for an arospkg commit and a
version, tests every way of building with it, and keeps it as an artifact.
Publishing it as a release is a separate, deliberate step.
