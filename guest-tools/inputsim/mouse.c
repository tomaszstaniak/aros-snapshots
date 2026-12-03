/*
    Copyright (C) 1995-2025, The AROS Development Team. All rights reserved.
*/

/*********************************************************************************************/

#include "input_sim.h"
#include <intuition/intuition.h>
#include <proto/intuition.h>

/*********************************************************************************************/

BOOL InputSim_MouseMove(struct InputSimContext *ctx, WORD dx, WORD dy)
{
    struct InputEvent event;

    D(bug("[InputSim] InputSim_MouseMove(dx=%d, dy=%d)\n", dx, dy));

    event.ie_Class = IECLASS_RAWMOUSE;
    event.ie_SubClass = 0;
    event.ie_Code = IECODE_NOBUTTON;
    event.ie_Qualifier = IEQUALIFIER_RELATIVEMOUSE;
    event.ie_NextEvent = NULL;
    event.ie_X = dx;
    event.ie_Y = dy;

    return InputSim_SendEvent(ctx, &event);
}

/*********************************************************************************************/

BOOL InputSim_MouseMoveTo(struct InputSimContext *ctx, WORD x, WORD y)
{
    struct InputEvent event;
    struct IEPointerPixel pixelPos;
    struct Screen *screen;

    D(bug("[InputSim] InputSim_MouseMoveTo(x=%d, y=%d)\n", x, y));

    // Get the default public screen
    screen = LockPubScreen(NULL);
    if (!screen)
    {
        D(bug("[InputSim] Failed to lock public screen\n"));
        return FALSE;
    }

    pixelPos.iepp_Screen = screen;
    pixelPos.iepp_Position.X = x;
    pixelPos.iepp_Position.Y = y;

    event.ie_Class = IECLASS_NEWPOINTERPOS;
    event.ie_SubClass = IESUBCLASS_PIXEL;
    event.ie_Code = IECODE_NOBUTTON;
    event.ie_Qualifier = 0;
    event.ie_NextEvent = NULL;
    event.ie_EventAddress = &pixelPos;

    BOOL result = InputSim_SendEvent(ctx, &event);

    // Unlock the screen
    UnlockPubScreen(NULL, screen);

    return result;
}

/*********************************************************************************************/

BOOL InputSim_MouseClick(struct InputSimContext *ctx, UWORD button)
{
    struct InputEvent event;
    UWORD qualifier = 0;

    D(bug("[InputSim] InputSim_MouseClick(button=0x%04x)\n", button));

    // Set qualifier based on button type
    switch (button)
    {
        case IECODE_LBUTTON:
            qualifier = IEQUALIFIER_LEFTBUTTON;
            break;
        case IECODE_RBUTTON:
            qualifier = IEQUALIFIER_RBUTTON;
            break;
        case IECODE_MBUTTON:
            qualifier = IEQUALIFIER_MIDBUTTON;
            break;
        default:
            qualifier = IEQUALIFIER_LEFTBUTTON;
            break;
    }

    // Button down
    event.ie_Class = IECLASS_RAWMOUSE;
    event.ie_SubClass = 0;
    event.ie_Code = button;
    event.ie_Qualifier = qualifier;
    event.ie_NextEvent = NULL;
    event.ie_X = 0;
    event.ie_Y = 0;

    if (!InputSim_SendEvent(ctx, &event))
        return FALSE;

    // Button up
    event.ie_Code = button | IECODE_UP_PREFIX;
    event.ie_Qualifier = 0;

    return InputSim_SendEvent(ctx, &event);
}

/*********************************************************************************************/