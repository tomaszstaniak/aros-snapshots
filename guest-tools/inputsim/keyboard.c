/*
    Copyright (C) 1995-2025, The AROS Development Team. All rights reserved.
*/

/*********************************************************************************************/

#include "input_sim.h"

/*********************************************************************************************/

// ASCII to raw key code mapping
// Based on standard US keyboard layout
static const struct {
    UBYTE ascii;
    UBYTE keycode;
    UBYTE qualifier;
} ascii_to_rawkey[] = {
    // Letters A-Z
    {'A', 0x20, IEQUALIFIER_LSHIFT},
    {'B', 0x35, IEQUALIFIER_LSHIFT},
    {'C', 0x33, IEQUALIFIER_LSHIFT},
    {'D', 0x22, IEQUALIFIER_LSHIFT},
    {'E', 0x12, IEQUALIFIER_LSHIFT},
    {'F', 0x23, IEQUALIFIER_LSHIFT},
    {'G', 0x24, IEQUALIFIER_LSHIFT},
    {'H', 0x25, IEQUALIFIER_LSHIFT},
    {'I', 0x17, IEQUALIFIER_LSHIFT},
    {'J', 0x26, IEQUALIFIER_LSHIFT},
    {'K', 0x27, IEQUALIFIER_LSHIFT},
    {'L', 0x28, IEQUALIFIER_LSHIFT},
    {'M', 0x37, IEQUALIFIER_LSHIFT},
    {'N', 0x36, IEQUALIFIER_LSHIFT},
    {'O', 0x18, IEQUALIFIER_LSHIFT},
    {'P', 0x19, IEQUALIFIER_LSHIFT},
    {'Q', 0x10, IEQUALIFIER_LSHIFT},
    {'R', 0x13, IEQUALIFIER_LSHIFT},
    {'S', 0x21, IEQUALIFIER_LSHIFT},
    {'T', 0x14, IEQUALIFIER_LSHIFT},
    {'U', 0x16, IEQUALIFIER_LSHIFT},
    {'V', 0x34, IEQUALIFIER_LSHIFT},
    {'W', 0x11, IEQUALIFIER_LSHIFT},
    {'X', 0x32, IEQUALIFIER_LSHIFT},
    {'Y', 0x15, IEQUALIFIER_LSHIFT},
    {'Z', 0x31, IEQUALIFIER_LSHIFT},

    // Lowercase letters a-z
    {'a', 0x20, 0},
    {'b', 0x35, 0},
    {'c', 0x33, 0},
    {'d', 0x22, 0},
    {'e', 0x12, 0},
    {'f', 0x23, 0},
    {'g', 0x24, 0},
    {'h', 0x25, 0},
    {'i', 0x17, 0},
    {'j', 0x26, 0},
    {'k', 0x27, 0},
    {'l', 0x28, 0},
    {'m', 0x37, 0},
    {'n', 0x36, 0},
    {'o', 0x18, 0},
    {'p', 0x19, 0},
    {'q', 0x10, 0},
    {'r', 0x13, 0},
    {'s', 0x21, 0},
    {'t', 0x14, 0},
    {'u', 0x16, 0},
    {'v', 0x34, 0},
    {'w', 0x11, 0},
    {'x', 0x32, 0},
    {'y', 0x15, 0},
    {'z', 0x31, 0},

    // Numbers
    {'0', 0x0A, 0},
    {'1', 0x01, 0},
    {'2', 0x02, 0},
    {'3', 0x03, 0},
    {'4', 0x04, 0},
    {'5', 0x05, 0},
    {'6', 0x06, 0},
    {'7', 0x07, 0},
    {'8', 0x08, 0},
    {'9', 0x09, 0},

    // Special characters
    {' ', 0x40, 0},           // Space
    {'-', 0x0B, 0},           // Minus
    {'=', 0x0C, 0},           // Equals
    {'[', 0x1A, 0},           // Left bracket
    {']', 0x1B, 0},           // Right bracket
    {';', 0x29, 0},           // Semicolon
    {'\'', 0x2A, 0},          // Apostrophe
    {'`', 0x00, 0},           // Backtick
    {'\\', 0x0D, 0},          // Backslash
    {',', 0x38, 0},           // Comma
    {'.', 0x39, 0},           // Period
    {'/', 0x3A, 0},           // Slash

    // Shifted special characters
    {'!', 0x01, IEQUALIFIER_LSHIFT},    // Shift+1
    {'@', 0x02, IEQUALIFIER_LSHIFT},    // Shift+2
    {'#', 0x03, IEQUALIFIER_LSHIFT},    // Shift+3
    {'$', 0x04, IEQUALIFIER_LSHIFT},    // Shift+4
    {'%', 0x05, IEQUALIFIER_LSHIFT},    // Shift+5
    {'^', 0x06, IEQUALIFIER_LSHIFT},    // Shift+6
    {'&', 0x07, IEQUALIFIER_LSHIFT},    // Shift+7
    {'*', 0x08, IEQUALIFIER_LSHIFT},    // Shift+8
    {'(', 0x09, IEQUALIFIER_LSHIFT},    // Shift+9
    {')', 0x0A, IEQUALIFIER_LSHIFT},    // Shift+0
    {'_', 0x0B, IEQUALIFIER_LSHIFT},    // Shift+-
    {'+', 0x0C, IEQUALIFIER_LSHIFT},    // Shift+=
    {'{', 0x1A, IEQUALIFIER_LSHIFT},    // Shift+[
    {'}', 0x1B, IEQUALIFIER_LSHIFT},    // Shift+]
    {':', 0x29, IEQUALIFIER_LSHIFT},    // Shift+;
    {'"', 0x2A, IEQUALIFIER_LSHIFT},    // Shift+'
    {'~', 0x00, IEQUALIFIER_LSHIFT},    // Shift+`
    {'|', 0x0D, IEQUALIFIER_LSHIFT},    // Shift+backslash
    {'<', 0x38, IEQUALIFIER_LSHIFT},    // Shift+,
    {'>', 0x39, IEQUALIFIER_LSHIFT},    // Shift+.
    {'?', 0x3A, IEQUALIFIER_LSHIFT},    // Shift+/

    // End marker
    {0, 0, 0}
};

