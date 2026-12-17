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
