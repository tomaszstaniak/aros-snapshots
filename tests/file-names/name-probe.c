/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Tomasz Staniak
 *
 * name-probe: checks on AROS that files have the exact names of a list, and
 * that AROS opens them for what they are.
 *
 *     name-probe LIST ROOT
 *
 * LIST is plain ASCII, made by make-overlay.py; a name is written as the hex
 * of its bytes. Each line:
 *     F PATH CRC32       the file is opened by its bytes, its content has that
 *                        checksum, and its drawer lists exactly that name
 *     C LANGUAGE NAME TEXT   locale.library opens the catalog NAME for LANGUAGE
 *                        and its string 1 is TEXT
 *     G PATH             datatypes.library takes the file as an AmigaGuide
 *     I PATH             icon.library reads PATH.info
 * PATH is below ROOT ("SYS:" or "Work:Drawer/"). One PASS or FAIL line each. */
#include <proto/dos.h>
#include <proto/exec.h>
#include <proto/icon.h>
#include <proto/intuition.h>
#include <proto/locale.h>
#include <proto/datatypes.h>
#include <datatypes/datatypes.h>
#include <datatypes/datatypesclass.h>
#include <workbench/workbench.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct LocaleBase *LocaleBase;
struct Library *IconBase, *DataTypesBase;

static int unhex(const char *h, char *out, size_t size)
{
    size_t n = strlen(h) / 2, i;
    unsigned v;
    if (n >= size) return 0;
    for (i = 0; i < n; i++) {
        if (sscanf(h + 2 * i, "%2x", &v) != 1) return 0;
        out[i] = (char)v;
    }
    out[n] = 0;
    return 1;
}

static const char *shown(const char *s)
{
    static char text[1200];
    char *p = text;
    for (; *s && p < text + sizeof text - 5; s++)
        if ((unsigned char)*s >= 32 && (unsigned char)*s < 127) *p++ = *s;
        else p += sprintf(p, "\\x%02x", (unsigned char)*s);
    *p = 0;
    return text;
}

static unsigned long crc_file(BPTR f)
{
    static unsigned char block[4096];
    unsigned long c = 0xffffffffUL;
    LONG n, i;
    int k;
    while ((n = Read(f, block, sizeof block)) > 0)
        for (i = 0; i < n; i++)
            for (c ^= block[i], k = 0; k < 8; k++) c = c & 1 ? (c >> 1) ^ 0xedb88320UL : c >> 1;
    return c ^ 0xffffffffUL;
}

/* Whether the drawer the file is in lists its last component byte for byte. */
static int listed(const char *path)
{
    char drawer[1024];
    const char *last = (const char *)FilePart((CONST_STRPTR)path);
    struct FileInfoBlock *fib;
    BPTR lock;
    int found = 0;
    strcpy(drawer, path);
    *(char *)PathPart((CONST_STRPTR)drawer) = 0;
    if (!(lock = Lock((CONST_STRPTR)drawer, ACCESS_READ))) return 0;
    if ((fib = AllocDosObject(DOS_FIB, NULL))) {
        if (Examine(lock, fib))
            while (!found && ExNext(lock, fib)) found = !strcmp((const char *)fib->fib_FileName, last);
        FreeDosObject(DOS_FIB, fib);
    }
    UnLock(lock);
    return found;
}

static const char *check_file(const char *path, unsigned long want)
{
    BPTR f = Open((CONST_STRPTR)path, MODE_OLDFILE);
    unsigned long got;
    if (!f) return "does not open";
    got = crc_file(f);
    Close(f);
    if (got != want) return "other content";
    return listed(path) ? NULL : "its drawer lists another name";
}

static const char *check_catalog(const char *language, const char *name, const char *want)
{
    struct TagItem tags[] = {{OC_Language, (IPTR)language}, {OC_BuiltInLanguage, 0}, {TAG_DONE, 0}};
    struct Catalog *cat = OpenCatalogA(NULL, (STRPTR)name, tags);
    const char *got, *why = NULL;
    if (!cat) return "OpenCatalog finds none";
    got = (const char *)GetCatalogStr(cat, 1, (STRPTR)"built in");
    if (strcmp(got, want)) why = "another text";
    CloseCatalog(cat);
    return why;
}

static const char *check_guide(const char *path)
{
    struct TagItem none[] = {{TAG_DONE, 0}};
    struct DataType *type = NULL;
    const char *why = NULL;
    Object *o = NewDTObjectA((APTR)path, none);
    if (!o) return "datatypes.library does not open it";
    if (!GetDTAttrs(o, DTA_DataType, (IPTR)&type, TAG_DONE) || !type) why = "no data type";
    else if (type->dtn_Header->dth_GroupID != GID_DOCUMENT) why = "not taken as a document";
    DisposeDTObject(o);
    return why;
}

static const char *check_icon(const char *path)
{
    struct DiskObject *d = GetDiskObject((CONST_STRPTR)path);
    const char *why;
    if (!d) return "icon.library does not read it";
    why = d->do_Type == WBPROJECT || d->do_Type == WBTOOL || d->do_Type == WBDRAWER ? NULL : "not a file's or drawer's icon";
    FreeDiskObject(d);
    return why;
}

int main(int argc, char **argv)
{
    static char line[4096], a[1024], b[1024], c[1024], path[1024];
    char ka[2100], kb[1100], kc[1100], kind;
    int bad = 0, n;
    FILE *list;
    if (argc != 3 || !(list = fopen(argv[1], "r"))) { puts("FAIL name-probe-list"); return 20; }
    LocaleBase = (struct LocaleBase *)OpenLibrary((CONST_STRPTR)"locale.library", 0);
    IconBase = OpenLibrary((CONST_STRPTR)"icon.library", 0);
    DataTypesBase = OpenLibrary((CONST_STRPTR)"datatypes.library", 0);
    if (!LocaleBase || !IconBase || !DataTypesBase) { puts("FAIL name-probe-libraries"); return 20; }
    while (fgets(line, sizeof line, list)) {
        const char *why = "bad line in the list", *what = "?";
        ka[0] = kb[0] = kc[0] = 0;
        n = sscanf(line, "%c %2099s %1099s %1099s", &kind, ka, kb, kc);
        if (n < 2 || !unhex(ka, a, sizeof a)) continue;
        if (strlen(argv[2]) + strlen(a) < sizeof path) { strcpy(path, argv[2]); strcat(path, a); }
        if (kind == 'F') { what = "file"; why = check_file(path, strtoul(kb, NULL, 10)); }
        else if (kind == 'C' && unhex(kb, b, sizeof b) && unhex(kc, c, sizeof c)) { what = "catalog"; why = check_catalog(a, b, c); }
        else if (kind == 'G') { what = "guide"; why = check_guide(path); }
        else if (kind == 'I') { what = "icon"; why = check_icon(path); }
        printf("%s %s-opens %s%s%s\n", why ? "FAIL" : "PASS", what, shown(a), why ? ": " : "", why ? why : "");
        bad |= why != NULL;
    }
    fclose(list);
    CloseLibrary(DataTypesBase); CloseLibrary(IconBase); CloseLibrary((struct Library *)LocaleBase);
    return bad ? 5 : 0;
}
