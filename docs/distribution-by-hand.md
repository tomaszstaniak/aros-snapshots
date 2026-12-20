# A distribution by hand, without the kit

You can make a distribution from a snapshot your own way, with your own
build process, and still update it with apkg. You need curl, xorriso,
python3 and the apkg engine of [arospkg](https://github.com/tomaszstaniak/arospkg)
built on your machine (`make -C engine build/apkg`; the commit this page is
tested with is in `.github/apkg-ref` here); nothing else of this
repository. Every step
below is what [tests/distribution-by-hand/maintainer.sh](../tests/distribution-by-hand/maintainer.sh)
runs, and [its workflow](../.github/workflows/test-distribution-by-hand.yml)
installs, registers and updates the result in AROS.

## The steps

1. **The snapshot.** Download a PC ISO and its `SHA256SUMS` from a release
   and check it (`sha256sum -c`). Its `-manifest.json` names the full AROS
   commit. Use a snapshot from 20261210 on: earlier ones have no `C:apkg`.

   Your own AROS build works the same way: use its ISO wherever this page
   says the snapshot. If it has no `C:apkg`, copy `apkg` from the
   [apkg 1.0 archive](https://github.com/tomaszstaniak/arospkg#downloads)
   into `C:` of the tree in step 4, so the ISO can register and update
   installed systems (step 8).

2. **Keys, once.** An author key that signs your packages and a channel
   key that signs your channels, and a random 128-bit identity for your
   author and for each channel:

       apkg keygen author.key
       apkg keygen channel.key
       python3 -c 'import secrets; print(secrets.token_hex(16))'

3. **The trust policy, once.** A JSON file naming your author with the
   `system` permission and your channels, each with its public key
   (`apkg key-public KEY`). The format is in `maintainer.sh`; apkg refuses a
   policy whose authorities, channels or keys are not in ascending order of
   their ids. Ship the same file with every release.

4. **Your system.** Unpack the ISO (`xorriso -osirrox on -indev ISO -extract / tree`),
   copy your files over it (theme, settings, your own files), and write a
   release record such as `S/Release` with your name, version, the
   snapshot and the AROS commit.

5. **The system package.** A copy of the tree without the medium's own
   files (`Developer`, `efi`, `.disk`, `boot.catalog`, `efi.img`,
   `boot/grub/i386-pc/eltorito.img`), and a manifest beside it:

       id              = "my-base"
       version         = "1.0"
       revision        = 1
       summary         = "My AROS"
       category        = "System"
       kind            = "system"
       arch            = "x86_64"
       abi             = "v1"
       depends_checked = true
       config          = ["Prefs/Env-Archive/SYS/theme.var", ...]

   `config` lists the files a user may change (the whole
   `Prefs/Env-Archive` drawer is a good start): an update keeps the user's
   version of them. Pack it with
   `tools/apkg-build my-base --output my-base-1.0.pkg --sign author.key --authority ID --runtime native`.

6. **Channels.** `tools/apkg-channel my-base-1.0.pkg --directory system-channel --id CHANNEL-ID --sign channel.key`.
   An application goes the same way into a channel of its own. Keep both
   drawers: the next release is added to them. Publish them at HTTPS
   addresses (new files first, `current` last), put them on the medium,
   or both.

7. **The ISO.** The tree, with the channels and the policy in a drawer
   InstallAROS does not copy (here `/MyDist`), written with the snapshot's
   boot records:

       xorriso -as mkisofs -o my-aros-1.0.iso -V "My AROS" -R -sysid AROS-X86_64-PC \
         --grub2-mbr --interval:local_fs:0s-15s:zero_mbrpt,zero_gpt,zero_apm:SNAPSHOT.iso \
         --protective-msdos-label -partition_cyl_align off \
         -efi-boot-part --efi-boot-image -c boot.catalog \
         -b boot/grub/i386-pc/eltorito.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
         -eltorito-alt-boot -e efi.img -no-emul-boot tree

8. **Install and register.** Users install with InstallAROS. InstallAROS
   copies files but not apkg's records, so the installed system is not
   registered yet. Started from your ISO with the installed disk attached,
   the first update takes it over (the plan lists every file it takes
   over):

       C:apkg channel-update DH0: SYS:MyDist/system-channel CHANNEL-ID my-base --policy SYS:MyDist/policy.json --target x86_64-aros-v1-native --takeover --yes

   Applications go into an applications root on the running system:

       C:apkg init SYS:Packages x86_64-aros-v1-native POLICY --yes
       C:apkg source-add SYS:Packages Mine ADDRESS-OR-DRAWER APP-CHANNEL-ID
       C:apkg source-install SYS:Packages hello

   If your repository publishes `channels.json` (as `mkchannel.py` and
   the Distribution Kit write it), apkg 1.0 also adds it by its address
   alone: `C:apkg source-add SYS:Packages ADDRESS`. It takes the
   repository's own name and the channel id from that file.

   The snapshots' `C:apkg` shows the plan and asks before it changes
   anything; a script passes the plan's digest back with `--confirm DIGEST`
   (newer apkg also accepts `--yes`). An argument it does not know makes it
   stop without a message.

9. **The next release.** Steps 4 to 7 on another snapshot with a higher
   version, adding to the same channels. From the new ISO, the same
   `channel-update` without `--takeover` updates the installed system: the
   new snapshot's files, the files you dropped removed, the user's changed
   settings and own files kept. `source-install` brings the new version of
   an application.

## What does what

| Step | apkg itself | The distribution kit adds | Missing today |
|---|---|---|---|
| Keys, policy | `keygen`, `key-public` | `make-keys.sh`; the policy is written for you | a command that writes a policy |
| System package, channels | `apkg-build`, `apkg-channel` | splits `apkg` from `aros-base`, with `apkg >= version` | |
| The ISO | (xorriso) | the snapshot's boot records; from kit 1.0.0 also `S:apkg-update-system`, `S:apkg-repair-system`, `S:SystemPolicy`, `S:Release` | |
| Registration | `channel-update --takeover`, once, from the boot medium (`apkg adopt` registers a single bundle in place) | the system registered on the ISO and moved into place by `SYS:System/apkg/Finish` right after InstallAROS | |
| Applications | `init`, `source-add`, `source-install` | the applications root, your repository and AROS Packages set up, applications preinstalled | |
| Updates | `channel-update` from the boot medium | the update and repair commands on the ISO (kit 1.0.0) | updating a running system |
| Trust changes | `policy` (by hand on each system) | | a policy change carried by an update |

The `C:apkg` of a snapshot is the engine the nightly ships (see
`.github/apkg-ref-nightly`); it registers and updates your system. To ship a
newer apkg or PkgManager you need their AROS builds
([Building apkg](building-apkg.md)) or the kit's.
