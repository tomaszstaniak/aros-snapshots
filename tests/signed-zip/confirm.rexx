/* confirm.rexx -- runs an apkg command that wants --confirm DIGEST: once
 * to get the plan and its digest, then again with --confirm. The output
 * of both runs goes to the file named first.
 *
 *     rx confirm.rexx OUTFILE apkg-arguments...
 * Returns apkg's status of the second run, or 20 without a digest. */
PARSE ARG out args
ADDRESS COMMAND 'testinput:apkg >' out '*>T:confirm-err' args
digest = ''
IF open(f, out, 'R') THEN DO
  DO WHILE ~eof(f) & digest = ''
    line = readln(f)
    at = pos('--confirm ', line)
    IF at > 0 THEN digest = word(substr(line, at + 10), 1)
  END
  CALL close f
END
IF digest = '' & open(f, 'T:confirm-err', 'R') THEN DO
  DO WHILE ~eof(f) & digest = ''
    line = readln(f)
    at = pos('--confirm ', line)
    IF at > 0 THEN digest = word(substr(line, at + 10), 1)
  END
  CALL close f
END
IF length(digest) ~= 64 THEN EXIT 20
ADDRESS COMMAND 'testinput:apkg >>' out '*>>T:confirm-err' args '--confirm' digest
EXIT rc
