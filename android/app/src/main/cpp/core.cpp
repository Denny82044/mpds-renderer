// The DeSmuME core with no window, sound card or controller: what the Android app drives.
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <map>
#include "NDSSystem.h"
#include "GPU.h"
#include "SPU.h"
#include "MMU.h"
#include "mem.h"
#include "rasterize.h"
#include "render3D.h"
#include "mc.h"
#include "movie.h"
#include "core.h"

volatile bool execute = false;
SoundInterface_struct *SNDCoreList[] = { &SNDDummy, NULL };
GPU3DInterface *core3DList[] = { &gpu3DNull, &gpu3DRasterize, NULL };

bool core_open(const char* rom, const char* save)
{
    static bool started = false;
    if (!started) {
        const long cores = sysconf(_SC_NPROCESSORS_ONLN);
        CommonSettings.num_cores = cores > 4 ? 4 : (cores < 1 ? 1 : (int)cores); // lets the 3D use several
        NDS_Init();
        SPU_ChangeSoundCore(SNDCORE_DUMMY, 735 * 4);
        SPU_SetSynchMode(0, 0);
        GPU->Change3DRendererByID(RENDERID_SOFTRASTERIZER);
        started = true;
    }
    if (NDS_LoadROM(rom) < 0) return false;
    if (!MMU_new.backupDevice.importData(save, 0)) return false;
    NDS_Reset();
    execute = true;
    return true;
}

void core_frames(int n)
{
    for (int i = 0; i < n; i++) {
        NDS_beginProcessingInput();
        FCEUMOV_AddInputState();
        NDS_endProcessingInput();
        NDS_exec<false>();
        SPU_Emulate_user();
    }
}

void core_keys(int k) // bits: A B Select Start Right Left Up Down R L X Y
{
#define K(n) (((k) >> (n)) & 1)
    NDS_setPad(K(4), K(5), K(7), K(6), K(2), K(3), K(1), K(0), K(11), K(10), K(9), K(8), false, false);
}

void core_touch(int x, int y) { NDS_setTouchPos(x, y); }
void core_release() { NDS_releaseTouch(); }

static u8* at(u32 address) { return &MMU.MAIN_MEM[address & _MMU_MAIN_MEM_MASK]; }
unsigned core_read16(unsigned a) { return at(a)[0] | (at(a)[1] << 8); }
unsigned core_read32(unsigned a) { return core_read16(a) | (core_read16(a + 2) << 16); }
void core_write8(unsigned a, unsigned v) { *at(a) = (u8)v; }
void core_write16(unsigned a, unsigned v) { at(a)[0] = (u8)v; at(a)[1] = (u8)(v >> 8); }

// Both screens, top above bottom: 256 x 384 pixels as 0xAARRGGBB
void core_picture(int* out)
{
    const u16* src = GPU->GetDisplayInfo().masterNativeBuffer16;
    for (int i = 0; i < 256 * 384; i++) {
        const u16 c = src[i];
        const int r = (c & 31) << 3, g = ((c >> 5) & 31) << 3, b = ((c >> 10) & 31) << 3;
        out[i] = 0xFF000000 | (r << 16) | (g << 8) | b;
    }
}
