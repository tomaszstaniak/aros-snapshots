/* flush VOLUME: asks the file system of VOLUME to write everything it
 * holds (ACTION_FLUSH), the way C:apkg flush does, without apkg. The
 * return code is 0 when the handler said it did, 10 when it refused,
 * 20 when there is no such volume. */
#include <proto/dos.h>
#include <dos/dosextens.h>
#include <stdio.h>

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: flush VOLUME:\n");
        return 20;
    }
    struct DevProc *dp = GetDeviceProc((CONST_STRPTR)argv[1], NULL);
    if (!dp || !dp->dvp_Port) {
        fprintf(stderr, "%s: no such volume\n", argv[1]);
        if (dp)
            FreeDeviceProc(dp);
        return 20;
    }
    LONG ok = DoPkt(dp->dvp_Port, ACTION_FLUSH, 0, 0, 0, 0, 0);
    LONG err = IoErr();
    FreeDeviceProc(dp);
    if (!ok) {
        fprintf(stderr, "%s: ACTION_FLUSH refused, error %ld\n", argv[1], (long)err);
        return 10;
    }
    printf("%s: flushed\n", argv[1]);
    return 0;
}
