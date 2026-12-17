# Reference snapshots

A reference snapshot is one nightly snapshot chosen for a quarter and kept
for at least twelve months under a readable name in the form `YYYY.MM`. Use it
as the base of a distribution when you want a system that many others use
too and that stays downloadable; use a nightly when you need a newer fix.

<!-- index: written from index.json by scripts/promote-reference.py -->
| Name | PC x86_64 | Raspberry Pi | Raspberry Pi SMP |
|---|---|---|---|
| none yet | | | |
<!-- /index -->

Each reference snapshot is the nightly itself: the same ISO or SD card
image, SDK, sources, file list, manifest and checksums, copied into a
release of its own (`reference-NAME-TARGET`) with `reference.json`, which
names the nightly, the full AROS commit, the SHA-256 of every file and the
tests the nightly passed. Nothing is built again. Each target can name a
different nightly, or none.

A reference snapshot does not change after it is published, and it makes
no promise that later nightlies keep its ABI.

Programs read [index.json](index.json): for every name and target, the
release, the nightly, the AROS commit, the image and the SHA-256 of
`reference.json`. The distribution kit (0.9.0-rc2, a candidate) accepts `snapshot = "YYYY.MM"` and
records the exact nightly and commit it resolved in its build summary.

A new reference snapshot does not update any distribution. A distribution
chooses its base and decides itself when it moves to another one.
