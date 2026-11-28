# AROS snapshots

Test builds of mainline AROS ([aros-development-team/AROS](https://github.com/aros-development-team/AROS), ABIv1) on GitHub-hosted runners.

The `Build AROS pc-x86_64` workflow takes a commit of the AROS repository, builds the cross toolchain and the system, makes the boot ISO, starts it in QEMU and runs `tests/guest/run` inside the started system. A run fails when the system does not reach the desktop or a check fails. Each run reports the commit it built, how long the parts took, the size of the system tree and the result of every check.

The workflow runs every night on the current master and can be started by hand for any commit. contrib and the ports are built only when asked for, in separate jobs, one port at a time, with a table of what built and which files it added.

The `Test an AROS boot ISO` workflow runs a test script against the ISO of an earlier run without building anything. `tests/selftest-fail` holds a script with one failing check, to confirm that a failed check turns a run red.

To run the guest test on your own machine against any AROS pc-x86_64 boot ISO (needs QEMU, mtools and xorriso):

```sh
python3 scripts/guest-test.py --iso aros-pc-x86_64.iso --tests tests/guest --out results
```

This is an experiment. Nothing here is a release.
