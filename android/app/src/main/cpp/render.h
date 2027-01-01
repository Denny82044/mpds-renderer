#pragma once
#include <string>
#include <stdint.h>

struct Listener {
    virtual void frame() = 0;                          // a picture for the video is ready
    virtual void say(const char* text, int percent) = 0;
};

// Plays the first run in `replay`; sound goes to `wav`. Returns "" or what went wrong.
std::string render_run(const char* rom, const char* save, const char* replay, const char* cache, const char* wav,
                       const int* chars, int detail, Listener& out, std::string* result);

// The current picture, `scale` times the size, as the three planes a video encoder takes
void fill_yuv(int width, int scale, uint8_t* y, int yRow, int yStep, uint8_t* u, int uRow, int uStep, uint8_t* v, int vRow, int vStep);
