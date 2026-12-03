/*
    Copyright (C) 1995-2025, The AROS Development Team. All rights reserved.
*/

/*********************************************************************************************/

#include "input_sim.h"

/*********************************************************************************************/

BOOL InputSim_SendEvent(struct InputSimContext *ctx, struct InputEvent *event)
{
    D(bug("[InputSim] InputSim_SendEvent()\n"));

    if (!ctx->inp_DeviceOpen)
    {
        D(bug("[InputSim] Device not open\n"));
        return FALSE;
    }

    ctx->inp_IOReq->io_Command = IND_WRITEEVENT;
    ctx->inp_IOReq->io_Data = event;
    ctx->inp_IOReq->io_Length = sizeof(struct InputEvent);

    if (DoIO((struct IORequest *)ctx->inp_IOReq) != 0)
    {
        D(bug("[InputSim] Failed to send event\n"));
        return FALSE;
    }

    D(bug("[InputSim] Event sent successfully\n"));
    return TRUE;
}

/*********************************************************************************************/