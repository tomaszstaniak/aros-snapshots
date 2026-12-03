/*
    Copyright (C) 1995-2025, The AROS Development Team. All rights reserved.
*/

/*********************************************************************************************/

#include "input_sim.h"

#include <dos/dos.h>
#include <dos/rdargs.h>
#include <string.h>

/*********************************************************************************************/

#define ARG_TEMPLATE    "CLICK/S,BUTTON/K,MOVE/S,MOVETO/S,X/K/N,Y/K/N,KEY/S,KEYDOWN/S,KEYUP/S,CODE/K,QUAL/K,TYPE/S,TEXT/K,WHEEL/K,DELAY/K/N,COUNT/K/N,DOUBLECLICK/S"

#define ARG_CLICK       0
#define ARG_BUTTON      1
#define ARG_MOVE        2
#define ARG_MOVETO      3
#define ARG_X           4
#define ARG_Y           5
#define ARG_KEY         6
#define ARG_KEYDOWN     7
#define ARG_KEYUP       8
#define ARG_CODE        9
#define ARG_QUAL        10
#define ARG_TYPE        11
#define ARG_TEXT        12
#define ARG_WHEEL       13
#define ARG_DELAY       14
#define ARG_COUNT       15
#define ARG_DOUBLECLICK 16

#define NUM_ARGS        17

/*********************************************************************************************/

static STRPTR GetButtonName(UWORD button)
{
    switch (button)
    {
        case IECODE_LBUTTON:
            return (STRPTR)"LEFT";
        case IECODE_RBUTTON:
            return (STRPTR)"RIGHT";
        case IECODE_MBUTTON:
            return (STRPTR)"MIDDLE";
        default:
            return (STRPTR)"UNKNOWN";
    }
}

/*********************************************************************************************/

static UWORD ParseButton(STRPTR buttonStr)
{
    if (!buttonStr)
        return IECODE_LBUTTON; // Default to left button

    if (Stricmp(buttonStr, (CONST_STRPTR)"LEFT") == 0)
        return IECODE_LBUTTON;
    else if (Stricmp(buttonStr, (CONST_STRPTR)"RIGHT") == 0)
        return IECODE_RBUTTON;
    else if (Stricmp(buttonStr, (CONST_STRPTR)"MIDDLE") == 0)
        return IECODE_MBUTTON;
    else
        return IECODE_LBUTTON; // Default to left button
}

/*********************************************************************************************/

static UWORD ParseQual(STRPTR qualStr)
{
    UWORD qualifier = 0;
    STRPTR token;
    STRPTR context;

    if (!qualStr)
        return 0;

    // Copy the string since we need to tokenize it
    STRPTR qualCopy = qualStr;

    // Parse comma-separated qualifiers
    token = qualCopy;
    while (*token)
    {
        // Find the end of the token
        context = token;
        while (*context && *context != ',')
            context++;

        // Null-terminate the token temporarily
        if (*context == ',')
        {
            *context = '\0';
            context++;
        }

        // Check which qualifier this is
        if (Stricmp(token, (CONST_STRPTR)"SHIFT") == 0)
            qualifier |= IEQUALIFIER_LSHIFT;
        else if (Stricmp(token, (CONST_STRPTR)"LSHIFT") == 0)
            qualifier |= IEQUALIFIER_LSHIFT;
        else if (Stricmp(token, (CONST_STRPTR)"RSHIFT") == 0)
            qualifier |= IEQUALIFIER_RSHIFT;
        else if (Stricmp(token, (CONST_STRPTR)"CTRL") == 0)
            qualifier |= IEQUALIFIER_CONTROL;
        else if (Stricmp(token, (CONST_STRPTR)"ALT") == 0)
            qualifier |= IEQUALIFIER_LALT;
        else if (Stricmp(token, (CONST_STRPTR)"LALT") == 0)
            qualifier |= IEQUALIFIER_LALT;
        else if (Stricmp(token, (CONST_STRPTR)"RALT") == 0)
            qualifier |= IEQUALIFIER_RALT;
        else if (Stricmp(token, (CONST_STRPTR)"LAMIGA") == 0)
            qualifier |= IEQUALIFIER_LCOMMAND;
        else if (Stricmp(token, (CONST_STRPTR)"RAMIGA") == 0)
            qualifier |= IEQUALIFIER_RCOMMAND;

        // Move to the next token
        token = context;
    }

    return qualifier;
}

