// Settings-file hooks that the full Windows program normally provides
#include <windows.h>
#include <string>
char IniName[MAX_PATH] = "";
wchar_t IniNameW[MAX_PATH] = L"";
std::string _hack_alternateModulePathUtf8;
bool GetPrivateProfileBool(const char*, const char*, bool def, const char*) { return def; }
int WritePrivateProfileInt(char*, char*, int, char*) { return 1; }

// No microphone: the same do-nothing behaviour DeSmuME uses without one
#include "types.h"
#include "emufile.h"
#include "mic.h"
void Mic_DoNoise(BOOL) {}
BOOL Mic_Init(void) { return TRUE; }
void Mic_Reset(void) {}
void Mic_DeInit(void) {}
u8 Mic_ReadSample(void) { return 0; }
void mic_savestate(EMUFILE &os) { os.write_32LE(-1); }
bool mic_loadstate(EMUFILE &is, int size) { is.fseek(size, SEEK_CUR); return true; }
