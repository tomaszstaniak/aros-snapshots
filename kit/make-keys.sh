#!/bin/bash
# Makes your distribution's keys, once: an author key, a channel key and
# their identities, in DRAWER (default: keys). Prints the same as one line
# (base64 of a tar.gz): put it into your CI's secrets as DISTRIBUTION_KEYS.
# Keep a copy of DRAWER offline: a lost channel key means a new channel
# that every installed system has to trust anew. Never commit it.
#
#   make-keys.sh [DRAWER]
set -euo pipefail
kit=$(cd "$(dirname "$0")" && pwd)
exec bash "$kit/scripts/make-channel-keys.sh" "$kit/apkg-fusion" "${1:-keys}" pc-x86_64
