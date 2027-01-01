#!/usr/bin/env python3
"""Builds a distribution's boot ISO from a snapshot: the snapshot's system,
your files on top, the system registered with apkg under your keys, your
software repositories and the packages you chose installed into the tree,
and the same boot setup as the snapshot's ISO.

    make-distribution.py distribution.toml OUTPUT.iso [--work DIR]
                         [--repository-only] [--local-repository]

docs/making-a-distribution.md describes the configuration, and
examples/distribution/ uses every part of it. In short (paths are relative
to the configuration file):

    name = "Example AROS"          # ISO volume name
    version = "1.0"                # your version of aros-base and apkg
    revision = 1                   # optional: your build of that version (default 1);
                                   # a higher revision of the same version is an update
    snapshot = "snapshot-20261213-ac8f8469"   # a nightly, or a published
                                   # reference snapshot by name: "YYYY.MM"
    # iso = "aros-pc-x86_64-20261213-ac8f8469.iso"   # or a local ISO instead
    keys = "keys"                  # your keys, from scripts/make-channel-keys.sh
    channel = "channel"            # your system channel, written here; publish it
    system_source = "https://..."  # where you publish `channel`
    overlay = "overlay"            # optional: files copied over the system
    trust = ["more-policy.json"]   # optional: other publishers your systems trust
    apkg = "apkg"                  # the apkg engine source (engine/ of arospkg; built here with make)
    apkg_aros = "apkg"             # optional: the AROS apkg to ship as C:apkg
    pkgmanager_aros = "PkgManager" # optional: the AROS PkgManager, as Utilities/PkgManager
    apkg_package = true            # optional: false keeps apkg and PkgManager inside
                                   # aros-base instead of a package `apkg` of their own
    volume = "Example AROS"        # optional: the ISO's volume name (default: name)
    built_from = "<commit>"        # optional: recorded in SYS:S/Release (the commit
                                   # of the scripts that made the image)
    test_build = true              # optional: an image never published; its addresses
                                   # may resolve nowhere (https://x.invalid)

    [repository]                   # optional: your own software repository
    name = "Example AROS"          # what users see; also written to channels.json
    publisher = "Example team"     # optional
    endpoint = "https://..."       # where you publish `directory`
    directory = "repository"       # written here, signed with your keys
    packages = ["packages/Welcome"]   # drawers, each with DRAWER.arospkg.toml beside it

    [aros_packages]                # the shared catalogue; every key is optional
    enabled = true                 # listed on every installed system
    system_packages = false        # also trust its reviewed system packages
    pin = "<commit>"               # build from this state of the catalogue
    address = "https://..."        # the address installed systems read it from
                                   # (default: AROS_PACKAGES_ADDRESS below)

    [[sources]]                    # more software repositories, in order
    name = "Other"
    endpoint = "https://..."
    channel = "0123456789abcdef0123456789abcdef"
    enabled = true

    [packages]
    install = ["limpet=0.16.2-r1", "eza"]   # name, or name=version[-rREVISION]

What it does, in order:

1. Takes the snapshot's ISO (downloaded once and checked against the
   release's SHA256SUMS) and unpacks its files. A snapshot that already
   comes with apkg set up (snapshots from 2026-12 on) is first brought back
   to its plain system files: the records, the seed and the scripts of
   that setup are left out, and the distribution's own are made below. An
   ISO whose apkg setup is newer than this script knows is refused.
2. Removes what the file ISOREMOVE beside the configuration lists (one path
   a line; scripts/iso_remove.py), if there is one, and copies the overlay
   over the rest: branding, settings, your own files.
3. Packs the result as two system packages signed with your keys and puts
   them into your channel: `apkg`, the package manager on its own, and
   `aros-base`, every other system file. aros-base requires at least the
   apkg of its own version (apkg >= VERSION), so a system update brings a
   new enough package manager along in the same transaction.
4. Registers both in the tree (apkg takes over the files that are there)
   under a trust policy of your keys, your repository, AROS Packages and
   the `trust` files, and names `system_source` as the system's update
   source.
5. Builds your repository, adds the software repositories (yours, then
   `sources`, then AROS Packages) and installs the packages, all through
   apkg, into the applications root SYS:Packages of the tree.
6. Puts a copy of apkg's records into SYS:System/apkg, which InstallAROS
   copies, and SYS:System/apkg/Finish, which moves them into place on an
   installed system. InstallAROS runs it through its post-install script
   (SYS:Tools/InstallAROS-Post-Install); if that fails, the first start of
   the installed system runs it (through ENVARC:SYS/Packages).
   SYS:S/Release says what the system is: the distribution and its
   version, the snapshot (and reference snapshot) and AROS commit it is
   built on, the platform, apkg, the system channel; it is part of
   aros-base, so every system update replaces it. The build's summary
   (its last line, "release") records the same.
7. Writes the ISO with the snapshot's boot records (BIOS and UEFI), and
   OUTPUT.iso.contents.json: what the image holds, to compare two builds
   with scripts/compare-distributions.py.

Needs Python 3.11 or later, xorriso, a C compiler and make for the host
apkg, and network access for the snapshot and the repositories.
"""
import argparse, hashlib, importlib, json, os, re, secrets, shutil, stat, subprocess, sys, time, tomllib, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import channel_parts, file_names, iso_remove, system_parts, updates
make_system_channel = importlib.import_module('make-system-channel')
# Where snapshots and reference snapshots are published, and the index of
# reference snapshots. The environment can name other places (tests).
RELEASES = os.environ.get('AROS_SNAPSHOTS_RELEASES',
                          'https://github.com/tomaszstaniak/aros-snapshots/releases/download')
AROS_COMMITS = 'https://api.github.com/repos/aros-development-team/AROS/commits'
REFERENCES = os.environ.get('AROS_SNAPSHOTS_REFERENCES',
                            'https://raw.githubusercontent.com/tomaszstaniak/aros-snapshots/main/references/index.json')
TARGET = 'x86_64-aros-v1-native'
PLATFORM = 'pc-x86_64'
# Files apkg itself consists of; they form the package `apkg`.
APKG_FILES = ['C/apkg', 'Utilities/PkgManager', 'Utilities/PkgManager.info']
# AROS Packages, the shared catalogue: github.com/tomaszstaniak/arospkg-index,
# branch `channel`. Its policy is read from the same place as its channel
# and checked against these ids.
AROS_PACKAGES = {
    'name': 'AROS Packages',
    'base': 'https://raw.githubusercontent.com/tomaszstaniak/arospkg-index',
    'branch': 'channel',
    'channel': '091dcba5ce29888f9f28970319dac1df',
    'apps_authority': 'fe83988c3db200517210a82e2ff40055',
    'system_authority': '7321350c9d455e36f08f2ee464247a04',
}
# The address of AROS Packages that installed systems keep (+ /TARGET):
# https://apkg.cc/packages, which redirects (HTTPS) to the channel branch
# above; the one value to change if the catalogue moves. The environment
# variable AROS_PACKAGES_ADDRESS or [aros_packages] address overrides it;
# the build itself reads the catalogue from 'base' above.
AROS_PACKAGES_ADDRESS = os.environ.get('AROS_PACKAGES_ADDRESS') or 'https://apkg.cc/packages'
# Packages a distribution does not install. arospkg is the apkg 0.8
# client: its apkg and PkgManager keep their own registry in SYS:Packages/db,
# which makes apkg 0.9 refuse every change to that root, and its self-update
# offers to replace C:apkg with the 0.8 one.
NOT_INSTALLABLE = {'arospkg': 'it is the apkg 0.8 client, and this system has apkg 0.9 '
                              'as C:apkg and Utilities/PkgManager'}
# Addresses that do not stay: never written into an image.
TEMPORARY_HOSTS = ('on-forge.com',)
# Addresses for documentation (RFC 2606), as the kit's example has them.
SAMPLE_HOSTS = ('example.org', 'example.com', 'example.net', 'example')
# The form of the apkg setup an ISO comes with, as SYS:System/apkg/format
# names it (none: 1, the first snapshots with apkg set up). An ISO with a
# higher one was made by newer scripts than these.
SETUP_FORMAT = 1

