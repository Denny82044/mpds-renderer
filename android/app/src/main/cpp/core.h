#pragma once
bool core_open(const char* rom, const char* save);
void core_frames(int n);
void core_keys(int mask);
void core_touch(int x, int y);
void core_release();
unsigned core_read16(unsigned address);
unsigned core_read32(unsigned address);
void core_write8(unsigned address, unsigned value);
void core_write16(unsigned address, unsigned value);
void core_picture(int* out);
