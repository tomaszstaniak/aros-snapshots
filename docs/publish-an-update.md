# Publish an update of your distribution

For a distribution built with the AROS Distribution Kit
([quick start](../kit/README.md#quick-start)). Installed systems update
from your system channel; new and updated applications reach them from
your repository and AROS Packages.

## Quick start

**You need** the kit, your distribution drawer with its keys, your
`publish.sh`, and `published/`: a copy of the `out/` of your last release.

**Do**

1. In `distribution.toml` raise `version` (for example from `"1.0"` to
   `"1.1"`). To move to a newer AROS, change `snapshot` too, or `iso` if
   you build from your own ISO.
2. Build and publish:

   ```sh
   ./build-distribution.sh my-distribution out --previous published --publish ./publish.sh
   ```

3. Keep this release as the base of the next one:

   ```sh
   rm -rf published && cp -R out published
   ```

4. Offer `out/*.iso` for download.

**Check** before you announce it: install your previous release, then
start the new ISO with that installed disk attached and type in a Shell

```text
Execute S:apkg-update-system DH0:
```

or open `Tools/UpdateSystem`. It ends with status 0. After a restart, `Type SYS:S/Release` shows the new
version. That is what your users do.

## What users get

- **The system** from the boot ISO of the new release, with the command
  above. Their files, changed settings, software sources and applications
  stay. A release can be skipped (1.0 to 1.2). If the update is cut off,
  the same command finishes it. [Using a distribution](using-a-distribution.md)
  is the page for your users.
- **Applications** in PkgManager, with **Update all**, as soon as your
  repository or AROS Packages offers them. No new ISO is needed for that.

## Rules that keep updates working

- Build with the same keys every time, and with `--previous`. Installed
  systems trust only the keys they know.
- A new repository, or a new address of yours, reaches installed systems when
  their users run `Execute S:apkg-approve-changes SYS:` after the update.
- `publish.sh` adds files and never deletes any, and publishes `current`
  last. The kit calls it in that order.
- The system is updated from the boot medium, not while it runs.

## More

- [Making a distribution](making-a-distribution.md): decisions 9 and 10,
  and every setting of `distribution.toml`.
- [A distribution by hand](distribution-by-hand.md), step 9: the same
  update without the kit.
- [What is tested](testing.md): three releases on three snapshots,
  including a skipped one, in `test-kit-lifecycle`.