# Where the installation is finished: InstallAROS's post-install script
# (POST_INSTALL below), and failing that the first start of the installed
# system. S:Startup-Sequence executes
# S/Package-Startup in every drawer named by a variable in ENV:SYS/Packages.
# InstallAROS copies Prefs/Env-Archive and System, so the variable and the
# drawer reach the installed disk; it does not copy SYS:.apkg or
# SYS:Packages. On the boot ISO SYS:.apkg exists and nothing happens.
SETUP_VARIABLE = 'apkg-setup'
SETUP_DRAWER = 'System/apkg'
PACKAGE_STARTUP = """; {name} {version}: when the installation of the package manager apkg
; was not finished after InstallAROS, the first start of the installed
; system finishes it: SYS:{drawer}/Finish moves apkg's records into place.
; A run that was cut off (SYS:{drawer}/progress) is taken up at the next
; start. Started by S:Startup-Sequence through ENVARC:SYS/Packages/{variable},
; which Finish removes when it is done. On the boot ISO the records are in
; place beside the seed, and nothing happens.
; No Quit here: S:Startup-Sequence runs this script inline, and Quit would
; end the whole startup (no Workbench). Finish runs as its own process.
If NOT EXISTS SYS:{drawer}/finished
  If EXISTS SYS:{drawer}/progress/started
    Run >NIL: Execute SYS:{drawer}/Finish-At-Start
  Else
    If NOT EXISTS SYS:.apkg
      If EXISTS SYS:{drawer}/seed/system
        Run >NIL: Execute SYS:{drawer}/Finish-At-Start
      EndIf
    EndIf
  EndIf
EndIf
"""
# ReadArgs takes 256 characters of arguments and refuses a longer line, so
# RequestChoice then opens nothing: the texts below stay well under that.
FINISH_AT_START = """; {name} {version}: started at the first start of the installed system by
; S/Package-Startup, as a process of its own.
Stack 40960
Execute SYS:{drawer}/Finish SYS:
If NOT EXISTS SYS:{drawer}/finished
  If NOT EXISTS ENV:{stop}
    C:RequestChoice "Package manager" "The installation of the applications and the*Npackage manager is not finished. The reason is in*NSYS:{drawer}/finish.log.*N*NTo try again, start again, or enter in a Shell:*NExecute SYS:{drawer}/Finish SYS:" "OK"
  EndIf
EndIf
"""
# Moves the seed into place on TARGET (the new system's volume after
# InstallAROS, or SYS: at its first start) and checks it. Every step looks
# at what is on the disk, so a run cut off by a reset is taken up by the
# next one; SYS:{drawer}/progress records that a run started and what the
# seed held then. When a step fails, what this installation put in place
# goes back into the seed, so the script can run again.
FINISH = """; {name} {version}: finishes the installation of the package manager apkg
; on a system installed with InstallAROS, which copies only fixed drawers.
; The seed in this drawer holds apkg's records as the boot ISO has them.
; They are moved (renamed, not copied) into place:
;
;   seed/system          to  TARGET.apkg                  the system's registry and
;                            apkg's data of both roots (their sources, and the
;                            applications' files by digest, from which apkg
;                            repairs them offline)
;   seed/Packages        to  TARGETPackages               the applications
;   seed/apps            to  TARGETPackages/.apkg         their registry
;
; Seeds made by an earlier kit also hold system-sources, apps-sources and
; apps-objects, which go beside the roots (TARGET.apkg-sources,
; TARGETPackages.apkg-sources, TARGETPackages.apkg-objects).
;
; Then the system, apkg and every application are verified; an application
; whose files lost their protection bits in a copy is repaired first.
;
; progress/started says a run began; progress/had-* say what the seed held
; then. Each step moves only what is still in the seed, so a run cut off by
; a reset goes on where it stopped, at the next start or by hand. The
; drawers this script makes for itself (Packages.apkg-new, Packages.apkg-old)
; are recorded in progress before they exist, and only a recorded one is
; ever deleted. When a step fails, only what was in the seed goes back into
; it, the reason is in finish.log, and the script can be run again:
;
;   Execute SYS:{drawer}/Finish SYS:
;
; If even that cannot be done, nothing more is moved or deleted: progress
; stays, finish.log says where everything is, and the next start tries
; again. Only a run that verified everything writes SYS:{drawer}/finished,
; and only then is anything cleaned up. No Quit: a script this one is
; executed from would end with it.
.KEY target/A
.BRA {{
.KET }}
FailAt 21
Stack 8388608
{one_disk}
; finished counts only together with apkg's records on this volume: a copy
; of another system's record (InstallAROS copies System) is not this one's.
If EXISTS @D@/finished
  If EXISTS @T@.apkg/state
    Echo "{{target}}: the installation of apkg is already finished."
    Echo >>@LOG@ "{{target}}: the installation of apkg is already finished."
    Skip tidy
  EndIf
  Echo >>@LOG@ "{{target}}{drawer}/finished is not this volume's: {{target}} has no apkg records. The installation goes on."
EndIf
; A seed that Prepare-Target began from an installed system but did not
; make whole: the reason is above.
If EXISTS @S@/incomplete
  Echo >>@LOG@ "The seed on {{target}} was not made whole (the reason is above), so the installation cannot be finished. Install again from a system whose installation is finished, or from the ISO."
  Skip failed
EndIf
If EXISTS @P@/started
  Echo >>@LOG@ "Continuing the interrupted run on {{target}} ({name} {version})"
Else
  If EXISTS @T@.apkg
    If EXISTS @S@/system
      Echo "{{target}} already has apkg's records: a boot medium, or a system not installed from it. Nothing was changed."
    Else
      Echo "{{target}} already has apkg's records. Nothing to finish."
    EndIf
    Skip end
  EndIf
  If NOT EXISTS @S@/system
    Echo "{{target}}{drawer}/seed has no records, so {{target}} was not installed from this boot ISO. Nothing to finish."
    Skip end
  EndIf
  Echo >>@LOG@ "Finishing the installation of apkg on {{target}} ({name} {version})"
  Echo "Finishing the installation of {name} {version}. With a large system this takes several minutes."
  If EXISTS @S@/system-sources
    If EXISTS @T@.apkg-sources
      Echo >>@LOG@ "{{target}}.apkg-sources already exists and was not replaced."
      Skip failed
    EndIf
  EndIf
  If EXISTS @S@/Packages
    If EXISTS @T@Packages
      Echo >>@LOG@ "{{target}}Packages already exists and was not replaced. If the distribution's own post-install script copies SYS:Packages, take that step out: this script brings the applications."
      Skip failed
    EndIf
  EndIf
  If EXISTS @S@/apps-sources
    If EXISTS @T@Packages.apkg-sources
      Echo >>@LOG@ "{{target}}Packages.apkg-sources already exists and was not replaced."
      Skip failed
    EndIf
  EndIf
  If EXISTS @S@/apps-objects
    If EXISTS @T@Packages.apkg-objects
      Echo >>@LOG@ "{{target}}Packages.apkg-objects already exists and was not replaced."
      Skip failed
    EndIf
  EndIf
  ; progress without started: a start cut off before anything moved.
  If EXISTS @P@
    Delete >NIL: @P@ ALL QUIET
    If WARN
      Echo >>@LOG@ "{{target}}{drawer}/progress, left by a run cut off before it started, cannot be removed."
      Skip failed
    EndIf
  EndIf
  MakeDir >NIL: @P@
  If WARN
    Echo >>@LOG@ "{{target}}{drawer}/progress cannot be made."
    Skip failed
  EndIf
  If EXISTS @S@/system-sources
    @MARK:had-system-sources@
  EndIf
  If EXISTS @S@/Packages
    @MARK:had-packages@
  EndIf
  If EXISTS @S@/apps
    @MARK:had-apps@
  EndIf
  If EXISTS @S@/apps-sources
    @MARK:had-apps-sources@
  EndIf
  If EXISTS @S@/apps-objects
    @MARK:had-apps-objects@
  EndIf
  If EXISTS @S@/from-system
    @MARK:had-from-system@
  EndIf
  ; Written last, and on the disk before anything moves: a run is taken up
  ; only with everything above in place.
  @MARK:started@
  @FLUSH@
EndIf

{emptied}
@RESET:system@
If EXISTS @S@/system
  Rename @S@/system @T@.apkg QUIET
  If WARN
    Echo >>@LOG@ "Moving the system's registry to {{target}}.apkg failed."
    Skip undo
  EndIf
EndIf
If NOT EXISTS @T@.apkg
  Echo >>@LOG@ "{{target}}.apkg is missing, and the seed does not hold it."
  Skip undo
EndIf
@STOP:system@
If EXISTS @S@/system-sources
  Rename @S@/system-sources @T@.apkg-sources QUIET
  If WARN
    Echo >>@LOG@ "Moving the update source to {{target}}.apkg-sources failed."
    Skip undo
  EndIf
EndIf
@STOP:system-sources@
; InstallAROS copies files without their protection bits, which apkg
; records for applications (the modes in their packages). From the boot
; medium the applications are therefore copied with CLONE from the
; medium's seed, into a drawer that gets its name only when the copy is
; whole; without the medium, the copy InstallAROS made is moved, and the
; applications are repaired below.
If EXISTS @P@/had-packages
  If EXISTS @T@Packages.apkg-new
    If EXISTS @P@/made-new
      Delete >NIL: @T@Packages.apkg-new ALL QUIET
      If WARN
        Echo >>@LOG@ "Removing the unfinished copy {{target}}Packages.apkg-new failed."
        Skip undo
      EndIf
    EndIf
    Delete >NIL: @P@/made-new QUIET
  EndIf
  If NOT EXISTS @T@Packages
    If EXISTS @S@/Packages
      If NOT "{{target}}" EQ "SYS:"
        If EXISTS SYS:{drawer}/seed/Packages
          If EXISTS @T@Packages.apkg-new
            Echo >>@LOG@ "{{target}}Packages.apkg-new exists but was not made by this installation. Nothing in it was changed. Move it elsewhere and try again."
            Skip undo
          EndIf
          @MARK:made-new@
          @FLUSH@
          MakeDir >NIL: @T@Packages.apkg-new
          If WARN
            Delete >NIL: @P@/made-new QUIET
            Echo >>@LOG@ "Making {{target}}Packages.apkg-new failed."
            Skip undo
          EndIf
          @RESET:copy@
          Echo "Copying the applications"
          Copy SYS:{drawer}/seed/Packages @T@Packages.apkg-new ALL CLONE QUIET
          If WARN
            Echo >>@LOG@ "Copying the applications from the boot medium to {{target}}Packages failed. Check that the disk has free space."
            Skip undo
          EndIf
          @MARK:copy-named@
          @FLUSH@
          Rename @T@Packages.apkg-new @T@Packages QUIET
          If WARN
            Delete >NIL: @P@/copy-named QUIET
            Echo >>@LOG@ "Naming the copy of the applications {{target}}Packages failed."
            Skip undo
          EndIf
          Delete >NIL: @P@/made-new QUIET
        EndIf
      EndIf
    EndIf
  EndIf
  If NOT EXISTS @T@Packages
    If EXISTS @S@/Packages
      If EXISTS @P@/copy-named
        Delete >NIL: @P@/copy-named QUIET
        If WARN
          Echo >>@LOG@ "{{target}}{drawer}/progress/copy-named cannot be removed."
          Skip undo
        EndIf
      EndIf
      @RESET:packages@
      Rename @S@/Packages @T@Packages QUIET
      If WARN
        Echo >>@LOG@ "Moving the applications to {{target}}Packages failed."
        Skip undo
      EndIf
      If EXISTS @P@/had-from-system
        Echo >>@LOG@ "The applications are set up again from their files by digest, offline."
      Else
        Echo >>@LOG@ "InstallAROS copied the applications without their protection bits. Any application whose files do not match its package is repaired."
      EndIf
    EndIf
  EndIf
  If NOT EXISTS @T@Packages
    Echo >>@LOG@ "{{target}}Packages is missing, and the seed does not hold it."
    Skip undo
  EndIf
EndIf
@STOP:packages@
If EXISTS @S@/apps
  Rename @S@/apps @T@Packages/.apkg QUIET
  If WARN
    Echo >>@LOG@ "Moving the applications' registry to {{target}}Packages/.apkg failed."
    Skip undo
  EndIf
EndIf
@STOP:apps@
If EXISTS @S@/apps-sources
  Rename @S@/apps-sources @T@Packages.apkg-sources QUIET
  If WARN
    Echo >>@LOG@ "Moving the software sources to {{target}}Packages.apkg-sources failed."
    Skip undo
  EndIf
EndIf
@STOP:apps-sources@
If EXISTS @S@/apps-objects
  Rename @S@/apps-objects @T@Packages.apkg-objects QUIET
  If WARN
    Echo >>@LOG@ "Moving the applications' files by digest to {{target}}Packages.apkg-objects failed."
    Skip undo
  EndIf
EndIf
@FLUSH@

{identity}
@STOP:identity@

{extras}
; InstallAROS skips boot/grub during the system copy. BIOS installs
; populate it separately and own core.img. Never overlay an existing
; drawer. Stage on the destination so a reset cannot leave half a tree.
If NOT EXISTS @T@boot/grub
  If EXISTS SYS:boot/grub
    Echo >>@LOG@ "Restoring the missing boot/grub drawer from the installation medium."
    Copy SYS:boot/grub @P@/grub ALL CLONE QUIET
    If WARN
      Echo >>@LOG@ "Could not stage boot/grub."
      Skip undo
    EndIf
    If EXISTS @P@/grub/i386-pc/core.img
      Delete >NIL: @P@/grub/i386-pc/core.img QUIET
      If EXISTS @P@/grub/i386-pc/core.img
        Skip undo
      EndIf
    EndIf
    Rename @P@/grub @T@boot/grub QUIET
    If WARN
      Echo >>@LOG@ "Could not install boot/grub."
      Skip undo
    EndIf
  EndIf
EndIf
{verify_system}
If EXISTS @P@/had-from-system
  ; Seed made from an installed system: every application it had installed,
  ; set up again from the files by digest, offline, and checked.
  @RESET:repair@
  C:apkg >>@LOG@ repair {{target}}Packages --all --yes{progress}
  If $RC GT 0 VAL
    Echo >>@LOG@ "The applications could not be set up again from their files (see above)."
    Skip undo
  EndIf
  C:apkg >RAM:apkg-check verify {{target}}Packages --all{strict}{progress}
  If $RC GT 0 VAL
    Type >>@LOG@ RAM:apkg-check
    Echo >>@LOG@ "The files of the applications do not match their packages (see above)."
    Skip undo
  EndIf
Else
{verify_apps}
EndIf

Delete >NIL: RAM:apkg-check QUIET
Delete >NIL: RAM:apkg-faults QUIET

; Everything is in place and verifies. The record of that goes to the disk
; before anything is cleaned up: until it is there, the next start takes
; this run up again.
@RESET:finished@
Echo >@D@/finished "finished"
If NOT EXISTS @D@/finished
  Echo >>@LOG@ "Everything is in place and checked, but {{target}}{drawer}/finished could not be written. The installation is finished again at the next start."
  Skip failed
EndIf
@FLUSH@
Echo >>@LOG@ "Finished: apkg manages {{target}} and {{target}}Packages."
Echo "The installation of apkg on {{target}} is finished."

Lab tidy
; After the record above only. Each item is this script's own, so a run
; cut off here is tidied up by the next one.
If EXISTS @T@Prefs/Env-Archive/SYS/Packages/{variable}
  Delete >NIL: @T@Prefs/Env-Archive/SYS/Packages/{variable} QUIET
  If WARN
    Echo >>@LOG@ "{{target}}Prefs/Env-Archive/SYS/Packages/{variable} cannot be removed; the start finds the installation finished and does nothing."
  EndIf
EndIf
If "{{target}}" EQ "SYS:"
  If EXISTS ENV:SYS/Packages/{variable}
    Delete >NIL: ENV:SYS/Packages/{variable} QUIET
  EndIf
EndIf
If EXISTS @P@/made-new
  If EXISTS @T@Packages.apkg-new
    Delete >NIL: @T@Packages.apkg-new ALL QUIET
  EndIf
EndIf
If EXISTS @P@/made-old
  If EXISTS @T@Packages.apkg-old
    Delete >NIL: @T@Packages.apkg-old ALL QUIET
  EndIf
EndIf
; The seed's applications are left only after a copy from the medium.
If EXISTS @D@/leftover
  Delete >NIL: @D@/leftover ALL QUIET
EndIf
If EXISTS @S@/Packages
  Rename @S@/Packages @D@/leftover QUIET
  If NOT WARN
    Delete >NIL: @D@/leftover ALL QUIET
  EndIf
EndIf
If EXISTS @S@/from-system
  Delete >NIL: @S@/from-system QUIET
EndIf
If EXISTS @P@
  Delete >NIL: @P@ ALL QUIET
EndIf
Skip end

Lab undo
; Only what the seed held when the run started goes back; what was on the
; disk before stays. A step that cannot be undone stops the undoing.
Echo >>@LOG@ "Putting apkg's records back into the seed."
If EXISTS @P@/had-apps-objects
  If EXISTS @T@Packages.apkg-objects
    If EXISTS @S@/apps-objects
      Echo >>@LOG@ "Both {{target}}Packages.apkg-objects and the seed's apps-objects exist."
      Skip stuck
    EndIf
    Rename @T@Packages.apkg-objects @S@/apps-objects QUIET
    If WARN
      Echo >>@LOG@ "Moving {{target}}Packages.apkg-objects back into the seed failed."
      Skip stuck
    EndIf
  EndIf
EndIf
If EXISTS @P@/had-apps-sources
  If EXISTS @T@Packages.apkg-sources
    If EXISTS @S@/apps-sources
      Echo >>@LOG@ "Both {{target}}Packages.apkg-sources and the seed's apps-sources exist."
      Skip stuck
    EndIf
    Rename @T@Packages.apkg-sources @S@/apps-sources QUIET
    If WARN
      Echo >>@LOG@ "Moving {{target}}Packages.apkg-sources back into the seed failed."
      Skip stuck
    EndIf
  EndIf
EndIf
If EXISTS @P@/had-apps
  If EXISTS @T@Packages/.apkg
    If EXISTS @S@/apps
      Echo >>@LOG@ "Both {{target}}Packages/.apkg and the seed's apps exist."
      Skip stuck
    EndIf
    Rename @T@Packages/.apkg @S@/apps QUIET
    If WARN
      Echo >>@LOG@ "Moving {{target}}Packages/.apkg back into the seed failed."
      Skip stuck
    EndIf
  EndIf
EndIf
If EXISTS @P@/had-packages
  If EXISTS @T@Packages.apkg-new
    If EXISTS @P@/made-new
      Delete >NIL: @T@Packages.apkg-new ALL QUIET
      If WARN
        Echo >>@LOG@ "Removing the unfinished copy {{target}}Packages.apkg-new failed."
        Skip stuck
      EndIf
    EndIf
  EndIf
  If EXISTS @T@Packages
    If EXISTS @S@/Packages
      ; The seed still holds the applications: what is on the disk is this
      ; script's copy from the boot medium, if progress says it named it.
      If NOT EXISTS @P@/copy-named
        Echo >>@LOG@ "{{target}}Packages and the seed's Packages both exist, and this script did not make the first."
        Skip stuck
      EndIf
      If EXISTS @T@Packages.apkg-old
        If EXISTS @P@/made-old
          Delete >NIL: @T@Packages.apkg-old ALL QUIET
        EndIf
      EndIf
      If EXISTS @T@Packages.apkg-old
        Echo >>@LOG@ "{{target}}Packages.apkg-old exists but was not made by this installation. Nothing in it was changed."
        Skip stuck
      EndIf
      @MARK-UNDO:made-old@
      @FLUSH@
      Rename @T@Packages @T@Packages.apkg-old QUIET
      If WARN
        Delete >NIL: @P@/made-old QUIET
        Echo >>@LOG@ "Moving the copy {{target}}Packages aside failed."
        Skip stuck
      EndIf
      Delete >NIL: @T@Packages.apkg-old ALL QUIET
      If WARN
        Echo >>@LOG@ "Removing the copy {{target}}Packages.apkg-old failed; it is removed when the installation is finished."
      EndIf
    Else
      Rename @T@Packages @S@/Packages QUIET
      If WARN
        Echo >>@LOG@ "Moving {{target}}Packages back into the seed failed."
        Skip stuck
      EndIf
    EndIf
  EndIf
EndIf
If EXISTS @P@/had-system-sources
  If EXISTS @T@.apkg-sources
    If EXISTS @S@/system-sources
      Echo >>@LOG@ "Both {{target}}.apkg-sources and the seed's system-sources exist."
      Skip stuck
    EndIf
    Rename @T@.apkg-sources @S@/system-sources QUIET
    If WARN
      Echo >>@LOG@ "Moving {{target}}.apkg-sources back into the seed failed."
      Skip stuck
    EndIf
  EndIf
EndIf
If EXISTS @T@.apkg
  If EXISTS @S@/system
    Echo >>@LOG@ "Both {{target}}.apkg and the seed's system exist."
    Skip stuck
  EndIf
  Rename @T@.apkg @S@/system QUIET
  If WARN
    Echo >>@LOG@ "Moving {{target}}.apkg back into the seed failed."
    Skip stuck
  EndIf
EndIf
@FLUSH@
If EXISTS @T@Packages.apkg-old
  If EXISTS @P@/made-old
    Skip failed
  EndIf
EndIf
Lab abandon
Delete >NIL: @P@ ALL QUIET
Lab failed
Echo >>@LOG@ "Not finished; the seed is kept. To try again: Execute SYS:{drawer}/Finish {{target}}"
Echo "The installation of apkg on {{target}} could not be finished. The reason is in {{target}}{drawer}/finish.log."
Skip end

Lab stuck
; Nothing more is moved or deleted. progress stays, so the next start, or
; the command below, takes the run up again from where things are.
Echo >>@LOG@ "Stopped putting the records back (the reason is above). Nothing more was moved or deleted, and {{target}}{drawer}/progress is kept. Where apkg's records are now:"
List >>@LOG@ @T@ PAT=(.apkg#?|Packages#?) LFORMAT="  {{target}}%n"
List >>@LOG@ @S@ LFORMAT="  {{target}}{drawer}/seed/%n"
Echo >>@LOG@ "To try again: Execute SYS:{drawer}/Finish {{target}}"
Echo "The installation of apkg on {{target}} could not be finished or undone. The reason is in {{target}}{drawer}/finish.log."
Lab end
"""
# apkg's status is its return code, and some refusals (1 to 4) are below
# the Shell's WARN: every apkg step tests $RC itself.
# Gives the copied roots identities of their own, with an apkg that can.
# --if-copied renews only a root whose identity record does not name it, so
# a run taken up after a renewal does not renew again; progress/renewed-*
# do the same for an apkg without it.
IDENTITY_STEP = """@RESET:renew@
If NOT EXISTS @P@/renewed-system
  C:apkg >>@LOG@ root-renew {{target}}{if_copied} --yes
  If $RC GT 0 VAL
    Echo >>@LOG@ "Could not give the system root {{target}} an identity of its own."
    Skip undo
  EndIf
  Echo >@P@/renewed-system "yes"
EndIf
If EXISTS @T@Packages/.apkg
  If NOT EXISTS @P@/renewed-apps
    C:apkg >>@LOG@ root-renew {{target}}Packages{if_copied} --yes
    If $RC GT 0 VAL
      Echo >>@LOG@ "Could not give the applications root {{target}}Packages an identity of its own."
      Skip undo
    EndIf
    Echo >@P@/renewed-apps "yes"
  EndIf
EndIf"""
NO_IDENTITY_STEP = """; ROOT IDENTITY: the apkg this ISO was made with has no command that
; gives a copied root an identity of its own (root-renew), so a system
; installed from it keeps the root_id of the ISO's roots.
Echo >>@LOG@ "Root identity: the boot ISO's is kept (this apkg has no root-renew command)." """
# A system installed from an installed one has its files as they are there:
# InstallAROS copied them, with what the user edited or deleted. So a package
# that does not match on the new disk is a fault of the copy when it matches
# on the system it came from. When neither matches, Compare-Files looks at each
# changed or missing file of the new disk (`changed NAME`, `missing NAME` in
# what apkg says) on both. The same bytes, or a file that is missing on both,
# are the user's changes that came along. Any other, and any it could not
# compare, is named in finish.log, the installation is finished and Report tells
# the user to look. Settings that were edited are no fault (`edited NAME`). The
# list of files, a line for each, is kept in memory; it goes into finish.log,
# on the disk that is being installed, only when something does not match.
VERIFY_PART = """C:apkg >RAM:apkg-check verify {{target}} {part}{strict}{progress}
Set apkgcheck $RC
If NOT $apkgcheck GT 0 VAL
  Echo >>@LOG@ "{part}: every file matches its package."
Else
  Type >>@LOG@ RAM:apkg-check
  If NOT EXISTS @P@/had-from-system
    Echo >>@LOG@ "The system files do not match the package {part} (see the lines above)."
    Skip undo
  EndIf
  Set apkgsame "not compared"
  If NOT "{{target}}" EQ "SYS:"
    Delete >NIL: RAM:apkg-new QUIET
    Copy >NIL: RAM:apkg-check RAM:apkg-new
    Echo >>@LOG@ "The same check of the system this one was installed from:"
    C:apkg >RAM:apkg-check verify SYS: {part}{strict}{progress}
    Set apkgcheck $RC
    Type >>@LOG@ RAM:apkg-check
    If NOT $apkgcheck GT 0 VAL
      Echo >>@LOG@ "The system files do not match the package {part}, but they do on SYS: (see the lines above): they were not copied whole."
      Skip undo
    EndIf
    Set apkgtarget {{target}}
    Set apkgunlike "no"
    Set apkguncompared "no"
    Set apkgcompared "no"
    Delete >NIL: RAM:apkg-unlike QUIET
    Delete >NIL: RAM:apkg-uncompared QUIET
    Execute SYS:{drawer}/Compare-Files
    If "$apkgcompared" EQ "yes"
      Set apkgsame "yes"
    Else
      Set apkguncompared "yes"
      Echo >>RAM:apkg-uncompared "  The list of files could not be read to its end."
    EndIf
    If "$apkguncompared" EQ "yes"
      Set apkgsame "not compared"
      Echo >>@LOG@ "These files of {part} could not be compared with the system this one was installed from:"
      Type >>@LOG@ RAM:apkg-uncompared
      Echo >>@D@/differs "{part}"
    EndIf
    If "$apkgunlike" EQ "yes"
      Set apkgsame "no"
      Echo >>@LOG@ "These files of {part} are not as they are on the system this one was installed from:"
      Type >>@LOG@ RAM:apkg-unlike
      Echo >>@D@/differs "{part}"
    EndIf
  EndIf
  Echo "Some system files are not as the package {part} has them; finish.log names them"
  Echo >>@LOG@ "Files of {part} were changed or deleted on the system this one was installed from."
  If "$apkgsame" EQ "yes"
    Echo >>@LOG@ "The new system has them the same way."
  EndIf
  If "$apkgsame" EQ "not compared"
    Echo >>@LOG@ "Whether the new system has them the same way is not known."
  EndIf
EndIf"""
# Compares the files that apkg names in the report above. The report is data: a
# file's name is never run. It is put into a command only between quotes, and
# only when it has none of the characters that mean something there (" * $ and
# the backquote), nothing apkg could not show (\\xNN), and reads back as it is in
# the report. What cannot be read that way counts as not compared, and so does
# everything when the list breaks off or C:Sha256Sum does not work.
#
# The Shell has no command for the next line of a file, so the lines are numbered
# (Search) and looked up by number. The script has no .KEY: AROS's Shell no
# longer replaces the keys of a script after it executed another with keys. It
# takes $apkgtarget and answers in $apkgcompared, $apkgunlike and $apkguncompared.
COMPARE_FILES = """; {name} {version}: used by Finish. Looks at every file that RAM:apkg-new (from
; apkg verify) calls missing or changed, on the new system ($apkgtarget) and on
; the one it was installed from. Names in RAM:apkg-unlike those that are not the
; same, and in RAM:apkg-uncompared those it could not compare.
FailAt 21
; The test for unsafe characters has to find one.
Echo >RAM:apkg-row "**"
C:Search >NIL: RAM:apkg-row "@UNSAFE@" PATTERN CASE QUIET
If NOT $RC EQ 0 VAL
  Skip end
EndIf
; And Sha256Sum has to give the sum of that file.
@SUM-ROW@
If NOT "$apkgthere" EQ "@KNOWN@"
  Skip end
EndIf
Echo >RAM:apkg-faults "pass missing"
C:Search >>RAM:apkg-faults RAM:apkg-new "missing " NONUM
Echo >>RAM:apkg-faults "pass changed"
C:Search >>RAM:apkg-faults RAM:apkg-new "changed " NONUM
Echo >>RAM:apkg-faults "pass end"
Delete >NIL: RAM:apkg-rows QUIET
C:Search >RAM:apkg-rows RAM:apkg-faults " "
Set apkgpass "none"
Set apkgtotals ""
Set apkgat 0
Lab row
Set apkgwas $apkgat
Eval >RAM:apkg-at $apkgat + 1
Set >NIL: apkgat <RAM:apkg-at ?
If $apkgat EQ $apkgwas VAL
  Skip end
EndIf
If $apkgat GT 999 VAL
  Skip end
EndIf
Set apkgpad "   "
If NOT $apkgat GT 99 VAL
  Set apkgpad "    "
EndIf
If NOT $apkgat GT 9 VAL
  Set apkgpad "     "
EndIf
Delete >NIL: RAM:apkg-row QUIET
C:Search >RAM:apkg-row RAM:apkg-rows "${{apkgpad}}$apkgat " NONUM
If WARN
  Skip end
EndIf
; Unsafe characters: Search returns 5 when there are none.
C:Search >NIL: RAM:apkg-row "@UNSAFE@" PATTERN CASE QUIET
If NOT $RC EQ 5 VAL
  Skip odd
EndIf
; apkg writes a byte that cannot be shown as \\xNN, so this is not the name.
C:Search >NIL: RAM:apkg-row "\\" QUIET
If NOT $RC EQ 5 VAL
  Skip odd
EndIf
Set apkgrow ""
Set apkgkind ""
Set apkgname ""
Set >NIL: apkgrow <RAM:apkg-row ?
Cut >RAM:apkg-word "$apkgrow" WORD 2-2
Set >NIL: apkgkind <RAM:apkg-word ?
Cut >RAM:apkg-word "$apkgrow" WORD 3-
Set >NIL: apkgname <RAM:apkg-word ?
Echo >RAM:apkg-back "${{apkgpad}}$apkgat $apkgkind $apkgname"
@SUM-ROW@
@SUM-BACK@
If NOT "$apkgthere" EQ "$apkghere"
  Skip odd
EndIf
If "$apkgkind" EQ "pass"
  ; A truncated verify report can still contain both totals.
  If NOT "$apkgpass" EQ "none"
    If NOT "$apkgcount" EQ "$apkgexpected"
      Skip end
    EndIf
  EndIf
  If "$apkgname" EQ "end"
    ; Both lists begin with their number, so both were there.
    If "$apkgtotals" EQ "missing changed"
      Set apkgcompared "yes"
    EndIf
    Skip end
  EndIf
  Set apkgpass "$apkgname"
  Set apkgexpected "absent"
  Set apkgcount 0
  Set apkgtotal "yes"
  Skip row BACK
EndIf
; Another line that has the word somewhere in it.
If NOT "$apkgkind" EQ "$apkgpass"
  Skip row BACK
EndIf
; The first line of each kind is their number.
If "$apkgtotal" EQ "yes"
  Set apkgtotal "no"
  Set apkgexpected "$apkgname"
  If "$apkgpass" EQ "missing"
    Set apkgtotals "missing"
  Else
    Set apkgtotals "$apkgtotals changed"
  EndIf
  Skip row BACK
EndIf
; What apkg adds to the name of a file of settings, unless it is the name.
Cut >RAM:apkg-word "$apkgname" WORD 1-1 SEPARATOR " [configuration]"
Set apkgfile ""
Set >NIL: apkgfile <RAM:apkg-word ?
If NOT "$apkgfile" EQ "$apkgname"
  If NOT "$apkgfile [configuration]" EQ "$apkgname"
    Skip odd
  EndIf
  If EXISTS "SYS:$apkgname"
    Skip odd
  EndIf
  If EXISTS "${{apkgtarget}}$apkgname"
    Skip odd
  EndIf
EndIf
If "$apkgfile" EQ ""
  Skip odd
EndIf
If "$apkgkind" EQ "missing"
  If EXISTS "SYS:$apkgfile"
    Set apkgunlike "yes"
    Echo >>RAM:apkg-unlike "  $apkgfile is missing"
  EndIf
  Skip counted
EndIf
@SUM-THERE@
@SUM-HERE@
If "$apkgthere" EQ "not read"
  Skip odd
EndIf
If "$apkghere" EQ "not read either"
  Skip odd
EndIf
If NOT "$apkgthere" EQ "$apkghere"
  Set apkgunlike "yes"
  Echo >>RAM:apkg-unlike "  $apkgfile has other contents"
EndIf
Skip counted
Lab odd
Set apkguncompared "yes"
Type >>RAM:apkg-uncompared RAM:apkg-row
Lab counted
Set apkgprev "$apkgcount"
Eval >RAM:apkg-at $apkgcount + 1
Set >NIL: apkgcount <RAM:apkg-at ?
If "$apkgcount" EQ "$apkgprev"
  Skip end
EndIf
Skip row BACK
Lab end
"""
# Anything but printable ASCII without " * $ and the backquote.
UNSAFE = '[~ -!#%-)+-_a-~]'
# For a command that is not there AROS's Shell sets $RC to 0 and writes its message
# into the file of `>`: the same "sum" for every file. Hence the known sum above.
SUM = """Set {var} "{none}"
Delete >NIL: RAM:apkg-sum QUIET
C:Sha256Sum >RAM:apkg-sum {file} QUIET
If NOT WARN
  If EXISTS RAM:apkg-sum
    Set >NIL: {var} <RAM:apkg-sum ?
  EndIf
EndIf"""
for _mark, _var, _none, _file in (('ROW', 'apkgthere', 'not read', 'RAM:apkg-row'), ('BACK', 'apkghere', 'not read either', 'RAM:apkg-back'),
                                  ('THERE', 'apkgthere', 'not read', '"${{apkgtarget}}$apkgfile"'),
                                  ('HERE', 'apkghere', 'not read either', '"SYS:$apkgfile"')):
    COMPARE_FILES = COMPARE_FILES.replace(f'@SUM-{_mark}@', SUM.replace('{var}', _var).replace('{none}', _none).replace('{file}', _file))
