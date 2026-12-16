/* pm.rexx -- one PkgManager job from a test, and its real outcome.
 *
 *     rx pm.rexx INSTALL <package> | UPGRADEALL | UPDATE
 *
 * Starts the job through the port PKGMANAGER, waits until it has ended and
 * prints its fields. Returns 0 when the job is done, 10 otherwise. */
PARSE ARG cmd package .
OPTIONS RESULTS
DO i = 1 TO 60 WHILE SHOW('P', 'PKGMANAGER') = 0
  ADDRESS COMMAND 'Wait 1'
END
IF SHOW('P', 'PKGMANAGER') = 0 THEN DO; SAY 'PkgManager is not running'; EXIT 10; END
line = cmd
IF package <> '' THEN line = cmd '"' || package || '"'
IF ask(line) = 0 THEN DO; SAY 'not started:' error; EXIT 10; END
job = answer
CALL ask 'WAIT' job
SAY answer
IF field(answer, 'state') = 'done' THEN EXIT 0
EXIT 10

ask: PROCEDURE EXPOSE answer error
  DROP result
  ADDRESS PKGMANAGER arg(1)
  IF symbol('RESULT') = 'VAR' THEN DO; answer = result; error = ''; RETURN 1; END
  ADDRESS PKGMANAGER 'LASTERROR'
  answer = ''; error = result
  RETURN 0

field: PROCEDURE
  PARSE ARG text, name
  DO WHILE text <> ''
    PARSE VAR text line '0a'x text
    IF word(line, 1) = name THEN RETURN subword(line, 2)
  END
  RETURN ''
