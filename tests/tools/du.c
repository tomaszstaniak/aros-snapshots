/* du DIR: the bytes of every entry of DIR and of every entry one level
 * below each drawer, then the total, one "bytes name" line each (sizes of
 * plain files, summed through all levels). For the store test: what an
 * apkg root and the drawers beside it hold. */
#include <dirent.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

static unsigned long long walk(const char *path)
{
    struct stat st;
    if (stat(path, &st) != 0)
        return 0;
    if (!S_ISDIR(st.st_mode))
        return (unsigned long long)st.st_size;
    unsigned long long sum = 0;
    DIR *d = opendir(path);
    if (!d)
        return 0;
    struct dirent *e;
    char sub[1024];
    while ((e = readdir(d)) != NULL) {
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, ".."))
            continue;
        snprintf(sub, sizeof sub, "%s/%s", path, e->d_name);
        sum += walk(sub);
    }
    closedir(d);
    return sum;
}

static void list(const char *path, const char *label, int depth)
{
    DIR *d = opendir(path);
    if (!d)
        return;
    struct dirent *e;
    char sub[1024], name[1024];
    while ((e = readdir(d)) != NULL) {
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, ".."))
            continue;
        snprintf(sub, sizeof sub, "%s%s%s", path, path[strlen(path) - 1] == ':' ? "" : "/", e->d_name);
        snprintf(name, sizeof name, "%s%s%s", label, *label ? "/" : "", e->d_name);
        printf("%llu %s\n", walk(sub), name);
        struct stat st;
        if (depth > 0 && stat(sub, &st) == 0 && S_ISDIR(st.st_mode))
            list(sub, name, depth - 1);
    }
    closedir(d);
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: du DIR\n");
        return 20;
    }
    list(argv[1], "", 2);
    printf("%llu TOTAL\n", walk(argv[1]));
    return 0;
}