COMPARE_FILES = COMPARE_FILES.replace('@UNSAFE@', UNSAFE).replace('@KNOWN@', hashlib.sha256(b'*\n').hexdigest())
# From the boot medium the whole system is checked by one run of apkg, which
# reads its records once. Only when that finds something is each package looked
# at on its own. apkg finds nothing wrong with records that are missing or list
# fewer packages, so the run counts only when it checked as many as there must be
# (ALL_CHECKED). A system installed from a used one is always checked by
# package: its user may have changed files, and that is no fault.
ALL_CHECKED = """  If NOT $apkgcheck GT 0 VAL
    Search >NIL: RAM:apkg-check "verified={count} failed=0 packages={count}" QUIET
    If WARN
      Set apkgcheck 1
    EndIf
  EndIf"""
VERIFY_SYSTEM = """Set apkgcheck 1
If NOT EXISTS @P@/had-from-system
  C:apkg >RAM:apkg-check verify {{target}} --all{strict}{progress}
  Set apkgcheck $RC
{all_checked}
  If NOT $apkgcheck GT 0 VAL
    Echo >>@LOG@ "The system: every file matches its package."
  EndIf
EndIf
If $apkgcheck GT 0 VAL
{each}
EndIf"""
# Every preinstalled application is verified; one that does not verify
# (InstallAROS left out its protection bits) is repaired from what its
# root keeps, offline, and verified again. Repair replaces only files of
# the package's signed list; configuration a user changed and files of
# their own stay.
VERIFY_APP = """C:apkg >RAM:apkg-check verify {{target}}Packages {app}{strict}{progress}
If $RC GT 0 VAL
  Type >>@LOG@ RAM:apkg-check
  Echo >>@LOG@ "The files of {app} do not match its package (see above). Repairing it."
  @RESET:repair@
  C:apkg >>@LOG@ repair {{target}}Packages {app} --yes{progress}
  If $RC GT 0 VAL
    Echo >>@LOG@ "Could not repair {app} (see above)."
  EndIf
  C:apkg >>@LOG@ verify {{target}}Packages {app}{strict}{progress}
  If $RC GT 0 VAL
    Echo >>@LOG@ "The files of {app} still do not match its package after the repair (see above)."
    Skip undo
  EndIf
Else
  Echo >>@LOG@ "{app}: every file matches its package."
EndIf"""
# Copied from the boot medium with their protection bits (progress/copy-named)
# the applications are as they should be, and one run of apkg reads them all.
# Only when that finds something, or when they are InstallAROS's own copy, is
# each looked at on its own.
VERIFY_APPS = """Set apkgcheck 1
If EXISTS @P@/copy-named
  C:apkg >RAM:apkg-check verify {{target}}Packages --all{strict}{progress}
  Set apkgcheck $RC
{all_checked}
  If NOT $apkgcheck GT 0 VAL
    Echo >>@LOG@ "The applications: every file matches its package."
  EndIf
EndIf
If $apkgcheck GT 0 VAL
{each}
EndIf"""
# What was written reaches the disk before the next step, with an apkg
# that can ask the filesystem for it (apkg flush).
FLUSH_STEP = """C:apkg >NIL: flush {{target}}
If $RC GT 0 VAL
  Echo >>@LOG@ "Could not flush the buffers of {{target}} to disk; continuing."
EndIf"""
NO_FLUSH_STEP = "; (this apkg has no flush command)"
# Before anything is written: a volume's name that two connected disks share
# leads to either of them. apkg says so with status 14 (APKG_CONFLICT) and the
# devices' names. InstallAROS and the first start give a device or SYS:.
ONE_DISK = """C:apkg >NIL: flush {{target}}
If $RC EQ 14 VAL
  Echo "Two connected disks are called {{target}} Give the name of the device instead, for example DH0:. Nothing was changed."
  Skip end
EndIf"""
# A record in progress, written and checked. Before a run has started a
# failed one leaves nothing behind; in a run it is a failed step.
MARK = """Echo >@P@/{mark} "yes"
If NOT EXISTS @P@/{mark}
  Echo >>@LOG@ "{{target}}{drawer}/progress/{mark} could not be written. Check that the disk has free space."
  Skip {on_fail}
EndIf"""
# Testing only: with the variable set to a step's name, Finish stops after
# that step, as if the machine had been reset there.
STOP_VARIABLE = 'apkgfinishstop'
STOP_STEP = """If "${stop}" EQ "{step}"
  Echo >>@LOG@ "Stopped after the step {step} ({stop} is set): as if the machine had been reset."
  Skip end
EndIf"""
# Testing only: with the variable set to a step's name, Finish runs the
# script ENV:{reset}-hook just before that step and goes on; a test makes
# the machine reset from there, in the middle of the step.
RESET_VARIABLE = 'apkgfinishreset'
RESET_STEP = """If "${reset}" EQ "{step}"
  Echo >>@LOG@ "A reset is asked for at the step {step} ({reset} is set)."
  Execute ENV:{reset}-hook
EndIf"""
STOP_STEPS = ('system', 'system-sources', 'packages', 'apps', 'apps-sources', 'identity')
RESET_STEPS = ('system', 'packages', 'copy', 'renew', 'repair', 'finished')


def expand(template):
    """The templates above with their short names filled in; what is left in
    braces is filled by str.format in make_seed."""
    for step in STOP_STEPS:
        template = template.replace(f'@STOP:{step}@', STOP_STEP.replace('{stop}', STOP_VARIABLE).replace('{step}', step))
    for step in RESET_STEPS:
        template = template.replace(f'@RESET:{step}@', RESET_STEP.replace('{reset}', RESET_VARIABLE).replace('{step}', step))
    for mark in ('had-system-sources', 'had-packages', 'had-apps', 'had-apps-sources', 'had-apps-objects',
                 'had-from-system', 'started', 'made-new', 'copy-named'):
        # Before the run has started nothing has moved: a failed record
        # removes progress again. After that, a failed record is undone.
        on_fail = 'abandon' if mark.startswith('had-') or mark == 'started' else 'undo'
        template = template.replace(f'@MARK:{mark}@', MARK.replace('{mark}', mark).replace('{on_fail}', on_fail))
    template = template.replace('@MARK-UNDO:made-old@', MARK.replace('{mark}', 'made-old').replace('{on_fail}', 'stuck'))
    template = template.replace('@FLUSH@', '{flush}')
    for short, full in (('@LOG@', '{{target}}{drawer}/finish.log'), ('@P@', '{{target}}{drawer}/progress'),
                        ('@S@', '{{target}}{drawer}/seed'), ('@D@', '{{target}}{drawer}'), ('@T@', '{{target}}')):
        template = template.replace(short, full)
    return template


FINISH, IDENTITY_STEP, NO_IDENTITY_STEP, VERIFY_PART, VERIFY_SYSTEM, VERIFY_APP, VERIFY_APPS, FLUSH_STEP = map(
    expand, (FINISH, IDENTITY_STEP, NO_IDENTITY_STEP, VERIFY_PART, VERIFY_SYSTEM, VERIFY_APP, VERIFY_APPS, FLUSH_STEP))

