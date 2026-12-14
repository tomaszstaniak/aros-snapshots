# apkg channels

Each snapshot that passes its tests is also published as the apkg system package `aros-base` in a signed channel, one channel per platform. A system set up for a channel can then update itself with apkg instead of being reinstalled from a new ISO.

There are two lines with separate keys:

- `nightly`: every published snapshot. The newest seven builds stay in the channel.
- `stable`: chosen snapshots only. It has no keys or builds yet.

For each line this drawer holds the public part:

- `policy.json`: what a system must trust to accept the line's packages, that is the author key with the right to install system packages and the channel key.
- `channels.json`: the channel id of each platform.

The private keys are kept as GitHub Actions secrets of this repository and are never stored here.
