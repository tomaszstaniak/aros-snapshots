/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Tomasz Staniak
 *
 * confirm: runs an apkg command that wants --confirm DIGEST, for test
 * scripts: once to get the plan and its digest, then again with
 * --confirm DIGEST. Both runs' output goes to OUTFILE.
 *
 *     confirm OUTFILE APKG ARGUMENT...
 *
 * Returns the second run's return code, or 20 when the first run printed
 * no digest (apkg refused before a plan; its output is in OUTFILE). */
#include <proto/dos.h>
#include <dos/dostags.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static long run(const char *line, const char *out, int append)
{
    BPTR fh = Open((CONST_STRPTR)out, append ? MODE_READWRITE : MODE_NEWFILE);
    long rc;
    if (!fh) return 20;
    if (append) Seek(fh, 0, OFFSET_END);
    rc = SystemTags((CONST_STRPTR)line, SYS_Output, (IPTR)fh, SYS_Input, (IPTR)BNULL, TAG_DONE);
    Close(fh);
    return rc;
}

int main(int argc, char **argv)
{
    char line[2048] = "", digest[65] = "", buf[512];
    FILE *f;
    int i;
    long rc;
    if (argc < 3) { printf("usage: confirm OUTFILE APKG ARGUMENT...\n"); return 20; }
    for (i = 2; i < argc; i++) {
        if (strlen(line) + strlen(argv[i]) + 4 >= sizeof line) return 20;
        if (i > 2) strcat(line, " ");
        if (strchr(argv[i], ' ')) { strcat(line, "\""); strcat(line, argv[i]); strcat(line, "\""); }
        else strcat(line, argv[i]);
    }
    /* apkg prints the plan on stdout and the digest on stderr: both go to
     * the file (*> to the same file is not possible from SystemTags, so
     * the second stream is joined with the Shell's own redirection). */
    {
        char first[2200];
        snprintf(first, sizeof first, "%s *>>T:confirm-err", line);
        DeleteFile((CONST_STRPTR)"T:confirm-err");
        run(first, argv[1], 0);
    }
    for (i = 0; i < 2 && !digest[0]; i++) {
        if (!(f = fopen(i ? "T:confirm-err" : argv[1], "r"))) continue;
        while (!digest[0] && fgets(buf, sizeof buf, f)) {
            char *at = strstr(buf, "--confirm ");
            if (at && strspn(at + 10, "0123456789abcdef") >= 64) { memcpy(digest, at + 10, 64); digest[64] = 0; }
        }
        fclose(f);
    }
    if (!digest[0]) return 20;
    if (strlen(line) + 80 >= sizeof line) return 20;
    strcat(line, " --confirm "); strcat(line, digest);
    rc = run(line, argv[1], 1);
    return (int)rc;
}