# InstallAROS runs PROGDIR:InstallAROS-Post-Install (SYS:Tools) once it has
# copied the system, with $INSTALLEDSYS naming the new system's volume. The
# installation is finished there, before the first start; if that fails,
# the first start tries again.
#
# The distribution's own steps stand between two blocks of ours. The first
# makes the new system one whose installation is not finished yet (installed
# from an installed system it would otherwise carry that one's record of
# being finished), so when an error or a Quit in those steps ends the script,
# the first start of the new system goes on from there.
POST_INSTALL_FIRST = """; {name} {version}: prepares the new system for the package manager apkg.
; What follows up to the last block are the distribution's own steps. An error
; in them does not end this script; if they end it another way, the new system
; finishes its installation at its first start.
FailAt 21
If NOT EXISTS SYS:{drawer}/seed/system
  {in_window} SYS:{drawer}/Prepare-Target $INSTALLEDSYS
EndIf
"""
POST_INSTALL = """
; {name} {version}: finishes the installation of the package manager apkg on
; the new system, before its first start (SYS:{drawer}/Finish), and says so
; when that did not succeed: InstallAROS does not look at this script's result.
FailAt 21
{in_window} SYS:{drawer}/Finish $INSTALLEDSYS
Execute SYS:{drawer}/Report $INSTALLEDSYS
Stack 40960
"""
REPORT = """; {name} {version}: tells the user when the installation on TARGET is not
; finished. Run by InstallAROS's post-install script after Finish.
.KEY target/A
.BRA {{
.KET }}
If NOT EXISTS {{target}}{drawer}/finished
  C:RequestChoice >NIL: "Package manager" "The installation is NOT finished: the applications*Nand the package manager are missing. The reason is in*N{{target}}{drawer}/finish.log.*N*NThe new system tries again at its first start." "OK"
Else
  If EXISTS {{target}}{drawer}/differs
    C:RequestChoice >NIL: "Package manager" "Some system files of the new system differ, or could not be compared.*N{drawer}/finish.log on its disk names them.*N*NTo put them back, start the boot ISO and enter:*NExecute S:apkg-repair-system {{target}}" "OK"
  EndIf
EndIf
"""
# InstallAROS gives the script neither a console nor a window, and with a large
# system Finish copies and checks for minutes. An apkg that can opens a window
# for it, where Finish and apkg --progress say what is being done.
IN_WINDOW = 'C:apkg --system script-window "Finishing the installation"'


def in_window(tree):
    return IN_WINDOW if has_apkg_usage(tree, b'script-window TITLE') else 'Execute'


POST_INSTALL_FILE = 'Tools/InstallAROS-Post-Install'


def own_post_install(script):
    """What the author of a post-install script of their own should know."""
    notes = []
    for number, line in enumerate(script.decode('latin-1').splitlines(), 1):
        command = line.split(';')[0].strip()
        if re.match(r'(?:C:)?Quit\b', command, re.I):
            notes.append(f'line {number}: Quit ends the whole script; the new system then finishes its installation only at '
                         'its first start. Use Skip to a label at the end of your steps')
        if re.search(r'\bCopy\b.*\bSYS:Packages(?![\w])', command, re.I):
            notes.append(f"line {number}: the kit's own step brings SYS:Packages to the new system. A copy made here gets in "
                         'its way; take this line out')
    return notes


# Run by the post-install script before Finish. On the boot ISO the seed is
# here and nothing happens. On a system installed from it (a USB stick made
# with InstallAROS), Finish has used the seed; then the new system's seed is
# made on TARGET from what apkg keeps for this system (apkg root-export):
# the registries, the sources, the trust policies and the files of the
# installed applications by digest, not their drawers, so that files of the
# user's stay here. Finish then sets the applications up again from those
# files, offline, and gives both roots identities of their own.
PREPARE_TARGET = """; {name} {version}: makes the seed of a system that InstallAROS copied
; from this one when this one is itself an installed system (for example a
; USB stick installed from the distribution's ISO), before Finish runs on
; it. This system is not changed. Its history, journals, downloaded
; archives, PkgManager's cache, identities and the files of the user in the
; applications' drawers are not taken along.
.KEY target/A
.BRA {{
.KET }}
FailAt 21
Stack 8388608
If EXISTS SYS:{drawer}/seed/system
  Skip end
EndIf
If "{{target}}" EQ "SYS:"
  Skip end
EndIf
If EXISTS {{target}}.apkg
  Skip end
EndIf
; What InstallAROS copied of this system's own installation (its record of
; being finished, its log, a cut-off run) is not the new system's.
If EXISTS {{target}}{drawer}/finished
  Delete >NIL: {{target}}{drawer}/finished QUIET
EndIf
If EXISTS {{target}}{drawer}/finish.log
  Delete >NIL: {{target}}{drawer}/finish.log QUIET
EndIf
If EXISTS {{target}}{drawer}/progress
  Delete >NIL: {{target}}{drawer}/progress ALL QUIET
EndIf
; A seed this script began earlier and did not make whole is its own.
If EXISTS {{target}}{drawer}/seed/incomplete
  Delete >NIL: {{target}}{drawer}/seed ALL QUIET
EndIf
If NOT EXISTS {{target}}{drawer}/seed
  MakeDir >NIL: {{target}}{drawer}/seed
EndIf
Echo >{{target}}{drawer}/seed/incomplete "made from SYS:, not whole yet"
; The new system finishes the installation at its start if this does not.
If NOT EXISTS {{target}}Prefs/Env-Archive/SYS/Packages
  MakeDir >NIL: {{target}}Prefs/Env-Archive/SYS/Packages
EndIf
Echo >{{target}}Prefs/Env-Archive/SYS/Packages/{variable} "SYS:{drawer}"
Echo >>{{target}}{drawer}/finish.log "Installing {name} {version} from the installed system on SYS: onto {{target}}."
If NOT EXISTS SYS:.apkg/state
  Echo >>{{target}}{drawer}/finish.log "SYS: is not managed by apkg, so its applications cannot be installed from it."
  Skip end
EndIf
If NOT EXISTS SYS:{drawer}/finished
  Echo >>{{target}}{drawer}/finish.log "The installation of apkg on SYS: is not finished, so it cannot be installed from. Finish it first (Execute SYS:{drawer}/Finish SYS:) or install from the ISO."
  Skip end
EndIf
Search >NIL: C:apkg "root-export" QUIET
If WARN
  Echo >>{{target}}{drawer}/finish.log "This system's C:apkg cannot make the records for another disk (it has no root-export). Update the system first, or install from the ISO."
  Skip end
EndIf
Echo "Taking the applications of this system along to {{target}}. With many applications this takes several minutes. Do not switch the computer off."
MakeDir >NIL: {{target}}{drawer}/seed/system {{target}}{drawer}/seed/apps {{target}}{drawer}/seed/Packages
C:apkg >>{{target}}{drawer}/finish.log *>{{target}}{drawer}/export-errors root-export SYS: {{target}}{drawer}/seed/system {{target}}{drawer}/seed/system/state
Set exportrc $RC
Type {{target}}{drawer}/export-errors >>{{target}}{drawer}/finish.log
If $exportrc GT 0 VAL
  Echo >>{{target}}{drawer}/finish.log "The system's records could not be taken from SYS: (see above)."
  Skip end
EndIf
If EXISTS SYS:Packages/.apkg/state
  C:apkg >>{{target}}{drawer}/finish.log *>{{target}}{drawer}/export-errors root-export SYS:Packages {{target}}{drawer}/seed/system {{target}}{drawer}/seed/apps/state
  Set exportrc $RC
  Type {{target}}{drawer}/export-errors >>{{target}}{drawer}/finish.log
  If $exportrc GT 0 VAL
    Echo >>{{target}}{drawer}/finish.log "The applications' records and files could not be taken from SYS:Packages (see above)."
    Skip end
  EndIf
EndIf
; The icons of the applications' drawers, which apkg makes when it installs
; one and does not make again when it repairs one.
If EXISTS SYS:Packages
  Copy >NIL: SYS:Packages/#?.info {{target}}{drawer}/seed/Packages CLONE QUIET
EndIf
Echo >{{target}}{drawer}/seed/from-system "SYS:"
Delete >NIL: {{target}}{drawer}/seed/incomplete QUIET
Lab end
If EXISTS {{target}}{drawer}/export-errors
  Delete >NIL: {{target}}{drawer}/export-errors QUIET
EndIf
UnSet exportrc
"""
PREPARE_TARGET_FILE = 'Prepare-Target'
# What InstallAROS copies of SYS: (workbench/tools/InstallAROS, its core
# stage); Extras and Demos follow its own options. The distribution's other
# drawers and files at the top of SYS: are copied by Finish.
INSTALLAROS_COPIES = {'boot', 'c', 'classes', 'devs', 'fonts', 'l', 'libs', 'locale', 'prefs', 'rexxc', 's',
                      'storage', 'system', 'tools', 'utilities', 'wbstartup', 'aros.boot', 'extras', 'demos',
                      'developer', 'extras.info', 'demos.info', 'developer.info'}


# Files of the ISO medium, not of a system.
MEDIUM_FILES = ['boot.catalog', 'efi.img', '.backdrop', 'disk.info', 'mach_kernel',
                'boot/grub/i386-pc/eltorito.img',   # patched when the ISO is written
                'Developer.info', 'Prefs/Env-Archive/SYS/Packages/Developer']  # only with the SDK
MEDIUM_DRAWERS = ['Developer', 'efi', '.disk', updates.DRAWER]


def on_medium(name):
    """Whether NAME, a path below SYS:, is the boot medium's own and never an
    installed system's, in any spelling: AROS does not tell Disk.info from
    disk.info."""
    folded = file_names.fold(name)
    return folded in {file_names.fold(f) for f in MEDIUM_FILES} \
        or folded.split(b'/')[0] in {file_names.fold(d) for d in MEDIUM_DRAWERS}


def name_medium_files(overlay):
    """Gives the overlay's files for the boot medium the spelling the snapshot
    has, so that they replace its files. Returns their names."""
    tops = {file_names.fold(n): n for n in MEDIUM_FILES + MEDIUM_DRAWERS if '/' not in n}
    found = []
    for top in sorted(overlay.iterdir()):
        name = tops.get(file_names.fold(top.name))
        if name is None or name.lower() in INSTALLAROS_COPIES:
            continue
        if name != top.name:
            top.rename(overlay / name)
        found.append(name)
    return found


def script_unsafe(name):
    """Whether Finish would have to copy NAME and cannot name it."""
    return name.split('/')[0].lower() not in INSTALLAROS_COPIES and any(ch in name for ch in '{}"*`')


def overlay_extras(overlay):
    """The overlay's files and drawers at the top of SYS: that InstallAROS
    does not copy, as paths below SYS: (drawers end in /). What belongs to the
    boot medium, such as its disk icon, stays there."""
    found = []
    for top in sorted(overlay.iterdir(), key=lambda p: p.name.lower()):
        if top.name.lower() in INSTALLAROS_COPIES or on_medium(top.name):
            continue
        items = [top] + (sorted(top.rglob('*'), key=os.fsencode) if top.is_dir() else [])
        for item in items:
            rel = item.relative_to(overlay).as_posix()
            found.append(rel + '/' if item.is_dir() else rel)
    return found


# The overlay's files in SYS:Packages, as the distribution has them. A user
# changes the ones in Packages; a system installed from an installed one (a
# USB stick) begins with these. Part of aros-base, so an update renews them.
DEFAULTS = 'System/Defaults'
DEFAULTS_LIMIT = 256 << 10
COPY_EXTRAS = 'S/apkg-copy-extras'


def overlay_packages(overlay, wanted=()):
    """The overlay's files in SYS:Packages, as paths below SYS:. Refuses names
    that would miss their application or meet apkg's own records."""
    others = [p.name for p in overlay.iterdir() if p.name != 'Packages' and file_names.fold(p.name) == b'packages']
    if others:
        file_names.stop("the overlay's drawer for SYS:Packages has another spelling:", [(others[0], 'call it Packages')])
    top = overlay / 'Packages'
    own = [p.name for p in overlay.iterdir() if p.name.lower().startswith(('packages.apkg-', '.apkg'))]
    own += [f'Packages/{p.name}' for p in top.iterdir() if p.name.lower().startswith('.apkg')] if top.is_dir() else []
    if own:
        file_names.stop("the overlay brings files with the names of apkg's own records:", [(n, 'take it out') for n in own])
    if not top.is_dir():
        return []
    named = {file_names.fold(w): w for w in wanted}
    wrong = [(f'Packages/{p.name}', f'call it Packages/{named[file_names.fold(p.name)]}') for p in sorted(top.iterdir())
             if p.is_dir() and named.get(file_names.fold(p.name), p.name) != p.name]
    if wrong:
        file_names.stop("an application's drawer in SYS:Packages has the name apkg knows it by:", wrong)
    return sorted((p.relative_to(overlay).as_posix() for p in top.rglob('*') if not p.is_dir()), key=os.fsencode)


def keep_defaults(tree, names):
    """Copies of the files a user may change, for systems installed from an
    installed one."""
    for name in names:
        source = tree / name
        if not make_system_channel.is_program(source) and source.stat().st_size <= DEFAULTS_LIMIT:
            copy = tree / DEFAULTS / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copy)


def signed_files(entry):
    """{path below the application's drawer: is it a setting} of one installed
    application."""
    drawer = entry.get('placement', {}).get('drawer')
    found = {}
    for f in entry['descriptor']['body']['files']:
        path = f['path']
        if f['type'] != 'file' or not isinstance(path, str):
            continue
        if drawer:
            if not path.startswith(drawer + '/'):
                continue
            path = path[len(drawer) + 1:]
        found[file_names.fold(path)] = f.get('config') == 'preserve' or path.lower().endswith('.info')
    return found


def check_application_files(apps, names):
    """An application's signed files are its author's: the overlay may bring
    settings and icons in their place, nothing else."""
    signed = {e['descriptor']['body']['name']: signed_files(e) for e in state_of(apps)['body']['installed']}
    wrong = []
    for name in names:
        _, app, *rest = name.split('/', 2)
        if rest and signed.get(app, {}).get(file_names.fold(rest[0]), True) is False:
            wrong.append((name, f'is a file of the package {app}'))
    if wrong:
        file_names.stop('the overlay has files of its own under the names of files an application is made of. Only its '
                        'settings and icons can be the distribution\'s; take these out:', wrong)


COPY_FAILED = ('    Echo >>"{{target}}System/apkg/finish.log" "The distribution\'s {what} SYS:{rel} could not be copied to '
               '{{target}}{rel}. Check that the disk has free space."')


def copy_lines(rel, what, options, on_fail, source=None):
    return ([f'  Echo "Copying {rel}"'] if ' ALL ' in f' {options} ' else []) + [f'  Copy "SYS:{source or rel}" "{{target}}{rel}" {options}', '  If WARN', COPY_FAILED.format(what=what, rel=rel),
            f'    Skip {on_fail}', '  EndIf']


def write_copy_extras(tree, extras):
    """The script that brings the distribution's own files from an installed
    system to another disk, file by file: what the user added there stays."""
    if not extras:
        return
    script = ['; Copies the distribution\'s own drawers and files at the top of SYS:, and its',
              '; files in SYS:Packages as it made them, to TARGET (run by',
              '; SYS:System/apkg/Finish).', '.KEY target/A', '.BRA {', '.KET }', 'FailAt 21']
    for rel in extras:
        given = f'{DEFAULTS}/{rel}'
        source = given if rel.startswith('Packages/') and (tree / given).exists() else rel
        # What the user deleted there is not there to be copied.
        script += [f'If EXISTS "SYS:{source.rstrip("/")}"']
        script += ([f'  If NOT EXISTS "{{target}}{rel[:-1]}"', f'    MakeDir >NIL: "{{target}}{rel[:-1]}"', '  EndIf']
                   if rel.endswith('/') else copy_lines(rel, 'file', 'CLONE QUIET', 'end', source))
        script += ['EndIf']
    script += ['Echo >"{target}System/apkg/progress/extras-copied" "yes"', 'Lab end', '']
    (tree / COPY_EXTRAS).parent.mkdir(exist_ok=True)
    (tree / COPY_EXTRAS).write_bytes(os.fsencode('\n'.join(script)))


