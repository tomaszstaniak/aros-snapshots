/*
    Simple screenshot tool - captures default public screen to PNG file.
*/

#define DEBUG 0
#include <aros/debug.h>

#include <datatypes/datatypes.h>
#include <datatypes/pictureclass.h>
#include <cybergraphx/cybergraphics.h>
#include <dos/dos.h>

#include <proto/dos.h>
#include <proto/intuition.h>
#include <proto/cybergraphics.h>
#include <proto/datatypes.h>

#include <string.h>

#define VERSION "$VER: Screenshot 1.0 (31.07.2026)"

static const char version[] __attribute__((used)) = VERSION;

int main(int argc, char **argv)
{
    int result = RETURN_OK;
    struct RDArgs *rda = NULL;
    SIPTR template[] = { 0, 0 };
    CONST_STRPTR arg_template = "FILE/A";
    STRPTR filename = NULL;
    struct Screen *screen = NULL;
    APTR dst = NULL;
    Object *dtimage = NULL;

    if (argc == 0)
    {
        Printf("Screenshot: Cannot run from Workbench\n");
        return RETURN_FAIL;
    }

    rda = ReadArgs(arg_template, template, NULL);
    if (rda == NULL)
    {
        PrintFault(IoErr(), "Screenshot");
        Printf("Usage: Screenshot FILE/A\n");
        return RETURN_FAIL;
    }

    filename = (STRPTR)template[0];

    screen = LockPubScreen(NULL);
    if (screen == NULL)
    {
        Printf("Screenshot: Cannot lock public screen\n");
        FreeArgs(rda);
        return RETURN_FAIL;
    }

    D(bug("Screenshot: screen %dx%d depth %d\n",
        screen->Width, screen->Height,
        GetBitMapAttr(screen->RastPort.BitMap, BMA_DEPTH)));

    dst = AllocVec(4 * screen->Width, MEMF_ANY);
    if (dst == NULL)
    {
        Printf("Screenshot: Out of memory\n");
        UnlockPubScreen(NULL, screen);
        FreeArgs(rda);
        return RETURN_FAIL;
    }

    dtimage = NewDTObject(NULL,
        DTA_SourceType, DTST_RAM,
        DTA_BaseName, (IPTR)"png",
        PDTA_DestMode, PMODE_V43,
        TAG_DONE);

    if (dtimage == NULL)
    {
        Printf("Screenshot: Cannot create PNG datatype\n");
        FreeVec(dst);
        UnlockPubScreen(NULL, screen);
        FreeArgs(rda);
        return RETURN_FAIL;
    }

    {
        struct BitMapHeader *bmhd = NULL;

        GetDTAttrs(dtimage, PDTA_BitMapHeader, (IPTR)&bmhd, TAG_DONE);
        if (bmhd)
        {
            ULONG y;
            struct pdtBlitPixelArray dtb;
            BPTR fh;

            bmhd->bmh_Width = screen->Width;
            bmhd->bmh_Height = screen->Height;
            bmhd->bmh_Depth = 24;
            bmhd->bmh_PageWidth = 320;
            bmhd->bmh_PageHeight = 240;

            dtb.MethodID = PDTM_WRITEPIXELARRAY;
            dtb.pbpa_PixelData = dst;
            dtb.pbpa_PixelFormat = PBPAFMT_ARGB;
            dtb.pbpa_PixelArrayMod = screen->Width;
            dtb.pbpa_Left = 0;
            dtb.pbpa_Width = screen->Width;
            dtb.pbpa_Height = 1;

            for (y = 0; y < screen->Height; y++)
            {
                ReadPixelArray(dst, 0, 0, 4 * screen->Width,
                    &screen->RastPort, 0, y, screen->Width, 1,
                    RECTFMT_ARGB);
                dtb.pbpa_Top = y;
                DoMethodA(dtimage, (Msg)&dtb);
            }

            fh = Open(filename, MODE_NEWFILE);
            if (fh)
            {
                struct dtWrite dtw;

                dtw.MethodID = DTM_WRITE;
                dtw.dtw_GInfo = NULL;
                dtw.dtw_FileHandle = fh;
                dtw.dtw_Mode = DTWM_RAW;
                dtw.dtw_AttrList = NULL;

                DoMethodA(dtimage, (Msg)&dtw);
                if (IoErr())
                {
                    Printf("Screenshot: Error writing file '%s'\n", (IPTR)filename);
                    result = RETURN_FAIL;
                }

                Close(fh);
            }
            else
            {
                Printf("Screenshot: Cannot open '%s' for writing\n", (IPTR)filename);
                result = RETURN_FAIL;
            }
        }
        else
        {
            Printf("Screenshot: Cannot get bitmap header\n");
            result = RETURN_FAIL;
        }
    }

    DisposeDTObject(dtimage);
    FreeVec(dst);
    UnlockPubScreen(NULL, screen);
    FreeArgs(rda);

    return result;
}
