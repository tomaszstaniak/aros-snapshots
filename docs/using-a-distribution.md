# Using a distribution built on a snapshot

This page is for people who install and use a distribution built on an AROS
snapshot. The distribution's own pages come first: they say where to
download it, which applications it brings and where its updates are
published.

## Installing

Start the distribution's boot ISO and install with InstallAROS as usual.
Nothing else needs to be run. InstallAROS copies the system, and the
installation of the package manager apkg is finished on the new disk
before its first start. If the installer could not finish it, the first
start of the installed system does, and every later start tries again
until it succeeds. After a reset in the middle, the next start goes on
where it stopped.

If a requester says the installation of the package manager could not be
finished, `SYS:System/apkg/finish.log` says why. Most often something is
in the way, such as a full disk or a drawer of your own with a name the
installation uses (`SYS:Packages.apkg-new` or `SYS:Packages.apkg-old`).
Move it away and start again, or type in a Shell:

```text
Execute SYS:System/apkg/Finish SYS:
```

### From a USB stick

A computer without a CD or DVD drive is installed in two stages: first
onto a USB stick, then from the stick onto the computer's hard disk.

**1. Prepare the stick.** Start the distribution's ISO in a virtual
machine (for example QEMU) with the stick passed through to it, and install
with InstallAROS onto the stick, as onto a hard disk. If you want, start
the stick in the virtual machine and add, update or remove applications on
it before you use it as an installer.

**2. Install from the stick onto the hard disk.** Start the computer from
the stick and install with InstallAROS onto its hard disk, as from the ISO.
Nothing else needs to be run. The applications installed on the stick come
along (also ones you added or updated there, not ones you removed), set up
again from the stick's copies without a network. Your own files in their
drawers, their changed settings, PkgManager's cache and the stick's
history stay on the stick. The stick is not changed and can install more
computers. If an application on the stick is damaged, the installation
names it in `SYS:System/apkg/finish.log` on the hard disk and does not
report success: repair it on the stick
(`C:apkg repair SYS:Packages NAME`) and install again.

Both stages are tested in QEMU. They are not yet tested on physical
computers.

**What the computer must support.** AROS starts from the stick only if
its USB drivers can work with the computer's USB controller. On some PCs
AROS sets up a USB controller twice and then finds no USB devices, so it
cannot start from a stick there
([AROS issue 2858](https://github.com/aros-development-team/AROS/issues/2858)).

**Writing the ISO onto a stick does not work yet.** With dd or Rufus in
DD mode the computer starts the stick's boot menu, but AROS then waits for
a boot medium, because it reads an ISO9660 file system only from CD and
DVD drives ([AROS issue 2785](https://github.com/aros-development-team/AROS/issues/2785)).
Prepare the stick with InstallAROS as in step 1 instead.

## Which system you have

On distributions built with kit 1.0.0 or later, `Type SYS:S/Release` shows the distribution and its version, the AROS
snapshot and commit it is built on, the platform and where its system
updates come from. `C:apkg list SYS:` shows the installed system packages.
Both change with every system update.

## Installing and updating applications

Open **PkgManager** (`SYS:Utilities/PkgManager`). It shows the applications
of every software source the distribution set up on one list: its own
repository and AROS Packages, the shared catalogue. **Install** adds an
application, **Update all** updates every installed application that has a
newer version. PkgManager first shows what it is going to do and waits for
you to confirm it.

After Update all, the status line names what was updated and what was
not, with the reason. An application whose download broke off, or whose
source could not be reached, is listed to try again. One whose source
offered something different after you confirmed is listed to confirm
again: PkgManager never installs what it did not show you.

Your own files stay where you put them. A setting you changed in an
application's configuration is kept when the application is updated.

If a source cannot be reached, PkgManager keeps offering what it last
fetched from it and checked, and fetches it again next time.

## Updating the system

The system itself, together with apkg and PkgManager, is updated from the
boot ISO of the distribution's newer version. Start it with your installed
disk attached and open `Tools/UpdateSystem` (on ISOs built with kit 1.1.0 or
later). It asks where the release is and which disk to update, and *Repair*
puts back damaged system files. No network is needed when the ISO holds the
release. The same in a Shell, for the disk `DH0:`:

```text
Execute S:apkg-update-system DH0:
```

(This command is on ISOs built with kit 1.0.0 or later; otherwise the
distribution's own pages say how to update.) It returns 0 when the system
was updated. It first reads and checks the whole release; a damaged ISO or
drawer is refused before anything is changed. If it stops later, such as on a
full disk, it says that the update is not complete: fix the cause it names and
run it again. If the machine stops in the middle, run the
same command again; apkg finishes or undoes the change it had started.
Your settings, your software sources, your own files and libraries, and
the applications you installed stay.

If the distribution has a new software repository, or moved it, the updated
system takes that over when you say so: `Execute S:apkg-approve-changes SYS:`
shows each change and asks. Repositories you added yourself stay, also one with
the same name; the command then says what it left alone. It returns 0 when
everything you approved is done.

**Settings > System Updates...** in PkgManager (also **Preferences >
System Updates**) shows the system's distribution, version, AROS build and
update source, read from `SYS:S/Release` and `apkg system-source SYS:`.
**Check for updates** asks the update source whether a newer system is
published; it installs nothing. **Details...** shows the update source's
address and channel id, and the command that installs a newer system:
`Execute S:apkg-update-system DH0:` from the newer boot ISO, as above.
Application sources are never used for system updates.

## When the system does not start

Start the boot ISO with the installed disk attached (here `DH0:`). In a
Shell, `C:apkg verify DH0: aros-base --strict` shows which system files
are not as the distribution published them, and

```text
Execute S:apkg-repair-system DH0:
```

puts them back from the distribution's channel (kit 1.0.0 or later). If a part
cannot be repaired, the others still are, and the command names it and does
not return 0.
It needs the network, or a copy of the channel given as `CHANNEL=`: an
installed system does not keep copies of the system's own files, so
`C:apkg repair DH0: aros-base --yes` without the channel stops with
"store holds no bytes" and changes nothing. Applications are repaired
offline from the copies apkg keeps in `SYS:.apkg`.