def extras_step(tree, extras, emptied=()):
    """Finish's step for the drawers and files InstallAROS does not copy (a
    value put into the template as it is: {target} is the script's own key).
    From the boot medium whole drawers are copied: all that is there is the
    distribution's. From an installed system the files are copied one by one,
    from the list in SYS:S/apkg-copy-extras. EMPTIED: drawers that are only
    there for InstallAROS (iso_remove.py)."""
    lines = ['; The distribution\'s own drawers and files at the top of SYS:, which',
             '; InstallAROS does not copy. An installed system has files of the',
             '; user\'s there too, which are not taken along.',
             'If NOT "{target}" EQ "SYS:"',
             '  If EXISTS "{target}System/apkg/progress/had-from-system"',
             f'    If EXISTS SYS:{COPY_EXTRAS}',
             f'      Execute SYS:{COPY_EXTRAS} {{target}}',
             '      If NOT EXISTS "{target}System/apkg/progress/extras-copied"',
             '        Skip undo',
             '      EndIf',
             '    EndIf']
    # With applications SYS:Packages comes whole from the seed.
    seeded = (tree / 'Packages/.apkg').exists()
    tops = [rel for rel in extras if '/' not in rel.rstrip('/') and not (seeded and rel == 'Packages/')]
    if tops:
        lines += ['  Else']
    for rel in tops:
        lines += ['  ' + line for line in (copy_lines(rel[:-1], 'drawer', 'ALL CLONE QUIET', 'undo') if rel.endswith('/')
                                           else copy_lines(rel, 'file', 'CLONE QUIET', 'undo'))]
    lines += ['  EndIf', 'EndIf']
    # InstallAROS leaves these out when the user says so there. They are the
    # system's files here: without them it would not match its packages.
    for name in sorted(p.name for p in tree.iterdir() if p.name not in emptied
                       and p.name.lower() in ('extras', 'demos', 'extras.info', 'demos.info')):
        whole = (tree / name).is_dir()
        lines += [f'If NOT EXISTS "{{target}}{name}"', f'  If EXISTS "SYS:{name}"']
        if whole and not any((tree / name).iterdir()):
            lines += [f'    MakeDir >NIL: "{{target}}{name}"']
        else:
            lines += ['  ' + line for line in copy_lines(name, 'drawer' if whole else 'file',
                                                         'ALL CLONE QUIET' if whole else 'CLONE QUIET', 'undo')]
        lines += ['  EndIf', 'EndIf']
    return '\n'.join(lines)


# The same from the boot ISO by hand, for another installer; not needed
# after InstallAROS.
FINISH_INSTALL = """; Finishes an installation made with InstallAROS from this boot ISO before
; its first start. Not needed: the installed system finishes it itself when
; it starts. Run from the boot ISO:
;
;   Execute S:apkg-finish-install DH0:
.KEY target/A
.BRA {
.KET }
Execute SYS:System/apkg/Finish {target}
Stack 40960
"""


def listed_sources(c, repo, catalogue):
    """The repositories an installed system lists: name, channel and the
    address it keeps."""
    found = [{'name': repo['name'], 'channel': repo['channel'], 'endpoint': repo['endpoint']}] if repo else []
    found += [{k: s[k] for k in ('name', 'channel', 'endpoint')} for s in c.get('sources', [])]
    if catalogue and not any(s['name'] == catalogue['name'] for s in found):
        found.append({k: catalogue[k] for k in ('name', 'channel', 'endpoint')})
    return found


def write_system_commands(tree, c, channel_id, parts, separate, sources):
    """The commands that bring a release to an installed system (updates.py),
    and the program with windows for the same."""
    files = updates.commands(c['name'], channel_id, c.get('system_source'), parts, separate, progress_option(tree))
    files[updates.CHANGES] = updates.changes(c['name'], sources, c.get('withdrawn_sources', []),
                                             bool(sources or c.get('packages') or c.get('withdrawn_sources')),
                                             c.get('system_source'), channel_id)
    icon = tree / f'{iso_remove.INSTALLER}.info'
    icon = iso_remove.project_icon(icon.read_bytes(), 'C:IconX', ['WINDOW=CON:40/40/640/320/System update/AUTO/CLOSE', 'STACK=65536']) \
        if icon.is_file() else None
    files.update(updates.window(c['name'], c.get('system_source')))
    for name, text in files.items():
        (tree / name).parent.mkdir(exist_ok=True)
        (tree / name).write_text(text)
    if icon:
        (tree / f'{updates.WINDOW}.info').write_bytes(icon)


# Disk space a build takes beside the overlay's staged copy.
ROOM_FACTOR, ROOM_BASE = 6, 2 << 30


def say(text):
    print(f'== {text}', flush=True)


def run(*cmd, quiet=False):
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f'{Path(str(cmd[0])).name} {cmd[1] if len(cmd) > 1 else ""} failed '
                 f'(exit {done.returncode}):\n{done.stdout}{done.stderr}')
    if not quiet and done.stdout.strip():
        print(done.stdout.strip())
    return done.stdout


def fetch(url, tries=4):
    """A small file over HTTPS; a server's passing error (5xx, a timeout)
    is tried again a few times before the build gives up. GitHub's API
    limits anonymous calls per address; GH_TOKEN, when set, lifts that."""
    # A named client: apkg.cc (behind Cloudflare) refuses Python's default
    # User-Agent with 403.
    req = urllib.request.Request(url, headers={'User-Agent': 'aros-distribution-kit'})
    if url.startswith('https://api.github.com/') and os.environ.get('GH_TOKEN'):
        req.add_header('Authorization', f"Bearer {os.environ['GH_TOKEN']}")
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            passing = not isinstance(e, urllib.error.HTTPError) or e.code >= 500
            if not passing or attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))


def resolve_snapshot(name, cache):
    """The exact snapshot behind `snapshot` of the configuration: a nightly's
    tag (snapshot-YYYYMMDD-abcdef12) or a reference snapshot's name
    (YYYY.MM), looked up in the index of reference snapshots. A reference
    snapshot's files are taken from its own release, which keeps copies of
    the nightly's files however long the nightly stays."""
    cache.mkdir(parents=True, exist_ok=True)
    if re.fullmatch(r'[0-9]{4}\.[0-9]{2}', name):
        index = json.loads(fetch(REFERENCES))
        ref = next((r for r in index.get('references', []) if r.get('name') == name), None)
        target = (ref or {}).get('targets', {}).get(PLATFORM)
        if not target:
            known = ', '.join(r.get('name', '?') for r in index.get('references', [])) or 'none'
            sys.exit(f'no reference snapshot {name} for {PLATFORM} (known: {known}; index {REFERENCES})')
        found = {'requested': name, 'reference': name, 'release': target['release'],
                 'snapshot': target['snapshot'], 'commit': target['commit'], 'iso': target['iso']}
        # The index (kept in git) names the SHA-256 of the release's
        # reference.json, which names the SHA-256 of every file: a file
        # replaced in the release afterwards is refused.
        record_bytes = fetch(f"{RELEASES}/{target['release']}/reference.json")
        if hashlib.sha256(record_bytes).hexdigest() != target.get('reference_json_sha256'):
            sys.exit(f"{target['release']}/reference.json is not the one the index of reference snapshots names")
        record = json.loads(record_bytes)
        if (record.get('snapshot'), record.get('commit')) != (target['snapshot'], target['commit']):
            sys.exit(f"{target['release']}/reference.json names another snapshot than the index")
        found['sha256'] = record['files'][target['iso']]
    else:
        # A revision of a snapshot (the same AROS commit, a newer build of
        # the snapshot's own part) carries -rN; the first build has none.
        m = re.fullmatch(r'snapshot-([0-9]{8})-([0-9a-f]{8})(-r([2-9]|[1-9][0-9]+))?', name)
        if not m:
            sys.exit(f'snapshot must be a reference snapshot (YYYY.MM) or a nightly '
                     f'(snapshot-YYYYMMDD-abcdef12, or snapshot-YYYYMMDD-abcdef12-rN for a revision), not {name}')
        parts = ['snapshot', m.group(1), m.group(2)]
        stem = f'aros-pc-x86_64-{m.group(1)}-{m.group(2)}{m.group(3) or ""}'
        found = {'requested': name, 'reference': None, 'release': name, 'snapshot': name,
                 'commit': None, 'iso': f'{stem}.iso'}
        manifest = cache / f'{name}-manifest.json'
        if not manifest.exists():
            try:
                manifest.write_bytes(fetch(f'{RELEASES}/{name}/{stem}-manifest.json'))
            except urllib.error.HTTPError:
                manifest = None
        if manifest:
            found['commit'] = json.loads(manifest.read_text())['sources']['commit']
        else:
            # Releases before 20261212 have no manifest: the full commit of
            # the short one in the tag, from AROS's repository.
            try:
                found['commit'] = json.loads(fetch(f'{AROS_COMMITS}/{parts[2]}'))['sha']
            except (urllib.error.URLError, ValueError, KeyError):
                pass
    return found


def fetch_iso(snap, cache):
    """The snapshot's ISO, downloaded once from its release and checked
    against the release's SHA256SUMS."""
    tag, name = snap['release'], snap['iso']
    cache.mkdir(parents=True, exist_ok=True)
    iso = cache / name
    sums = cache / f'{tag}-SHA256SUMS'
    if not sums.exists():
        sums.write_bytes(fetch(f'{RELEASES}/{tag}/SHA256SUMS'))
    want = next((l.split()[0] for l in sums.read_text().splitlines() if l.endswith(name)), None)
    if snap.get('sha256') and want != snap['sha256']:
        sys.exit(f"{name}: the SHA256SUMS of {tag} differ from the reference snapshot's record")
    if not want:
        sys.exit(f'{name} is not listed in the SHA256SUMS of {tag}')
    if not iso.exists() or sha256(iso) != want:
        say(f'downloading {name}')
        run('curl', '-fL', '--retry', '3', '-o', iso, f'{RELEASES}/{tag}/{name}')
        if sha256(iso) != want:
            sys.exit(f'{name}: SHA-256 does not match the release')
    return iso


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def make_writable(top):
    for root, dirs, files in os.walk(top):
        for n in dirs + files:
            p = os.path.join(root, n)
            if not os.path.islink(p):
                os.chmod(p, os.stat(p).st_mode | stat.S_IWUSR | (stat.S_IXUSR if n in dirs else 0))


LAYOUT_MARKER = 'apkg-layout-2\n'


def layout_home(apkg):
    """Whether this apkg keeps its data in the volume's home (layout 2)."""
    return b'apkg-layout-2' in Path(apkg).read_bytes()


def home_roots(tree):
    """{root_id: drawer} of the roots whose data is in TREE/.apkg, and the
    root_id of the system root (TREE) and of the applications (Packages)."""
    roots = tree / '.apkg/roots'
    ids = {}
    for name, state in (('system', tree / '.apkg/state'), ('apps', tree / 'Packages/.apkg/state')):
        if state.is_file():
            ids[name] = json.loads(state.read_text())['body']['root_id']
    return ({d.name: d for d in roots.iterdir() if d.is_dir()} if roots.is_dir() else {}), ids


def strip_home(tree):
    drawers, ids = home_roots(tree)
    for root_id, d in drawers.items():
        keep = {'root', 'sources', 'identity', 'history'}
        if root_id == ids.get('apps'):
            keep.add('objects')
        for item in d.iterdir():
            if item.name not in keep:
                remove(item)
        for item in (d / 'history').iterdir() if (d / 'history').is_dir() else []:
            remove(item)


def remove(path):
    if path.is_dir() and not path.is_symlink():
        make_writable(path)
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def inventory(top):
    """Every file under top by relative name, with its SHA-256."""
    found = {}
    for root, _, files in os.walk(top):
        for n in files:
            f = Path(root) / n
            if not f.is_symlink():
                found[str(f.relative_to(top))] = sha256(f)
    return found


def merge_policy(policies):
    """One policy from several: their authorities and channels, each id once
    (the first one wins), in id order as apkg requires."""
    merged = json.loads(json.dumps(policies[0]))
    for policy in policies[1:]:
        for kind in ('authorities', 'channels'):
            have = {e['id'] for e in merged['body'][kind]}
            merged['body'][kind] += [e for e in policy['body'].get(kind, []) if e['id'] not in have]
    for kind in ('authorities', 'channels'):
        merged['body'][kind].sort(key=lambda e: e['id'])
    return json.dumps(merged, sort_keys=True, separators=(',', ':'))


def public_key(apkg, key):
    return json.loads(run(apkg, 'key-public', key, quiet=True))['public_key']


# What a snapshot's (or a distribution's) apkg setup adds to the plain
# system files: apkg's records beside SYS:, the applications root, the
# seed with its first-start scripts and the variable that starts them, and
# the system commands. Left out when an image is made from such an ISO;
# the build makes its own.
INTEGRATION_TOP = ['.apkg', '.apkg-sources', 'Packages', 'Packages.apkg-sources', 'Packages.apkg-objects',
                   SETUP_DRAWER, f'Prefs/Env-Archive/SYS/Packages/{SETUP_VARIABLE}',
                   'S/Release', 'S/SystemPolicy', 'S/apkg-finish-install', updates.DRAWER, *updates.FILES]
POST_INSTALL_BLOCKS = [re.compile(r) for r in (
    # Kit 1.1.0-rc5 on: one block before the distribution's own steps, one after.
    r'\A; [^\n]*: prepares the new system for the package manager apkg\.\n(?:; [^\n]*\n)+FailAt 21\n'
    r'If NOT EXISTS SYS:[^\n]*/seed/system\n'
    r'  (?:Execute|C:apkg --system script-window "[^"\n]*") SYS:[^\n]*/Prepare-Target \$INSTALLEDSYS\nEndIf\n',
    r'\n; [^\n]*: finishes the installation of the package manager apkg on\n(?:; [^\n]*\n)+FailAt 21\n'
    r'(?:Execute|C:apkg --system script-window "[^"\n]*") SYS:[^\n]*/Finish \$INSTALLEDSYS\n'
    r'Execute SYS:[^\n]*/Report \$INSTALLEDSYS\nStack 40960\n',
    # Before: one block after them.
    r'\n; [^\n]*: finishes the installation of the package manager apkg on\n'
                                r'; the new system, before its first start \(SYS:[^\n]*/Finish\)\.(?: Installed\n'
                                r'; from an installed system, Prepare-Target first makes the new system\'s seed\.)?\n'
                                r'(?:Execute SYS:[^\n]*/Prepare-Target \$INSTALLEDSYS\n)?'
                                r'(?:Execute|C:apkg --system script-window "[^"\n]*") '
                                r'SYS:[^\n]*/Finish \$INSTALLEDSYS\nStack 40960\n')]


def strip_integration(tree):
    """Brings an image with apkg set up back to its plain system files (see
    INTEGRATION_TOP); returns what was left out. A plain snapshot loses
    nothing."""
    marker = tree / SETUP_DRAWER / 'format'
    if marker.is_file():
        found = marker.read_text(errors='replace').strip()
        if not found.isdigit() or int(found) > SETUP_FORMAT:
            sys.exit(NEWER_SETUP)
    gone = []
    for name in INTEGRATION_TOP + [p.name for p in tree.glob('.apkg-*')] + \
            [p.name for p in tree.glob('Packages.apkg-*')]:
        p = tree / name
        if p.exists() or p.is_symlink():
            remove(p)
            gone.append(name)
    post = tree / POST_INSTALL_FILE
    if post.exists():
        text = post.read_bytes().decode('latin-1')     # keeps every byte
        plain = text
        for block in POST_INSTALL_BLOCKS:
            plain = block.sub('', plain)
        if plain != text:
            if plain.strip():
                post.write_bytes(plain.encode('latin-1'))
            else:
                post.unlink()
            gone.append(f'{POST_INSTALL_FILE} (the apkg step)')
    # Whatever of an apkg setup is still there is of a kind these scripts
    # do not know: refused rather than carried into another system.
    left = [str(p.relative_to(tree)) for p in tree.rglob('.apkg')]
    left += [f for f in ('S/apkg-update-system', 'S/apkg-repair-system', 'S/SystemPolicy') if (tree / f).exists()]
    left += [str(p.relative_to(tree)) for p in (tree / 'Prefs/Env-Archive/SYS/Packages').glob('apkg-setup*')]
    if post.exists() and 'Finish $INSTALLEDSYS' in post.read_text(errors='replace'):
        left.append(POST_INSTALL_FILE)
    if left:
        sys.exit(NEWER_SETUP + f" (not known here: {', '.join(sorted(set(left))[:5])})")
    return sorted(set(gone))


NEWER_SETUP = ('This ISO already contains an apkg configuration that this version of the scripts '
               'cannot take apart. Use a newer Distribution Kit.')


def address_host(address):
    m = re.match(r'[a-z][a-z0-9+.-]*://([^/:?#]+)', address or '', re.I)
    return m.group(1).lower() if m else ''


def check_address(what, address, test_build=False):
    host = address_host(address)
    if any(host == t or host.endswith('.' + t) or (not host and t in address) for t in TEMPORARY_HOSTS):
        sys.exit(f'{what}: {address} is a temporary address, and temporary addresses are never '
                 'written into an image meant for users')
    if any(host == t or host.endswith('.' + t) for t in SAMPLE_HOSTS) and not test_build:
        sys.exit(f'{what}: {address} is a sample address. Systems installed from your ISO would look there: write your own, or '
                 'take the line out. A distribution without system_source is updated from its boot ISO. (--test-build and '
                 'test_build = true allow it in an image that is never published)')
    if host.endswith('.invalid') and not test_build:
        sys.exit(f'{what}: {address} resolves nowhere (.invalid); give the published address '
                 '(test_build = true allows it in an image that is never published)')


