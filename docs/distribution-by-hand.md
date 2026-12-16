# A distribution by hand, without the kit

You can make a distribution from a snapshot your own way, with your own
build process, and still update it with apkg. This page lists what apkg
itself needs, what the [distribution kit](making-a-distribution.md#without-building-apkg-yourself)
adds on top, and what is not there yet.

## What apkg needs

1. **Keys.** An author key that signs your packages and a channel key that
   signs your channel, each with a 128-bit identity:

       apkg keygen author.key
       apkg keygen channel.key

2. **A system package of your system.** A drawer that stands for the
   system volume, with a manifest beside it (`kind = "system"`, every path
   relative to the volume, the files a user may edit listed in `config`):

       id              = "my-base"
       version         = "1.0"
       revision        = 1
       summary         = "My AROS"
       category        = "System"
       kind            = "system"
       arch            = "x86_64"
       abi             = "v1"
       depends_checked = true
       config          = ["Prefs/Env-Archive/SYS/theme.var"]

   `tools/apkg-build DRAWER --output my-base-1.0.pkg --sign author.key
   --authority ID --runtime native` of apkg-fusion builds it. A whole
   snapshot system is one package of about 300 MB.

3. **A channel** at an HTTPS address you keep:
   `tools/apkg-channel my-base-1.0.pkg --directory channel --id CHANNEL-ID
   --sign channel.key`. Publish the drawer, its file `current` last.

4. **A trust policy**: a JSON file naming your author identity with the
   `system` permission and your channel identity, each with its public key
   (`apkg key-public KEY`). Ship it with the system; every update names it.

5. **The first update takes the system over.** A snapshot, and a system
   copied by InstallAROS, has no apkg records. The first update from your
   channel, started from a boot medium with the installed disk attached,
   registers it:

       C:apkg channel-update DH0: https://... CHANNEL-ID my-base --policy POLICY --takeover --yes

   The plan lists every existing file it takes over. From then on
   `C:apkg channel-update ... --yes` without `--takeover` updates it, files
   a release drops are removed, and settings the user changed stay.

Nothing else is required: not our repository, our build or our servers.
apkg's sources are in pomaros/apkg-fusion.

## What the kit adds

- The system registered on the ISO already, and moved into place right
  after InstallAROS (`SYS:System/apkg/Finish`), resumable after a reset.
- apkg and PkgManager as a package of their own that comes with every
  system update.
- An applications root (`SYS:Packages`) with your repository and AROS
  Packages listed, applications preinstalled and their files kept so
  apkg can repair them offline.
- The policy in the image (`S:SystemPolicy`) and the commands
  `S:apkg-update-system` and `S:apkg-repair-system` with your channel
  filled in.
- Builds you can repeat, the order of publication, a check that no private
  key is published, and a GitHub Actions workflow.

## What is missing today

- A running system cannot update itself; system updates are made from a
  boot medium.
- No command registers a system in place without a package to compare it
  with; the takeover above is that step.
- InstallAROS copies a fixed list of drawers and knows nothing of apkg's
  records; without the kit's Finish the first update has to take the
  system over.
