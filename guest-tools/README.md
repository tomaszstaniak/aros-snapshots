# Guest tools

Two small AROS Shell programs written by deadwood, used by the snapshot
tests from inside the started system.

- `inputsim`: `InputSim` sends mouse and keyboard events to input.device
  (`CLICK`, `DOUBLECLICK`, `MOVE`, `MOVETO`, `KEY`, `KEYDOWN`, `KEYUP`,
  `TYPE TEXT=...`). `TYPE` maps characters to raw key codes of the default
  (US) keymap.
- `screenshot`: `Screenshot FILE` writes the default public screen as a PNG
  through png.datatype.

They are built for each snapshot with the compiler and the Developer drawer
of the same build (`scripts/build-guest-tools.sh`); `tests/guest-tools/run`
checks them in the started system.

Changes against the received sources: `proto/utility.h` included for
`Stricmp`; backslash and `|` sent as raw key 0x0D; the comment that ended in a
backslash no longer swallows the `<` entry of the key table; Screenshot judges
the write by the result of `DTM_WRITE`.