def aros_packages_plan(c):
    """Where AROS Packages is read from while building, the address the
    installed systems keep, and the policy that trusts it."""
    cfg = c.get('aros_packages', {})
    if not cfg.get('enabled', True):
        return None
    pin = cfg.get('pin')
    if pin is not None and not re.fullmatch(r'[0-9a-f]{40}', pin):
        sys.exit("aros_packages.pin is a full commit id (40 hex digits) of the catalogue's channel branch")
    base, ref = AROS_PACKAGES['base'], pin or AROS_PACKAGES['branch']
    system = bool(cfg.get('system_packages', False))
    policy = json.loads(fetch(f"{base}/{ref}/{'policy.json' if system else 'policy-apps.json'}"))
    authorities = {a['id'] for a in policy['body']['authorities']}
    if AROS_PACKAGES['apps_authority'] not in authorities or AROS_PACKAGES['channel'] not in {
            ch['id'] for ch in policy['body']['channels']}:
        sys.exit('AROS Packages: its policy does not name the authority and channel this script knows')
    if system != (AROS_PACKAGES['system_authority'] in authorities):
        sys.exit('AROS Packages: its policy does not match system_packages')
    build_endpoint = f'{base}/{ref}/{TARGET}'
    current = fetch(f'{build_endpoint}/current').decode().strip()
    if cfg.get('snapshot') and current != cfg['snapshot']:
        sys.exit(f"AROS Packages at {ref}: snapshot {current}, not {cfg['snapshot']}")
    address = cfg.get('address') or AROS_PACKAGES_ADDRESS
    if not address.startswith('https://'):
        sys.exit(f'AROS Packages: {address} is not an https:// address')
    check_address('AROS Packages', address, bool(c.get('test_build', False)))
    return {'name': AROS_PACKAGES['name'], 'channel': AROS_PACKAGES['channel'],
            'endpoint': f"{address.rstrip('/')}/{TARGET}", 'build_endpoint': build_endpoint,
            'policy': policy, 'pin': pin, 'snapshot': current, 'system': system}


def build_repository(c, base, apkg, apkg_src, keys, ids):
    """Signs your own packages into your repository. Its authority (no
    system permission) and channel are made once, in the keys drawer."""
    r = c['repository']
    for k in ('name', 'endpoint', 'directory'):
        if k not in r:
            sys.exit(f'repository: "{k}" is missing')
    # its address was checked with the others, in main
    key = keys / 'repository.key'
    if 'repository' not in ids:
        if not key.exists():
            run(apkg, 'keygen', key, quiet=True)
            os.chmod(key, 0o600)
        ids['repository'] = {'authority': secrets.token_hex(16), 'channel': secrets.token_hex(16)}
        (keys / 'identities.json').write_text(json.dumps(ids))
    authority, channel_id = ids['repository']['authority'], ids['repository']['channel']
    directory = (base / r['directory']).resolve()
    built = directory.parent / f'{directory.name}-packages'
    built.mkdir(parents=True, exist_ok=True)
    for drawer in r.get('packages', []):
        d = (base / drawer).resolve()
        manifest = d.parent / f'{d.name}.arospkg.toml'
        if not manifest.is_file():
            sys.exit(f'{drawer}: {manifest.name} is missing beside it')
        m = tomllib.loads(manifest.read_text())
        say(f"signing {m['id']} {m['version']} into your repository")
        pkg = built / f"{m['id']}-{m['version']}-r{m.get('revision', 1)}.pkg"
        pkg.unlink(missing_ok=True)
        run(sys.executable, apkg_src / 'tools/apkg-build', d, '--output', pkg, '--sign', key,
            '--authority', authority, '--runtime', 'native', '--engine', apkg, quiet=True)
        run(sys.executable, apkg_src / 'tools/apkg-channel', pkg, '--directory', directory,
            '--id', channel_id, '--sign', keys / 'channel.key', '--engine', apkg, quiet=True)
    # What `apkg source-add ROOT ADDRESS` and PkgManager's Add read at the
    # repository's address: its name and its channel (apkg 1.0).
    doc = {'name': r['name'], 'channels': {TARGET: {'endpoint': r['endpoint'], 'id': channel_id}}}
    if r.get('publisher'):
        doc['publisher'] = r['publisher']
    (directory / 'channels.json').write_text(json.dumps(doc, indent=1, sort_keys=True) + '\n')
    policy = {'body': {'authorities': [{'id': authority, 'keys': [{'algorithm': 'ed25519',
                                                                   'public_key': public_key(apkg, key)}]}],
                       'channels': [{'id': channel_id, 'keys': [{'algorithm': 'ed25519',
                                                                 'public_key': public_key(apkg, keys / 'channel.key')}]}]},
              'format': 'apkg-json-1', 'requires': [], 'schema': '1', 'type': 'policy'}
    return {'name': r['name'], 'endpoint': r['endpoint'], 'channel': channel_id, 'directory': directory,
            'policy': policy}


def state_of(apkg_root):
    return json.loads((apkg_root / '.apkg/state').read_text())


def installed(apkg_root):
    """{name: (version, revision)} of every package a root lists."""
    return {i['descriptor']['body']['name']: (i['descriptor']['body']['version'],
                                              str(i['descriptor']['body']['revision']))
            for i in state_of(apkg_root)['body']['installed']}


def link_tree(src, dst):
    """A copy of src at dst made of hard links: the ISO keeps their data once."""
    for root, _, files in os.walk(src):
        rel = Path(root).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for n in files:
            os.link(Path(root) / n, dst / rel / n)


def system_policy(apkg, keys):
    """The trust policy of the system channel, as make-system-channel.py
    writes it to keys/policy.json: the author with system permission and
    every channel of the keys, signed with the one channel key."""
    pk = lambda f: json.loads(run(apkg, 'key-public', keys / f, quiet=True))['public_key']
    ids = json.loads((keys / 'identities.json').read_text())
    channels = sorted(ids['channels'].values()) if 'channels' in ids else [ids['channel']]
    channel_key = pk('channel.key')
    return json.dumps({'body': {'authorities': [{'id': ids['authority'], 'permissions': ['system'],
                                                 'keys': [{'algorithm': 'ed25519', 'public_key': pk('author.key')}]}],
                                'channels': [{'id': c, 'keys': [{'algorithm': 'ed25519', 'public_key': channel_key}]}
                                             for c in channels]},
                       'format': 'apkg-json-1', 'requires': [], 'schema': '1', 'type': 'policy'},
                      sort_keys=True, separators=(',', ':'))


def kit_info(apkg_src):
    """The KIT.json of the distribution kit apkg_src belongs to, or None."""
    f = apkg_src.parent / 'KIT.json'
    return json.loads(f.read_text()) if f.is_file() else None


def engine_source(apkg_src):
    """The commit and the repository of the apkg engine: from the kit's
    KIT.json, or from the checkout apkg_src lies in (engine/ of arospkg,
    or an older checkout that is the engine itself)."""
    kit = kit_info(apkg_src)
    if kit:
        return kit.get('apkg_commit') or kit.get('apkg_fusion'), kit.get('apkg_repo') or 'apkg-fusion'
    done = subprocess.run(['git', '-C', str(apkg_src), 'rev-parse', 'HEAD', '--show-prefix'],
                          capture_output=True, text=True)
    lines = done.stdout.split('\n') if done.returncode == 0 else []
    if lines and re.fullmatch(r'[0-9a-f]{40}', lines[0].strip()):
        return lines[0].strip(), 'arospkg' if lines[1].strip() == 'engine/' else 'apkg-fusion'
    return None, None


def engine_identity(apkg, apkg_src):
    """apkg's own version line ("apkg 1.0.0"), and the commit and
    repository of the engine it was built from when they are known."""
    line = run(apkg, '--version', quiet=True).strip().splitlines()[0]
    commit, repo = engine_source(apkg_src)
    return {'version': line, 'commit': commit, 'repo': repo}


def release_identity(c, snap, engine, channel_id):
    """What an installed system says about itself (SYS:S/Release, a file of
    aros-base, so it is replaced by every system update) and what the
    build's summary records: the distribution, the snapshot it is built on,
    the AROS sources, the platform, apkg and the system's update channel.
    The distribution's version is its own; it is neither the snapshot's
    date nor the ABI."""
    return {'distribution': c['name'], 'version': c['version'], 'revision': int(c.get('revision', 1)),
            'built_from': c.get('built_from'),
            'snapshot': snap['snapshot'], 'reference_snapshot': snap['reference'],
            'aros_commit': snap['commit'], 'platform': PLATFORM, 'arch': 'x86_64', 'abi': 'ABIv1',
            'apkg': engine['version'], 'apkg_commit': engine['commit'], 'apkg_repo': engine.get('repo'),
            'system_channel': channel_id, 'system_source': c.get('system_source'),
            'local_updates': c['_local_updates'], 'display_version': c.get('display_version')}


def repo_name(repo):
    """The short name of an engine repository: arospkg for
    https://github.com/tomaszstaniak/arospkg."""
    return (repo or 'apkg').rstrip('/').rsplit('/', 1)[-1].removesuffix('.git')


def update_route(ident):
    """How the next release reaches a system installed from this one."""
    ways = [ident['system_source']] if ident['system_source'] else []
    if ident.get('local_updates') or not ways:
        ways.append(f'the boot ISO of a newer release (start it, then SYS:{updates.WINDOW})')
    if not ident.get('local_updates') and not ident['system_source']:
        ways[0] += ' with a copy of its system channel'
    return ', or '.join(ways)


def release_text(ident):
    rows = [('Distribution', ident['distribution']),
            ('Version', f"{ident.get('display_version') or ident['version']} revision {ident.get('revision', 1)}"),
            *([('Package version', f"{ident['version']}-r{ident.get('revision', 1)}")] if ident.get('display_version') else []),
            ('Base snapshot', ident['snapshot'] or 'not recorded (built from a local ISO)'),
            ('Reference snapshot', ident['reference_snapshot'] or 'none (a nightly)'),
            ('AROS commit', ident['aros_commit'] or 'not recorded'),
            ('Platform', f"{ident['platform']} ({ident['arch']}, {ident['abi']})"),
            ('apkg', ident['apkg'] + (f" ({repo_name(ident.get('apkg_repo'))} commit {ident['apkg_commit']})"
                                      if ident['apkg_commit'] else '')),
            ('System channel', ident['system_channel']),
            ('System updates from', update_route(ident))]
    if ident.get('built_from'):
        rows.append(('Image made by', ident['built_from']))
    return ''.join(f'{k}: {v}\n' for k, v in rows) + \
        'Installed version of the system: C:apkg list SYS: (aros-base)\n'


def check_overlay_size(overlay, names, work, channel, quiet):
    """What the size of the overlay alone says, before anything is
    downloaded or packed."""
    sizes = {n: (overlay / n).stat().st_size for n in names if (overlay / n).is_file()}
    total = sum(sizes.values())
    error, warning = system_parts.check_lists(sizes)
    if not error:
        large = [n for n in sizes if sizes[n] > system_parts.LIMIT]
        if large:
            try:
                system_parts.assign({large[0]: sizes[large[0]]})
            except system_parts.TooLarge as e:
                error = f'overlay: {e}'
    if error:
        sys.exit(error)
    if quiet:
        return
    say(f'the overlay has {len(sizes)} files, {total >> 20} MiB')
    if warning:
        print(f'warning: {warning}')
    # Measured: the finished tree, its packages, apkg's copy of the files, the
    # ISO and its copy in OUT, beside the overlay that is already here; and the
    # copies of the releases the channel has already.
    published = sum(f.stat().st_size for f in channel.rglob('*') if f.is_file()) if channel.is_dir() else 0
    need, free = ROOM_FACTOR * total + 3 * published + ROOM_BASE, shutil.disk_usage(work).free
    if free < need:
        sys.exit(f'{work} has {free >> 20} MiB free, and building this distribution takes about {need >> 20} MiB there. '
                 'Free some space, or name another place: TMPDIR=/path/with/space ./build-distribution.sh ...')


def last_part_version(channel, part):
    entry = channel_parts.newest(channel, TARGET).get(part)
    return int(entry['descriptor']['body']['version']) if entry else 0


def divide_system(tree, channel, present):
    """The files of the system by package ({package: [names]}, aros-base and
    what it needs) and the packages the channel already has as they are now
    ({package: version}). See system_parts.py."""
    left_out = set(present) | make_system_channel.INSTALLER_FILES
    names = [n for n in file_names.walk(tree) if not on_medium(n) and n not in left_out and (tree / n).is_file()]
    sizes = {n: (tree / n).stat().st_size for n in names}
    error, warning = system_parts.check_lists(names)
    if error:
        sys.exit(error)
    if warning:
        print(f'warning: {warning}')
    last = {p: channel_parts.files_of(e) for p, e in channel_parts.newest(channel, TARGET).items()}
    previous = {p: list(files) for p, files in last.items()}
    try:
        parts = system_parts.assign(sizes, previous)
    except system_parts.TooLarge as e:
        sys.exit(str(e))
    for p, files in parts.items():
        if not files:
            # An installed system package cannot be removed, and one without
            # files cannot be made: it keeps a file that says so.
            name = f'System/Parts/{p}'
            (tree / 'System/Parts').mkdir(exist_ok=True)
            (tree / name).write_text(f'The files of the package {p} are now in other packages of the system.\n')
            files.append(name)
            sizes[name] = (tree / name).stat().st_size
    kept = {}
    if len(parts) > 1:
        for p, files in parts.items():
            if p != system_parts.BASE and p in last and {
                    n: (sha256(tree / n), stat.S_IMODE((tree / n).stat().st_mode) & 0o777, make_system_channel.is_configuration(n, tree))
                    for n in files} == last[p]:
                kept[p] = str(last_part_version(channel, p))
        say(f'the system is {sum(sizes.values()) >> 20} MiB; it is divided into {len(parts)} packages')
        for p, files in parts.items():
            print(f'{p}: {len(files)} files, {sum(sizes[n] for n in files) >> 20} MiB'
                  + (' (not changed since the last release)' if p in kept else ''))
        moved = system_parts.moved(parts, previous)
        if moved:
            print(f'{moved} files are in another package than in the last release')
    return parts, kept


def has_apkg_usage(tree, text):
    """Whether the C:apkg this ISO ships names TEXT in its usage: what the
    installed system can do is what its binary can, not the build machine's."""
    binary = tree / 'C/apkg'
    return binary.is_file() and text in binary.read_bytes()


def progress_option(tree):
    """The option that makes the shipped C:apkg say what it is doing during a
    long update, repair or check, if it has one: on the console, also while
    its output goes to a log."""
    return ' --progress' if has_apkg_usage(tree, b'  --progress    ') else ''


def has_strict_verify(tree):
    """Whether the shipped C:apkg has `verify --strict`, which fails on a
    changed or missing file; plain verify reports them with status 0. The
    usage line reads `verify ROOT NAME [--strict]`, and from apkg 1.0 on
    `verify ROOT NAME|--all [--strict]`."""
    binary = tree / 'C/apkg'
    return binary.is_file() and re.search(rb'verify ROOT NAME(\|--all)? \[--strict\]',
                                          binary.read_bytes()) is not None


def has_root_renew(tree):
    """Whether the apkg this ISO ships as C:apkg has `root-renew`, which gives
    a copied root an identity of its own. The installed system runs that
    binary, not the build machine's, so the binary is what is asked."""
    binary = tree / 'C/apkg'
    return binary.is_file() and b'root-renew' in binary.read_bytes()


def install_efi_route(tree):
    """Use one kernel and module set for the installed PC system.

    The ESP and the SFS partition receive different drawers from InstallAROS.
    Pair them with an image marker outside aros-base, which survives updates.
    GRUB's prefix (modules and fonts) stays on the ESP. Never pick another
    disk by its volume name. Keep the original menu on custom layouts.
    """
    cfg = tree / 'efi/BOOT/grub/grub.cfg'
    if not cfg.is_file():
        return
    text = cfg.read_text()
    # A distribution may be built from an already integrated snapshot.
    text = re.sub(r'(?ms)^# BEGIN AROS snapshot root\n.*?^# END AROS snapshot root\n', '', text)
    if 'multiboot2 /boot/pc/bootstrap.xz' not in text or '\nmenuentry ' not in text:
        return
    marker = 'efi-' + secrets.token_hex(12)
    (tree / SETUP_DRAWER / marker).write_text('AROS snapshot boot volume\n')
    route = f"""# BEGIN AROS snapshot root
if [ "$grub_platform" = "efi" ]; then
    insmod regexp
    if regexp --set=1:aros_disk '^(hd[0-9]+),gpt[0-9]+$' "$root"; then
        insmod part_gpt
        insmod part_amiga
        insmod sfs
        set aros_sys="$aros_disk,gpt3,amiga1"
        if [ ! -f "($aros_sys)/System/apkg/{marker}" ]; then
            unset aros_sys
            search --no-floppy --file --set=aros_sys /System/apkg/{marker}
        fi
        if regexp "^$aros_disk," "$aros_sys"; then
            if [ -f "($aros_sys)/System/apkg/{marker}" ]; then
                set root="$aros_sys"
            fi
        fi
        if [ "$root" != "$aros_sys" ]; then
            echo "AROS system partition not found on $aros_disk. Using the EFI boot copy."
            sleep 5
        fi
    fi
fi
# END AROS snapshot root
"""
    cfg.write_text(text.replace('\nmenuentry ', '\n' + route + 'menuentry ', 1))