/*********************************************************************************************/

BOOL InputSim_KeyDown(struct InputSimContext *ctx, UWORD code, UWORD qual)
{
    struct InputEvent event;

    D(bug("[InputSim] InputSim_KeyDown(code=0x%02x, qual=0x%04x)\n", code, qual));

    event.ie_Class = IECLASS_RAWKEY;
    event.ie_SubClass = 0;
    event.ie_Code = code;
    event.ie_Qualifier = qual;
    event.ie_NextEvent = NULL;
    event.ie_X = 0;
    event.ie_Y = 0;

    return InputSim_SendEvent(ctx, &event);
}

/*********************************************************************************************/

BOOL InputSim_KeyUp(struct InputSimContext *ctx, UWORD code, UWORD qual)
{
    struct InputEvent event;

    D(bug("[InputSim] InputSim_KeyUp(code=0x%02x, qual=0x%04x)\n", code, qual));

    event.ie_Class = IECLASS_RAWKEY;
    event.ie_SubClass = 0;
    event.ie_Code = code | IECODE_UP_PREFIX;
    event.ie_Qualifier = qual;
    event.ie_NextEvent = NULL;
    event.ie_X = 0;
    event.ie_Y = 0;

    return InputSim_SendEvent(ctx, &event);
}

/*********************************************************************************************/

BOOL InputSim_KeyPress(struct InputSimContext *ctx, UWORD code, UWORD qual)
{
    D(bug("[InputSim] InputSim_KeyPress(code=0x%02x, qual=0x%04x)\n", code, qual));

    if (!InputSim_KeyDown(ctx, code, qual))
        return FALSE;

    return InputSim_KeyUp(ctx, code, qual);
}

/*********************************************************************************************/

BOOL InputSim_TypeText(struct InputSimContext *ctx, STRPTR text)
{
    ULONG i;

    D(bug("[InputSim] InputSim_TypeText(text='%s')\n", text));

    if (!text)
        return FALSE;

    for (i = 0; text[i] != '\0'; i++)
    {
        UBYTE ch = text[i];
        UBYTE keycode = 0;
        UBYTE qualifier = 0;
        BOOL found = FALSE;

        // Look up the character in the mapping table
        ULONG j;
        for (j = 0; ascii_to_rawkey[j].ascii != 0; j++)
        {
            if (ascii_to_rawkey[j].ascii == ch)
            {
                keycode = ascii_to_rawkey[j].keycode;
                qualifier = ascii_to_rawkey[j].qualifier;
                found = TRUE;
                break;
            }
        }

        if (!found)
        {
            D(bug("[InputSim] Character '%c' (0x%02x) not supported\n", ch, ch));
            continue;
        }

        D(bug("[InputSim] Typing character '%c' (keycode=0x%02x, qual=0x%04x)\n",
              ch, keycode, qualifier));

        if (!InputSim_KeyPress(ctx, keycode, qualifier))
            return FALSE;
    }

    return TRUE;
}

/*********************************************************************************************/