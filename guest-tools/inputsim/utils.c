/*
    Copyright (C) 1995-2025, The AROS Development Team. All rights reserved.
*/

/*********************************************************************************************/

#include "input_sim.h"
#include <devices/timer.h>
#include <proto/timer.h>

/*********************************************************************************************/

BOOL InputSim_OpenDevice(struct InputSimContext *ctx)
{
    D(bug("[InputSim] InputSim_OpenDevice()\n"));

    ctx->inp_MsgPort = CreateMsgPort();
    if (!ctx->inp_MsgPort)
    {
        D(bug("[InputSim] Failed to create message port\n"));
        return FALSE;
    }

    ctx->inp_IOReq = (struct IOStdReq *)CreateIORequest(ctx->inp_MsgPort, sizeof(struct IOStdReq));
    if (!ctx->inp_IOReq)
    {
        D(bug("[InputSim] Failed to create IO request\n"));
        DeleteMsgPort(ctx->inp_MsgPort);
        ctx->inp_MsgPort = NULL;
        return FALSE;
    }

    if (OpenDevice((CONST_STRPTR)"input.device", 0, (struct IORequest *)ctx->inp_IOReq, 0) != 0)
    {
        D(bug("[InputSim] Failed to open input.device\n"));
        DeleteIORequest((struct IORequest *)ctx->inp_IOReq);
        DeleteMsgPort(ctx->inp_MsgPort);
        ctx->inp_IOReq = NULL;
        ctx->inp_MsgPort = NULL;
        return FALSE;
    }

    ctx->inp_DeviceOpen = TRUE;
    D(bug("[InputSim] input.device opened successfully\n"));

    return TRUE;
}

/*********************************************************************************************/

VOID InputSim_CloseDevice(struct InputSimContext *ctx)
{
    D(bug("[InputSim] InputSim_CloseDevice()\n"));

    if (ctx->inp_DeviceOpen)
    {
        CloseDevice((struct IORequest *)ctx->inp_IOReq);
        ctx->inp_DeviceOpen = FALSE;
    }

    if (ctx->inp_IOReq)
    {
        DeleteIORequest((struct IORequest *)ctx->inp_IOReq);
        ctx->inp_IOReq = NULL;
    }

    if (ctx->inp_MsgPort)
    {
        DeleteMsgPort(ctx->inp_MsgPort);
        ctx->inp_MsgPort = NULL;
    }
}

/*********************************************************************************************/

BOOL InputSim_Delay(ULONG milliseconds)
{
    struct MsgPort *timerPort;
    struct timerequest *timerReq;
    struct Device *TimerBase;

    D(bug("[InputSim] InputSim_Delay(%lu ms)\n", milliseconds));

    if (milliseconds == 0)
        return TRUE;

    timerPort = CreateMsgPort();
    if (!timerPort)
    {
        D(bug("[InputSim] Failed to create timer message port\n"));
        return FALSE;
    }

    timerReq = (struct timerequest *)CreateIORequest(timerPort, sizeof(struct timerequest));
    if (!timerReq)
    {
        D(bug("[InputSim] Failed to create timer IO request\n"));
        DeleteMsgPort(timerPort);
        return FALSE;
    }

    if (OpenDevice((CONST_STRPTR)"timer.device", UNIT_MICROHZ, (struct IORequest *)timerReq, 0) != 0)
    {
        D(bug("[InputSim] Failed to open timer.device\n"));
        DeleteIORequest((struct IORequest *)timerReq);
        DeleteMsgPort(timerPort);
        return FALSE;
    }

    TimerBase = (struct Device *)timerReq->tr_node.io_Device;

    // Convert milliseconds to microseconds
    timerReq->tr_node.io_Command = TR_ADDREQUEST;
    timerReq->tr_time.tv_secs = milliseconds / 1000;
    timerReq->tr_time.tv_micro = (milliseconds % 1000) * 1000;

    DoIO((struct IORequest *)timerReq);

    CloseDevice((struct IORequest *)timerReq);
    DeleteIORequest((struct IORequest *)timerReq);
    DeleteMsgPort(timerPort);

    return TRUE;
}

/*********************************************************************************************/