def make_seed(tree, c, apkg_src, has_apkg_package):
    """SYS:System/apkg: apkg's records as the ISO has them, the scripts that
    move them into place, and the variable that starts them."""
    drawer = tree / SETUP_DRAWER
    if drawer.exists():
        sys.exit(f'{SETUP_DRAWER} is where apkg finishes an installation from; the overlay must not bring it')
    seed = drawer / 'seed'
    link_tree(tree / '.apkg', seed / 'system')
    # The applications' files by digest only in the seed (the boot medium
    # does not repair itself); in the earlier layout they are moved below.
    drawers, ids = home_roots(tree)
    if ids.get('apps') in drawers and (drawers[ids['apps']] / 'objects').exists():
        remove(drawers[ids['apps']] / 'objects')
    if (tree / '.apkg-sources').exists():
        link_tree(tree / '.apkg-sources', seed / 'system-sources')
    if (tree / 'Packages/.apkg').exists():
        (seed / 'Packages').mkdir(parents=True)
        for item in (tree / 'Packages').iterdir():
            if item.name == '.apkg':
                link_tree(item, seed / 'apps')
            elif item.is_dir():
                link_tree(item, seed / 'Packages' / item.name)
            else:
                os.link(item, seed / 'Packages' / item.name)
        if (tree / 'Packages.apkg-sources').exists():
            link_tree(tree / 'Packages.apkg-sources', seed / 'apps-sources')
        if (tree / 'Packages.apkg-objects').exists():
            # Only in the seed: the boot medium does not repair itself.
            shutil.move(tree / 'Packages.apkg-objects', seed / 'apps-objects')
    fill = dict(name=c['name'], version=c['version'], drawer=SETUP_DRAWER, variable=SETUP_VARIABLE,
                stop=STOP_VARIABLE, strict=' --strict' if has_strict_verify(tree) else '', progress=progress_option(tree),
                if_copied=' --if-copied' if has_apkg_usage(tree, b'[--if-copied]') else '')
    has_flush = has_apkg_usage(tree, b'flush PATH')
    fill['flush'] = FLUSH_STEP.format(**fill) if has_flush else NO_FLUSH_STEP
    fill['one_disk'] = ONE_DISK.format(**fill) if has_flush else NO_FLUSH_STEP
    renew = has_root_renew(tree)
    if renew and not fill['strict']:
        # Every apkg with root-renew has verify --strict; without it Finish
        # would take files that do not match their packages for good ones.
        sys.exit('C:apkg has root-renew but its verify --strict was not found; Finish could not tell a damaged file')
    identity = (IDENTITY_STEP if renew else NO_IDENTITY_STEP).format(**fill)
    system = ['aros-base', *c.get('_parts', []), *(['apkg'] if has_apkg_package else [])]
    verify_system = '\n'.join(VERIFY_PART.format(part=part, **fill) for part in system)
    if len(system) > 1:
        verify_system = VERIFY_SYSTEM.format(each=verify_system, all_checked=ALL_CHECKED.format(count=len(system)), **fill)
    apps = sorted(installed(tree / 'Packages')) if (tree / 'Packages/.apkg').exists() else []
    verify_apps = '\n'.join(VERIFY_APP.format(app=app, **fill) for app in apps)
    if verify_apps:
        verify_apps = VERIFY_APPS.format(each=verify_apps, all_checked=ALL_CHECKED.format(count=len(apps)), **fill)
    (drawer / 'S').mkdir(parents=True)
    # The overlay's names go into the script with the bytes they have.
    (drawer / 'Finish').write_bytes(os.fsencode(FINISH.format(
        identity=identity, verify_system=verify_system, verify_apps=verify_apps,
        extras=extras_step(tree, c.get('_overlay_extras', []), c.get('_emptied', [])),
        emptied=iso_remove.leave_out(c.get('_emptied', []), '{target}'), **fill)))
    (drawer / PREPARE_TARGET_FILE).write_text(PREPARE_TARGET.format(**fill))
    (drawer / 'Compare-Files').write_text(COMPARE_FILES.format(**fill))
    (drawer / 'Report').write_text(REPORT.format(**fill))
    (drawer / 'S/Package-Startup').write_text(PACKAGE_STARTUP.format(**fill))
    (drawer / 'Finish-At-Start').write_text(FINISH_AT_START.format(**fill))
    (drawer / 'format').write_text(f'{SETUP_FORMAT}\n')
    env = tree / 'Prefs/Env-Archive/SYS/Packages'
    env.mkdir(parents=True, exist_ok=True)
    (env / SETUP_VARIABLE).write_text(f'SYS:{SETUP_DRAWER}\n')
    install_efi_route(tree)
    return 'renewed at the first start' if renew else "kept from the ISO (this apkg has no root-renew)"


def add_system_update(tree, c, channel, names):
    """The release itself on the boot ISO, for installed systems without a
    network. Returns whether it is there."""
    if not c['_local_updates']:
        return False
    size = updates.local_channel(channel, TARGET, names, tree / updates.DRAWER)
    say(f'this release for installed systems without a network: {size >> 20} MiB in {updates.DRAWER} on the ISO')
    return True


def check_iso(iso, tree):
    """Every file and drawer of the tree is in the ISO under its exact name."""
    done = subprocess.run(['xorriso', '-osirrox', 'on', '-indev', str(iso), '-find', '/'], capture_output=True)
    if done.returncode:
        sys.exit(f'{iso.name} cannot be read back')
    # One quoted path a line; ' inside a name is written '"'"'.
    have = {os.fsdecode(line[2:-1].replace(b"'\"'\"'", b"'")) for line in done.stdout.split(b'\n')
            if line.startswith(b"'/") and line.endswith(b"'")}
    missing = [n for n in file_names.walk(tree) if n not in have]
    if missing:
        file_names.stop(f'{iso.name} does not hold these names as they are:', [(n, 'not found') for n in missing])


