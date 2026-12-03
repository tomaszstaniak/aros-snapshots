#ifndef _INPUT_SIM_H_
#define _INPUT_SIM_H_

/*
    Copyright (C) 1995-2025, The AROS Development Team. All rights reserved.
*/

/*********************************************************************************************/

#define DEBUG 0
#include <aros/debug.h>

/*********************************************************************************************/

#include <exec/types.h>
#include <exec/memory.h>
#include <exec/io.h>
#include <devices/input.h>
#include <devices/inputevent.h>
#include <devices/rawkeycodes.h>
#include <proto/exec.h>
#include <proto/dos.h>
#include <proto/intuition.h>
#include <proto/utility.h>

/*********************************************************************************************/

#define VERSION "$VER: InputSim 1.0 (31.07.2026) AROS Dev Team"

/*********************************************************************************************/

struct InputSimContext
{
    struct MsgPort      *inp_MsgPort;
    struct IOStdReq     *inp_IOReq;
    BOOL                 inp_DeviceOpen;
};

/*********************************************************************************************/

/* utils.c */
BOOL InputSim_OpenDevice(struct InputSimContext *ctx);
VOID InputSim_CloseDevice(struct InputSimContext *ctx);
BOOL InputSim_Delay(ULONG milliseconds);

/* events.c */
BOOL InputSim_SendEvent(struct InputSimContext *ctx, struct InputEvent *event);

/* keyboard.c */
BOOL InputSim_KeyDown(struct InputSimContext *ctx, UWORD code, UWORD qual);
BOOL InputSim_KeyUp(struct InputSimContext *ctx, UWORD code, UWORD qual);
BOOL InputSim_KeyPress(struct InputSimContext *ctx, UWORD code, UWORD qual);
BOOL InputSim_TypeText(struct InputSimContext *ctx, STRPTR text);

/* mouse.c */
BOOL InputSim_MouseMove(struct InputSimContext *ctx, WORD dx, WORD dy);
BOOL InputSim_MouseMoveTo(struct InputSimContext *ctx, WORD x, WORD y);
BOOL InputSim_MouseClick(struct InputSimContext *ctx, UWORD button);

/*********************************************************************************************/

#endif /* _INPUT_SIM_H_ */