/*********************************************************************************************/

static UWORD ParseHexCode(STRPTR hexStr)
{
    UWORD code = 0;

    if (!hexStr)
        return 0;

    // Skip "0x" or "0X" prefix if present
    if (hexStr[0] == '0' && (hexStr[1] == 'x' || hexStr[1] == 'X'))
        hexStr += 2;

    // Parse hex digits
    while (*hexStr)
    {
        code <<= 4;
        if (*hexStr >= '0' && *hexStr <= '9')
            code |= (*hexStr - '0');
        else if (*hexStr >= 'a' && *hexStr <= 'f')
            code |= (*hexStr - 'a' + 10);
        else if (*hexStr >= 'A' && *hexStr <= 'F')
            code |= (*hexStr - 'A' + 10);
        else
            break; // Invalid hex digit

        hexStr++;
    }

    return code;
}

/*********************************************************************************************/

int main(void)
{
    struct InputSimContext ctx;
    IPTR args[NUM_ARGS];
    struct RDArgs *rdargs;
    BOOL retval = 0;

    D(bug("[InputSim] Starting\n"));

    // Initialize context
    ctx.inp_MsgPort = NULL;
    ctx.inp_IOReq = NULL;
    ctx.inp_DeviceOpen = FALSE;

    // Initialize args
    memset(args, 0, sizeof(args));

    // Parse arguments
    rdargs = ReadArgs((CONST_STRPTR)ARG_TEMPLATE, (SIPTR *)args, NULL);
    if (!rdargs)
    {
        D(bug("[InputSim] Failed to parse arguments\n"));
        Printf((CONST_STRPTR)"InputSim: Failed to parse arguments\n");
        retval = 1;
    }
    else
    {
        // Open input.device
        if (!InputSim_OpenDevice(&ctx))
        {
            D(bug("[InputSim] Failed to open input.device\n"));
            Printf((CONST_STRPTR)"InputSim: Failed to open input.device\n");
            retval = 1;
        }
        else
        {
            D(bug("[InputSim] input.device opened successfully\n"));

            // Handle CLICK action
            if (args[ARG_CLICK])
            {
                UWORD button = IECODE_LBUTTON; // Default to left button
                ULONG delay = 0;
                ULONG count = 1;

                if (args[ARG_BUTTON])
                {
                    button = ParseButton((STRPTR)args[ARG_BUTTON]);
                }

                if (args[ARG_DELAY])
                {
                    delay = *(SIPTR *)args[ARG_DELAY];
                }

                if (args[ARG_COUNT])
                {
                    count = *(SIPTR *)args[ARG_COUNT];
                    if (count == 0)
                        count = 1;
                }

                D(bug("[InputSim] Performing CLICK with button %s (0x%04x), delay=%lu ms, count=%lu\n",
                      GetButtonName(button), button, delay, count));
                Printf((CONST_STRPTR)"InputSim: Performing CLICK with button %s (0x%04x), delay=%lu ms, count=%lu\n",
                       GetButtonName(button), button, delay, count);

                ULONG i;
                for (i = 0; i < count; i++)
                {
                    if (i > 0 && delay > 0)
                    {
                        InputSim_Delay(delay);
                    }

                    if (!InputSim_MouseClick(&ctx, button))
                    {
                        D(bug("[InputSim] CLICK failed on iteration %lu\n", i));
                        retval = 1;
                        break;
                    }
                }

                if (retval == 0)
                {
                    D(bug("[InputSim] CLICK successful\n"));
                }
            }
            // Handle DOUBLECLICK action
            else if (args[ARG_DOUBLECLICK])
            {
                UWORD button = IECODE_LBUTTON; // Default to left button

                if (args[ARG_BUTTON])
                {
                    button = ParseButton((STRPTR)args[ARG_BUTTON]);
                }

                D(bug("[InputSim] Performing DOUBLECLICK with button %s (0x%04x)\n",
                      GetButtonName(button), button));
                Printf((CONST_STRPTR)"InputSim: Performing DOUBLECLICK with button %s (0x%04x)\n",
                       GetButtonName(button), button);

                // First click
                if (!InputSim_MouseClick(&ctx, button))
                {
                    D(bug("[InputSim] DOUBLECLICK first click failed\n"));
                    retval = 1;
                }
                else
                {
                    // Wait 300ms between clicks
                    InputSim_Delay(300);

                    // Second click
                    if (!InputSim_MouseClick(&ctx, button))
                    {
                        D(bug("[InputSim] DOUBLECLICK second click failed\n"));
                        retval = 1;
                    }
                    else
                    {
                        D(bug("[InputSim] DOUBLECLICK successful\n"));
                    }
                }
            }
            // Handle MOVE action
            else if (args[ARG_MOVE])
            {
                WORD dx = 0, dy = 0;

                if (args[ARG_X])
                {
                    dx = (WORD)*(SIPTR *)args[ARG_X];
                }
                if (args[ARG_Y])
                {
                    dy = (WORD)*(SIPTR *)args[ARG_Y];
                }

                D(bug("[InputSim] Performing MOVE X=%d Y=%d\n", dx, dy));
                Printf((CONST_STRPTR)"InputSim: Performing MOVE X=%d Y=%d\n", dx, dy);

                if (InputSim_MouseMove(&ctx, dx, dy))
                {
                    D(bug("[InputSim] MOVE successful\n"));
                }
                else
                {
                    D(bug("[InputSim] MOVE failed\n"));
                    retval = 1;
                }
            }
            // Handle MOVETO action
            else if (args[ARG_MOVETO])
            {
                WORD x = 0, y = 0;

                if (args[ARG_X])
                {
                    x = (WORD)*(SIPTR *)args[ARG_X];
                }
                if (args[ARG_Y])
                {
                    y = (WORD)*(SIPTR *)args[ARG_Y];
                }

                D(bug("[InputSim] Performing MOVETO X=%d Y=%d\n", x, y));
                Printf((CONST_STRPTR)"InputSim: Performing MOVETO X=%d Y=%d\n", x, y);

                if (InputSim_MouseMoveTo(&ctx, x, y))
                {
                    D(bug("[InputSim] MOVETO successful\n"));
                }
                else
                {
                    D(bug("[InputSim] MOVETO failed\n"));
                    retval = 1;
                }
            }
            else if (args[ARG_KEY])
            {
                UWORD code = 0;
                UWORD qual = 0;

                if (args[ARG_CODE])
                {
                    code = ParseHexCode((STRPTR)args[ARG_CODE]);
                }
                else
                {
                    D(bug("[InputSim] KEY requires CODE parameter\n"));
                    Printf((CONST_STRPTR)"InputSim: KEY requires CODE parameter\n");
                    retval = 1;
                }

                if (args[ARG_QUAL])
                {
                    qual = ParseQual((STRPTR)args[ARG_QUAL]);
                }

                if (retval == 0)
                {
                    D(bug("[InputSim] Performing KEY CODE=0x%02x QUAL=0x%04x\n", code, qual));
                    Printf((CONST_STRPTR)"InputSim: Performing KEY CODE=0x%02x QUAL=0x%04x\n", code, qual);

                    if (InputSim_KeyPress(&ctx, code, qual))
                    {
                        D(bug("[InputSim] KEY successful\n"));
                    }
                    else
                    {
                        D(bug("[InputSim] KEY failed\n"));
                        retval = 1;
                    }
                }
            }
            else if (args[ARG_KEYDOWN])
            {
                UWORD code = 0;
                UWORD qual = 0;

                if (args[ARG_CODE])
                {
                    code = ParseHexCode((STRPTR)args[ARG_CODE]);
                }
                else
                {
                    D(bug("[InputSim] KEYDOWN requires CODE parameter\n"));
                    Printf((CONST_STRPTR)"InputSim: KEYDOWN requires CODE parameter\n");
                    retval = 1;
                }

                if (args[ARG_QUAL])
                {
                    qual = ParseQual((STRPTR)args[ARG_QUAL]);
                }

                if (retval == 0)
                {
                    D(bug("[InputSim] Performing KEYDOWN CODE=0x%02x QUAL=0x%04x\n", code, qual));
                    Printf((CONST_STRPTR)"InputSim: Performing KEYDOWN CODE=0x%02x QUAL=0x%04x\n", code, qual);

                    if (InputSim_KeyDown(&ctx, code, qual))
                    {
                        D(bug("[InputSim] KEYDOWN successful\n"));
                    }
                    else
                    {
                        D(bug("[InputSim] KEYDOWN failed\n"));
                        retval = 1;
                    }
                }
            }
            else if (args[ARG_KEYUP])
            {
                UWORD code = 0;
                UWORD qual = 0;

                if (args[ARG_CODE])
                {
                    code = ParseHexCode((STRPTR)args[ARG_CODE]);
                }
                else
                {
                    D(bug("[InputSim] KEYUP requires CODE parameter\n"));
                    Printf((CONST_STRPTR)"InputSim: KEYUP requires CODE parameter\n");
                    retval = 1;
                }

                if (args[ARG_QUAL])
                {
                    qual = ParseQual((STRPTR)args[ARG_QUAL]);
                }

                if (retval == 0)
                {
                    D(bug("[InputSim] Performing KEYUP CODE=0x%02x QUAL=0x%04x\n", code, qual));
                    Printf((CONST_STRPTR)"InputSim: Performing KEYUP CODE=0x%02x QUAL=0x%04x\n", code, qual);

                    if (InputSim_KeyUp(&ctx, code, qual))
                    {
                        D(bug("[InputSim] KEYUP successful\n"));
                    }
                    else
                    {
                        D(bug("[InputSim] KEYUP failed\n"));
                        retval = 1;
                    }
                }
            }
            else if (args[ARG_TYPE])
            {
                STRPTR text = NULL;

                if (args[ARG_TEXT])
                {
                    text = (STRPTR)args[ARG_TEXT];
                }
                else
                {
                    D(bug("[InputSim] TYPE requires TEXT parameter\n"));
                    Printf((CONST_STRPTR)"InputSim: TYPE requires TEXT parameter\n");
                    retval = 1;
                }

                if (retval == 0)
                {
                    D(bug("[InputSim] Performing TYPE TEXT='%s'\n", text));
                    Printf((CONST_STRPTR)"InputSim: Performing TYPE TEXT='%s'\n", text);

                    if (InputSim_TypeText(&ctx, text))
                    {
                        D(bug("[InputSim] TYPE successful\n"));
                    }
                    else
                    {
                        D(bug("[InputSim] TYPE failed\n"));
                        retval = 1;
                    }
                }
            }
            else if (args[ARG_WHEEL])
            {
                D(bug("[InputSim] WHEEL action not implemented yet\n"));
                Printf((CONST_STRPTR)"InputSim: WHEEL action not implemented yet\n");
            }
            else
            {
                D(bug("[InputSim] No action specified\n"));
                Printf((CONST_STRPTR)"InputSim: No action specified. Use CLICK, MOVE, MOVETO, KEY, KEYDOWN, KEYUP, TYPE, or WHEEL\n");
            }

            // Close device
            InputSim_CloseDevice(&ctx);
        }

        // Free arguments
        FreeArgs(rdargs);
    }

    D(bug("[InputSim] Exiting with code %d\n", retval));

    return retval;
}

/*********************************************************************************************/