/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Tomasz Staniak
 *
 * pmcmd: sends one command to PkgManager's ARexx port PKGMANAGER and
 * prints the answer, for test scripts on systems without an ARexx
 * interpreter (mainline AROS has rexxsyslib.library but no rx).
 *
 *     pmcmd COMMAND [ARGUMENT...]       one command, its answer printed
 *     pmcmd --job COMMAND [ARGUMENT...] a command that starts a job
 *                                       (INSTALL, UPGRADEALL, UPDATE...):
 *                                       waits for it with WAIT and prints
 *                                       its fields
 *     pmcmd --until STATE [PHASE]       asks JOB (the latest job) once a
 *                                       second until its state is STATE (and
 *                                       its phase PHASE, if given), or it has
 *                                       ended; up to 10 minutes
 *
 * Waits up to 60 seconds for the port. Returns 0 when the command
 * succeeded (with --job: when the job ended in state done), 5 when the
 * job ended otherwise, 10 when the port or the command failed; LASTERROR
 * is printed then. */
#include <exec/types.h>
#include <proto/exec.h>
#include <proto/dos.h>
#include <proto/rexxsyslib.h>
#include <rexx/storage.h>
#include <rexx/errors.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct RxsLib *RexxSysBase;

/* 0 and *answer (malloc'd, may be NULL) on success; the ARexx rc otherwise. */
static long send(const char *command, char **answer)
{
    struct MsgPort *reply = CreateMsgPort(), *port;
    struct RexxMsg *msg;
    long rc = 10;
    int tries;
    *answer = NULL;
    if (!reply) return 10;
    msg = CreateRexxMsg(reply, NULL, NULL);
    if (!msg) { DeleteMsgPort(reply); return 10; }
    msg->rm_Args[0] = (IPTR)CreateArgstring((STRPTR)command, strlen(command));
    msg->rm_Action = RXCOMM | RXFF_RESULT;
    for (tries = 0; tries < 60; tries++) {
        Forbid();
        port = FindPort((CONST_STRPTR)"PKGMANAGER");
        if (port) PutMsg(port, &msg->rm_Node);
        Permit();
        if (port) break;
        Delay(50);
    }
    if (port) {
        WaitPort(reply);
        GetMsg(reply);
        rc = msg->rm_Result1;
        if (rc == 0 && msg->rm_Result2) {
            *answer = strdup((const char *)msg->rm_Result2);
            DeleteArgstring((UBYTE *)msg->rm_Result2);
        }
    } else {
        printf("PkgManager is not running (no port PKGMANAGER)\n");
    }
    DeleteArgstring((UBYTE *)msg->rm_Args[0]);
    DeleteRexxMsg(msg);
    DeleteMsgPort(reply);
    return rc;
}

static void last_error(void)
{
    char *why = NULL;
    if (send("LASTERROR", &why) == 0 && why) printf("error: %s\n", why);
    free(why);
}

int main(int argc, char **argv)
{
    char command[1024] = "", *answer = NULL, wait[64];
    int i, job = argc > 1 && !strcmp(argv[1], "--job");
    long rc;
    if (argc > 2 && !strcmp(argv[1], "--until")) {
        char want[64], phase[64] = "";
        int tries;
        snprintf(want, sizeof want, "state %s", argv[2]);
        if (argc > 3) snprintf(phase, sizeof phase, "phase %s", argv[3]);
        if (!(RexxSysBase = (struct RxsLib *)OpenLibrary((CONST_STRPTR)"rexxsyslib.library", 0))) return 10;
        for (tries = 0; tries < 600; tries++) {
            free(answer); answer = NULL;
            if (send("JOB", &answer) == 0 && answer) {
                if (strstr(answer, want) && (!phase[0] || strstr(answer, phase))) break;
                if (strstr(answer, "state done") || strstr(answer, "state failed") ||
                    strstr(answer, "state cancelled") || strstr(answer, "state declined")) { tries = 600; break; }
            }
            Delay(50);
        }
        printf("%s\n", answer ? answer : "");
        free(answer);
        CloseLibrary((struct Library *)RexxSysBase);
        return tries < 600 ? 0 : 5;
    }
    if (argc < 2 + job) { printf("usage: pmcmd [--job] COMMAND [ARGUMENT...]\n"); return 10; }
    if (!(RexxSysBase = (struct RxsLib *)OpenLibrary((CONST_STRPTR)"rexxsyslib.library", 0))) {
        printf("no rexxsyslib.library\n");
        return 10;
    }
    for (i = 1 + job; i < argc; i++) {
        if (strlen(command) + strlen(argv[i]) + 4 >= sizeof command) break;
        if (i > 1 + job) strcat(command, " ");
        /* An argument with a space is quoted, as ARexx would send it. */
        if (strchr(argv[i], ' ')) { strcat(command, "\""); strcat(command, argv[i]); strcat(command, "\""); }
        else strcat(command, argv[i]);
    }
    rc = send(command, &answer);
    if (rc) { printf("%s: rc %ld\n", command, rc); last_error(); CloseLibrary((struct Library *)RexxSysBase); return 10; }
    printf("%s\n", answer ? answer : "");
    if (job && answer) {
        snprintf(wait, sizeof wait, "WAIT %s", answer);
        free(answer); answer = NULL;
        rc = send(wait, &answer);
        if (rc) { printf("%s: rc %ld\n", wait, rc); last_error(); CloseLibrary((struct Library *)RexxSysBase); return 10; }
        printf("%s\n", answer ? answer : "");
        rc = answer && strstr(answer, "state done") ? 0 : 5;
    }
    free(answer);
    CloseLibrary((struct Library *)RexxSysBase);
    return (int)rc;
}
