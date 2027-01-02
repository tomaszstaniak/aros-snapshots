# apkg channels of AROS Snapshots

An apkg channel is a signed list of packages that a publisher offers at
one address. A system that trusts the channel's keys can update itself
from it with apkg instead of being reinstalled from a new ISO.

## What is what

| | What it is | Who updates from it | State |
| --- | --- | --- | --- |
| Nightly channel | Every published PC and Pi snapshot as the system package `aros-base`, one channel per platform. The newest seven builds stay in it. | Systems that follow mainline directly, set up for it by hand | Published, with the keys of this drawer's `nightly/` |
| Stable channel | Chosen snapshots only. | Nobody yet | Not published: no keys, no builds |
| Reference snapshot | Not a channel: a nightly kept as a release under a name such as `YYYY.MM` ([references](../references/README.md)). | Nobody updates from it; a distribution builds from it | Tooling ready, none published |
| A distribution's own channel | The distribution's `aros-base` (the snapshot plus its own files) and its `apkg`, signed with the distribution's keys, on its own server. | That distribution's installed systems | Made by each distribution ([making a distribution](../docs/making-a-distribution.md)) |

An installed distribution follows only its own channel for system
updates. A new nightly, a new reference snapshot or a stable channel
changes nothing on it until the distribution publishes a release made
from the new snapshot.

## What this drawer holds

For each line (`nightly/`), the public part:

- `policy.json`: what a system must trust to accept the line's packages,
  that is the author key with the right to install system packages and
  the channel key.
- `channels.json`: the channel id of each platform.

The private keys are kept as GitHub Actions secrets of this repository
and are never stored here.

## Where a snapshot's channel address comes from

A snapshot ISO names its update source, `<base>/nightly/<platform>`. The
base comes only from the Actions configuration of this repository, never
from the scripts:

- `SNAPSHOTS_CHANNEL_BASE` (variable): the `https://` address the channel
  lines are served from, for example `https://apkg.cc` (the
  nightly channel of PCs is then `https://apkg.cc/nightly/pc-x86_64`).
  Without it nothing is published.
- `CHANNEL_HOST`, `CHANNEL_USER`, `CHANNEL_KNOWN_HOSTS` (variables),
  `CHANNEL_SSH_KEY` and `CHANNEL_NIGHTLY_KEYS` (secrets): the server the
  build uploads to and the keys it signs with.

Before a publishing build starts, and again before it uploads, the build
reads the channel from the server and compares its `current` with the one
the public address serves. A channel that cannot be read, or an address
that serves another place, stops the publication with nothing changed.
After a change to the server run the workflow "Check the channel server",
which only reads. The first publication of a platform or line has no
channel to read and must say so: `CHANNEL_FIRST=yes` in the environment
of `scripts/channel-publish.sh`, for that one run.

A snapshot is published only after every test of its build passed, and
only when `scripts/check-public-iso.py` finds in its ISO the channel of
`CHANNEL_NIGHTLY_KEYS` at that address and nothing of a test build (an
address that resolves nowhere, a local drawer, keys made for a run).
The release is made as a draft, aros-base goes into the channel, and
then the release is made public. Trial builds use keys made for the run
and are never published.

## Raspberry Pi package targets

The plain and SMP channels have different IDs. Both use the target
`aarch64-aros-v1-raspi`, matching the apkg runtime on the SD card.
Older Pi channel entries through 1 January 2027 were labelled
`x86_64-aros-v1-native` by mistake. They count towards the same seven
builds until they leave the channel. The Pi images shipped without a
configured system package root. If you manually set up a root with the
old PC target, it cannot select new Pi packages. Keep that installation
intact and test a separate root with the Pi target before migrating.