def contents(tree):
    """What the image holds, to compare two builds: every file by its
    SHA-256, except apkg's root states, given as JSON without their root_id,
    and the fetch times of kept indexes. Both differ between builds by
    design."""
    files, states = {}, {}
    # apkg 1.0 names a root's data drawer by its root_id (.apkg/roots/<id>);
    # in the comparison the drawer is named by the root it serves instead,
    # the path its binding file holds.
    ids = {}
    for name in inventory(tree):
        m = re.search(r'(^|/)roots/([0-9a-f]{32})/root$', name)
        if m:
            lines = (tree / name).read_text().splitlines()
            ids[m.group(2)] = 'root=' + (lines[1] if len(lines) > 1 else '')
    def named(name):
        return re.sub(r'(^|/)roots/([0-9a-f]{32})/',
                      lambda m: f'{m.group(1)}roots/<{ids.get(m.group(2), m.group(2))}>/', name)
    for name, digest in inventory(tree).items():
        p = Path(name)
        if p.name == 'state' and p.parent.name in ('.apkg', 'system', 'apps'):
            s = json.loads((tree / name).read_text())
            s['body'].pop('root_id', None)
            states[named(name)] = s
        elif p.suffix == '.at' and (p.parent.name.endswith('-sources') or p.parent.name == 'sources'):
            continue
        else:
            files[named(name)] = digest
    return {'files': files, 'states': states}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('config', type=Path)
    ap.add_argument('output', type=Path)
    ap.add_argument('--work', type=Path, help='working drawer (default: beside the output)')
    ap.add_argument('--repository-only', action='store_true',
                    help='only sign your packages into your repository, to publish it before the ISO')
    ap.add_argument('--local-repository', action='store_true',
                    help='list your repository by its local drawer instead of its address (test builds)')
    ap.add_argument('--retire-old-releases', action='store_true',
                    help='when the list of the system channel is full, remove its oldest releases (at least two stay)')
    ap.add_argument('--without-post-install', action='store_true',
                    help="leave InstallAROS's post-install script as the snapshot has it (tests: the "
                         'installed system then finishes apkg at its first start)')
    a = ap.parse_args()
    base = a.config.resolve().parent
    c = tomllib.loads(a.config.read_text())
    path = lambda key: (base / c[key]).resolve() if key in c else None
    work = (a.work or a.output.resolve().parent / f'{a.output.stem}-work').resolve()
    out = a.output.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    keys, channel, apkg_src = path('keys'), path('channel'), path('apkg')
    for key in ('name', 'version', 'keys', 'channel', 'apkg'):
        if key not in c:
            sys.exit(f'{a.config}: "{key}" is missing')
    if not (keys / 'identities.json').exists():
        sys.exit(f'{keys}: no keys; make them with scripts/make-channel-keys.sh <apkg> {keys} {PLATFORM}')
    ids = json.loads((keys / 'identities.json').read_text())
    channel_id = ids.get('channels', {}).get(PLATFORM)
    if not channel_id:
        sys.exit(f'{keys}/identities.json has no channel for {PLATFORM}')
    # A test build (never published) may name an address that resolves nowhere.
    test_build = bool(c.get('test_build', False)) or a.local_repository
    for s in c.get('sources', []):
        check_address(f"source {s.get('name')}", s.get('endpoint', ''), test_build)
    if 'system_source' in c:
        check_address('system_source', c['system_source'], test_build)
    if 'repository' in c:
        check_address('[repository] endpoint', c['repository'].get('endpoint', ''), test_build)
    problem = updates.version_problem(c['version'], c.get('revision', 1))
    if not problem and updates.quoted('display_version', c.get('display_version', 'x')) is None:
        problem = 'display_version: a name such as "2.0 RC1", without quotes, *, `, $, < or >'
    problem = problem or updates.release_problem(channel_parts.newest(channel, TARGET).get(system_parts.BASE), c['version'],
                                                 c.get('revision', 1))
    if problem:
        sys.exit(problem)
    # The boot ISO brings its own release for systems installed earlier:
    # always when the network does not, and with an address when asked to.
    c['_local_updates'] = c.get('local_updates', None if 'system_source' not in c else False)
    if c['_local_updates'] not in (True, False, None):
        sys.exit('local_updates is true or false')
    if c['_local_updates'] is False and 'system_source' not in c and 'local_updates' in c:
        print('warning: with local_updates = false and no system_source, installed systems get a new release only from a copy '
              'of the channel drawer (S:apkg-update-system DH0: CHANNEL=drawer)')
    for s in c.get('withdrawn_sources', []):
        if not re.fullmatch(r'[0-9a-f]{32}', s.get('channel', '')) or not s.get('name'):
            sys.exit('[[withdrawn_sources]] needs the name and the channel (32 hex digits) the repository had')
    for s in [c.get('repository', {})] + c.get('sources', []) + c.get('withdrawn_sources', []):
        for k in ('name', 'endpoint'):
            if k in s and updates.quoted(k, s[k]) is None:
                sys.exit(f'the {k} of a repository goes into scripts and cannot hold quotes, *, `, $, <, >, braces: {s[k]}')
    wanted = []
    for spec in c.get('packages', {}).get('install', []):
        name, _, version = spec.partition('=')
        if name in NOT_INSTALLABLE:
            sys.exit(f'{name} is not installed into a distribution: {NOT_INSTALLABLE[name]}')
        wanted.append((name, version))

    # Printing a name never fails for its bytes, whatever the terminal is.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors='backslashreplace')
    say('building the host apkg')
    commit, _ = engine_source(apkg_src)
    run('make', '-s', '-C', apkg_src, 'build/apkg', *([f'COMMIT={commit[:7]}'] if commit else []), quiet=True)
    apkg = apkg_src / 'build/apkg'

    listed = iso_remove.find_list(base)
    to_remove = iso_remove.read_list(listed, c.get('overlay_charset')) if listed else []
    # The overlay is looked at before anything is downloaded or published,
    # by the same engine that packs it at the end.
    overlay, overlay_names = None, []
    if 'overlay' in c:
        if not path('overlay').is_dir():
            sys.exit(f"overlay: {c['overlay']} is not a drawer")
        say('checking the names in the overlay')
        overlay = work / 'overlay'
        remove(overlay)
        work.mkdir(parents=True, exist_ok=True)
        overlay_names = file_names.prepare_overlay(path('overlay'), c.get('overlay_charset'), overlay, script_unsafe)
        medium = name_medium_files(overlay)
        if (overlay / updates.DRAWER).exists():
            sys.exit(f'overlay: the drawer {updates.DRAWER} on the ISO is where the kit puts the release for installed systems; '
                     'give yours another name')
        if medium:
            overlay_names = file_names.walk(overlay)
            if not a.repository_only:
                print(f"only on the ISO, not on the systems installed from it: {', '.join(medium)}")
        c['_overlay_packages'] = overlay_packages(overlay, [name for name, _ in wanted])
        run(apkg, 'source-inventory', overlay, quiet=True)
        check_overlay_size(overlay, overlay_names, work, path('channel'), a.repository_only)
        said = file_names.report(overlay_names, c.get('overlay_charset'))
        if said:
            if not a.repository_only:     # build-distribution.sh runs this twice
                print(f'note, not an error: {said}')
                print('note, not an error: systems made with Kit 1.0.0 cannot read a system channel with such names over the network; '
                      'they are updated from the boot ISO (MOVING-FROM-1.0.0.md)')
            binary = overlay / 'C/apkg' if (overlay / 'C/apkg').is_file() else path('apkg_aros')
            if binary and b'the name is not UTF-8' not in binary.read_bytes():
                sys.exit(f'{binary.name}: this apkg for AROS is older than 1.1 and could not read a system with such '
                         "names; use the kit's own (leave bin/apkg out of your drawer)")
    repo = build_repository(c, base, apkg, apkg_src, keys, ids) if 'repository' in c else None
    if a.repository_only:
        if not repo:
            sys.exit('there is no [repository] to build')
        print(json.dumps({'repository': str(repo['directory']), 'channel_id': repo['channel'],
                          'publish_at': repo['endpoint']}))
        return
    catalogue = aros_packages_plan(c)

    if 'iso' in c:
        iso = path('iso')
        snap = {'requested': c.get('snapshot'), 'reference': None, 'release': None,
                'snapshot': c.get('snapshot'), 'commit': c.get('aros_commit'), 'iso': iso.name}
    else:
        # AROS_KIT_CACHE keeps the download for the next build; it is checked
        # against the release's SHA256SUMS every time.
        cache = Path(os.environ.get('AROS_KIT_CACHE') or work / 'cache').absolute()
        snap = resolve_snapshot(c['snapshot'], cache)
        if snap['reference']:
            say(f"reference snapshot {snap['reference']}: {snap['snapshot']} (AROS {snap['commit']})")
        iso = fetch_iso(snap, cache)
    say(f'unpacking {iso.name}')
    tree = work / 'tree'
    for old in [tree] + list(work.glob('tree.apkg-*')):
        remove(old)
    tree.mkdir(parents=True)
    run('xorriso', '-osirrox', 'on:auto_chmod_on', '-indev', iso, '-extract', '/', tree, quiet=True)
    make_writable(tree)
    stripped = strip_integration(tree)
    if stripped:
        say(f"the ISO came with apkg set up; left out to start from its plain system: {', '.join(stripped)}")
    pristine = inventory(tree)
    removed = []
    if listed:
        say(f'removing what {iso_remove.NAME} lists')
        removed, notes = iso_remove.remove(tree, to_remove)
        iso_remove.report(removed, notes)

    for key, dest in (('apkg_aros', 'C/apkg'), ('pkgmanager_aros', 'Utilities/PkgManager')):
        if key in c:
            say(f'putting {c[key]} in as {dest}')
            shutil.copyfile(path(key), tree / dest)
            os.chmod(tree / dest, 0o755)

    if 'overlay' in c:
        say('copying the overlay')
        shutil.copytree(overlay, tree, dirs_exist_ok=True)
        c['_overlay_extras'] = overlay_extras(overlay)
        remove(overlay)                  # large overlays: one copy less until the end
        tops = sorted({e.split('/')[0] for e in c['_overlay_extras']})
        if tops and a.without_post_install:
            sys.exit(f"--without-post-install: the overlay puts {', '.join(tops)} at the top of SYS:, which "
                     'InstallAROS does not copy; only the post-install step brings it to the new disk')
        if c['_overlay_extras']:
            say(f"{len(c['_overlay_extras'])} files and drawers of the overlay at the top of SYS: are copied by Finish"
                ' (InstallAROS leaves them out)')

    if removed:
        kept = iso_remove.finish_tree(tree, pristine)
        if kept:
            print(f"kept as empty drawers, which InstallAROS asks for: {', '.join(kept)}")
        c['_emptied'], notes = iso_remove.only_for_the_installer(tree, kept)
        for note in notes:
            print(note)
        back = [i['path'] for i in removed if os.path.lexists(tree / i['path']) and i['path'] not in kept]
        if back:
            print(f"brought back by the overlay: {', '.join(file_names.show(n) for n in back)}")

    # AROS writes this file itself; one that came with the snapshot or the
    # overlay is another system's.
    for name in sorted(make_system_channel.REGENERATED_FILES):
        if (tree / name).exists():
            remove(tree / name)
            print(f'{name} is left out: AROS makes it again from the fonts it finds')
    keep_defaults(tree, c.get('_overlay_packages', []))
    write_copy_extras(tree, c.get('_overlay_extras', []))
    (tree / 'S/apkg-finish-install').write_text(FINISH_INSTALL)
    # The system's own record of what it is (part of aros-base).
    if c['_local_updates'] is None:
        # The system's files once more, as archives, beside the applications.
        estimate = 2 * sum(f.stat().st_size for f in tree.rglob('*') if f.is_file() and not f.is_symlink())
        c['_local_updates'] = estimate <= updates.ISO_LIMIT
        if not c['_local_updates']:
            print(f'warning: the ISO will not hold its own release for installed systems without a network: it would have about '
                  f'{estimate >> 20} MiB, and {updates.ISO_LIMIT >> 20} MiB is what fits everywhere. Give your users a copy of '
                  'the channel drawer beside the ISO (CHANNEL=drawer), or set local_updates = true to put it on the ISO all the same')
    identity_record = release_identity(c, snap, engine_identity(apkg, apkg_src), channel_id)
    (tree / 'S/Release').write_text(release_text(identity_record))
    # What a boot medium of this distribution needs to update or repair an
    # installed system offline-capable and without the build's drawers: the
    # trust policy of the system channel (part of aros-base, so signed with
    # it), and the two commands with the channel already named.
    # The policy the system is registered with below, byte for byte: an
    # update must name exactly the policy its root holds.
    policies = [json.loads(system_policy(apkg, keys))]
    policies += [repo['policy']] if repo else []
    policies += [catalogue['policy']] if catalogue else []
    policies += [json.loads((base / t).read_text()) for t in c.get('trust', [])]
    apps_policy = merge_policy(policies)
    # The system's own policy holds the keys of its channel and stays what
    # the last release had: then a change of the repositories, which are
    # the applications' matter, does not stand in the way of an update.
    needed = [policies[0]] + ([catalogue['policy']] if catalogue and catalogue['system'] else [])
    needed += [p for p in policies[1:] if any(a.get('permissions') for a in p['body']['authorities']) and p not in needed]
    root_policy, approve = updates.system_policy(channel, TARGET, merge_policy(needed))
    if approve:
        print('warning: the keys of the system channel are not those of its last release. Installed systems refuse this one until '
              'their users approve the new keys, from its boot ISO: Execute S:apkg-approve-changes DH0:')
    (tree / 'S/SystemPolicy').write_text(root_policy)
    (tree / updates.APPS_POLICY).write_text(apps_policy)
    listed_repositories = listed_sources(c, repo, catalogue)
    write_system_commands(tree, c, channel_id, [], False, listed_repositories)
    if not a.without_post_install:
        post = tree / POST_INSTALL_FILE      # after any the snapshot or overlay has
        # Added around whatever is there, which keeps its bytes: the script is
        # the user's, in the character set they wrote it in. POST_INSTALL
        # begins with a line end, so a last line without one stays whole.
        before = post.read_bytes() if post.exists() else b''
        for note in own_post_install(before):
            print(f'warning: {POST_INSTALL_FILE}: {note}')
        fill = dict(name=c['name'], version=c['version'], in_window=in_window(tree), drawer=SETUP_DRAWER)
        post.write_bytes(POST_INSTALL_FIRST.format(**fill).encode() + before + POST_INSTALL.format(**fill).encode()
                         + iso_remove.after_the_installer(c.get('_emptied', [])))

    say('checking the names of the finished system')
    file_names.check_tree(tree, overlay_names)
    separate = c.get('apkg_package', True)
    say('packing apkg and aros-base into your channel' if separate else 'packing aros-base (with apkg) into your channel')
    present = [f for f in APKG_FILES if (tree / f).is_file()] if separate else []
    revision = c.get('revision', 1)
    common = [sys.executable, HERE / 'make-system-channel.py', '--tree', tree, '--version', c['version'],
              '--revision', str(revision),
              '--apkg-source', apkg_src, '--keys', keys, '--channel', channel, '--platform', PLATFORM]
    files = work / 'apkg-files.txt'
    files.write_text('\n'.join(present) + '\n')
    parts, kept = divide_system(tree, channel, present)
    write_system_commands(tree, c, channel_id, [p for p in parts if p != system_parts.BASE], separate, listed_repositories)
    c['_parts'] = [p for p in parts if p != system_parts.BASE]
    need = sum(system_parts.record_bytes(names) + 4096 for p, names in parts.items() if p not in kept) + 8192
    problem = channel_parts.full(channel, need)
    if problem:
        # apkg reads every release in the channel's list, and the list has a
        # limit: the oldest ones leave it. Installed systems do not need them,
        # an update always goes to the newest.
        number = channel_parts.keep(channel, need)
        if not a.retire_old_releases or not number:
            sys.exit(problem + ('' if not number else f'. With --retire-old-releases the {number} newest releases stay and the '
                                                      'older ones are removed from the channel'))
        say(f'the list of the system channel is full: its {number} newest releases stay, older ones are removed from it')
        run(sys.executable, apkg_src / 'tools/apkg-channel', '--directory', channel, '--id', channel_id,
            '--sign', keys / 'channel.key', '--engine', apkg, '--keep', str(number), quiet=True)
    # apkg first, then what aros-base is divided into: aros-base depends on
    # them, so the channel must offer them.
    tool_pkg = json.loads(run(*common, '--name', 'apkg', '--files', files, quiet=True)) if present else None
    part_versions = {}
    for p, names in parts.items():
        if p == system_parts.BASE:
            continue
        if p in kept:
            part_versions[p] = kept[p]
            continue
        part_versions[p] = str(last_part_version(channel, p) + 1)
        listed = work / f'{p}-files.txt'
        listed.write_bytes(b'\n'.join(os.fsencode(n) for n in names) + b'\n')
        say(f'packing {p} ({len(names)} files)')
        run(sys.executable, HERE / 'make-system-channel.py', '--tree', tree, '--version', part_versions[p],
            '--apkg-source', apkg_src, '--keys', keys, '--channel', channel, '--platform', PLATFORM, '--name', p,
            '--files', listed, '--summary', f"Part of the system: {p.removeprefix(system_parts.BASE + '-')}", quiet=True)
    # A version that is not plain dotted numbers cannot be a minimum; aros-base
    # then names apkg without one, and the update installs apkg on its own.
    minimum = f" >= {c['version']}" if re.fullmatch(r'[0-9]{1,9}(\.[0-9]{1,9}){0,7}', c['version']) else ''
    depends = ['--depends', f'apkg{minimum}'] if tool_pkg else []
    for p, version in part_versions.items():
        depends += ['--depends', f'{p} >= {version}']
    listed = work / 'aros-base-files.txt'
    listed.write_bytes(b'\n'.join(os.fsencode(n) for n in parts[system_parts.BASE]) + b'\n')
    if part_versions:
        say(f'packing aros-base ({len(parts[system_parts.BASE])} files)')
    base_pkg = json.loads(run(*common, '--files', listed, *depends, quiet=True))

    policy = work / 'policy.json'
    policy.write_text(root_policy)
    # apkg 1.0 keeps every root's data in one drawer per volume, TREE/.apkg
    # (engine docs/fusion/layout.md). The tree becomes the volume: it is
    # declared the home before any root is made, so the system root's and
    # the applications root's data are made inside it, not beside it.
    if layout_home(apkg):
        (tree / '.apkg').mkdir(exist_ok=True)
        (tree / '.apkg/layout').write_text(LAYOUT_MARKER)
    say('registering the system in the tree')
    for pkg in [base_pkg] + ([tool_pkg] if tool_pkg else []):
        run(apkg, 'channel-update', tree, channel, channel_id, pkg['name'], '--policy', policy,
            '--target', TARGET, '--takeover', '--yes', quiet=True)
    for name, (version, revision) in sorted(installed(tree).items()):
        print(f'{name} {version}-r{revision}: registered')
    if 'system_source' in c:
        say(f"naming {c['system_source']} as the system's update source")
        run(apkg, 'system-source', tree, c['system_source'], channel_id, '--package', 'aros-base', quiet=True)
    # An apkg of the earlier layout keeps what belongs beside a volume root
    # such as SYS: (SYS:.apkg-sources) beside the tree on this machine.
    if (work / 'tree.apkg-sources').exists():
        shutil.move(work / 'tree.apkg-sources', tree / '.apkg-sources')

    # Applications live in their own root, SYS:Packages, which PkgManager and
    # apkg use by default; the system root above holds only the system.
    sources = []
    if repo:
        # --local-repository reads it from its drawer and lists it there: a
        # source is checked against what its address serves, so the address
        # can only be listed once it is published. For test builds only.
        if a.local_repository:
            say(f"test build: the image lists {repo['name']} at {repo['directory']}, not at {repo['endpoint']}")
        sources.append({'name': repo['name'], 'channel': repo['channel'],
                        'endpoint': str(repo['directory']) if a.local_repository else repo['endpoint']})
    sources += [dict(s) for s in c.get('sources', [])]
    if catalogue and not any(s['name'] == catalogue['name'] for s in sources):
        sources.append({'name': catalogue['name'], 'channel': catalogue['channel'],
                        'endpoint': catalogue['build_endpoint'], 'final': catalogue['endpoint']})
    apps = tree / 'Packages'
    if sources or wanted:
        apps.mkdir(exist_ok=True)
        apps_file = work / 'policy-apps.json'
        apps_file.write_text(apps_policy)
        run(apkg, 'init', apps, TARGET, apps_file, '--yes', quiet=True)
    for s in sources:
        say(f"adding the repository {s['name']} ({s['endpoint']})")
        run(apkg, 'source-add', apps, s['name'], s['endpoint'], s['channel'], '--yes', quiet=True)
    for name, version in wanted:
        say(f'installing {name}')
        done = subprocess.run([str(apkg), 'source-install', str(apps), name, '--yes'], capture_output=True, text=True)
        if done.returncode:
            sys.exit(f'{name} could not be installed into the distribution (apkg status {done.returncode}):\n{done.stdout}{done.stderr}'
                     + (f'Both your repository and another one have {name}. Give yours another name, or leave it out of '
                        '[repository] packages.' if 'several sources offer' in done.stdout + done.stderr else
                        "The overlay's files in SYS:Packages are there first. Take the one named above out of the overlay: only "
                        'settings and icons of an application can be the distribution\'s.'
                        if done.returncode == 14 and c.get('_overlay_packages') else ''))
        have = installed(apps).get(name)
        if not have:
            sys.exit(f'{name}: not installed after source-install')
        if version:
            want_version, want_revision = re.fullmatch(r'(.+?)(?:-r([0-9]+))?', version).groups()
            if have[0] != want_version or (want_revision and have[1] != want_revision):
                sys.exit(f'{name}: the sources offer {have[0]}-r{have[1]}, not {version}; '
                         'aros_packages.pin chooses the state of the catalogue that has it')
        print(f'{name} {have[0]}-r{have[1]}')
    if c.get('_overlay_packages') and (apps / '.apkg/state').exists():
        check_application_files(apps, c['_overlay_packages'])
    # A source read from a pinned state is listed with its permanent address.
    for s in sources:
        if s.get('final') and s['final'] != s['endpoint']:
            say(f"listing {s['name']} with its address {s['final']}")
            run(apkg, 'source-remove', apps, s['name'], '--yes', quiet=True)
            run(apkg, 'source-add', apps, s['name'], s['final'], s['channel'], '--yes', quiet=True)
    for s in c.get('sources', []):
        if s.get('enabled', True) is False:
            run(apkg, 'source-disable', apps, s['name'], quiet=True)
    if apps.exists():
        run(apkg, 'source-list', apps)
    # The settings and kept indexes of the sources stay (SYS:Packages.apkg-
    # sources): PkgManager shows the catalogues before the first refresh.
    # So do the applications' files by digest (SYS:Packages.apkg-objects),
    # from which apkg repairs them offline: InstallAROS leaves out their
    # protection bits. The history of this build and the fetched archives
    # stay here.
    for side in tree.glob('Packages.apkg-*'):
        if side.name not in ('Packages.apkg-sources', 'Packages.apkg-objects'):
            remove(side)
    # The same inside the home: each root keeps its sources (and the
    # applications their files by digest); the history of this build, the
    # fetched archives and the system's store stay out of the image.
    strip_home(tree)

    say('checking the registered system')
    for p in parts:
        run(apkg, 'verify', tree, p, quiet=True)

    say(f'putting the first-start step into SYS:{SETUP_DRAWER}')
    identity = make_seed(tree, c, apkg_src, bool(tool_pkg))

    local_updates = add_system_update(tree, c, channel, [*parts, *(['apkg'] if tool_pkg else [])])

    say(f'writing {out.name}')
    # Only what changed goes into the new image; the boot images and the
    # rest of the medium stay as the snapshot has them.
    now = inventory(tree)
    changed = sorted(n for n, h in now.items() if pristine.get(n) != h)
    gone = sorted(n for n in pristine if n not in now)
    print(f'{len(changed)} files new or changed, {len(gone)} removed against the snapshot')
    Path(f'{out}.contents.json').write_text(json.dumps(contents(tree), sort_keys=True, indent=0))
    # The boot setup of the snapshot's ISO (GRUB for BIOS and UEFI), written
    # anew around the tree: the snapshot's MBR area is taken from its image.
    (tree / 'boot.catalog').unlink(missing_ok=True)
    out.unlink(missing_ok=True)
    run('xorriso', '-as', 'mkisofs', '-o', out, '-V', c.get('volume', c['name'])[:32], '-R',
        '-p', 'THE AROS DEV TEAM (WWW.AROS.ORG)', '-sysid', 'AROS-X86_64-PC',
        '--grub2-mbr', f'--interval:local_fs:0s-15s:zero_mbrpt,zero_gpt,zero_apm:{iso}',
        '--protective-msdos-label', '-partition_cyl_align', 'off',
        '-efi-boot-part', '--efi-boot-image', '-c', 'boot.catalog',
        '-b', 'boot/grub/i386-pc/eltorito.img', '-no-emul-boot', '-boot-load-size', '4',
        '-boot-info-table', '--grub2-boot-info',
        '-eltorito-alt-boot', '-e', 'efi.img', '-no-emul-boot', tree, quiet=True)
    say('reading the names back from the ISO')
    check_iso(out, tree)
    result = {'iso': out.name, 'bytes': out.stat().st_size, 'sha256': sha256(out),
              'aros-base': base_pkg['version'], 'aros-base-revision': base_pkg['revision'],
              'system_packages': {'aros-base': base_pkg['version'], **part_versions},
              'apkg_package': bool(tool_pkg), 'left_out_of_the_iso': stripped,
              'channel': str(channel), 'channel_id': channel_id,
              'root_id': state_of(tree)['body']['root_id'], 'root_identity': identity,
              'release': identity_record, 'local_updates': local_updates, 'system_policy_needs_approval': approve,
              'left_out_of_the_snapshot': {'list': [i['path'] for i in removed], 'files': sum(i['files'] for i in removed),
                                           'bytes': sum(i['bytes'] for i in removed)},
              'names_beyond_ascii': len(file_names.others(overlay_names))}
    if (apps / '.apkg').exists():
        result['apps_root_id'] = state_of(apps)['body']['root_id']
        result['packages'] = {n: f'{v}-r{r}' for n, (v, r) in sorted(installed(apps).items())}
    if catalogue:
        result['aros_packages'] = {'pin': catalogue['pin'], 'snapshot': catalogue['snapshot'],
                                   'endpoint': catalogue['endpoint'],
                                   'system_packages': catalogue['system']}
    if repo:
        result['repository'] = {'directory': str(repo['directory']), 'channel_id': repo['channel']}
    print(json.dumps(result))


if __name__ == '__main__':
    main()
