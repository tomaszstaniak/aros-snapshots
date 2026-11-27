# AROS snapshots

Test builds of mainline AROS ([aros-development-team/AROS](https://github.com/aros-development-team/AROS), ABIv1) on GitHub-hosted runners.

The `Build AROS pc-x86_64` workflow takes a commit of the AROS repository, builds the cross toolchain and the system, makes the boot ISO and starts it in QEMU. Each run reports the commit it built, how long the parts took, the size of the system tree and screenshots of the started system.

This is an experiment. Nothing here is a release.
