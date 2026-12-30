#include <stdio.h>
#include <unistd.h>
#include <stdlib.h>
#include <vector>
#include "render.h"
static FILE* video;
static int S = 3, W = 768, H = 1152;
struct T : Listener {
    std::vector<uint8_t> b = std::vector<uint8_t>((1024 * 1536) * 3 / 2);
    void frame() override {
        uint8_t* u = &b[W * H];
        fill_yuv(S, &b[0], W, 1, u, W / 2, 1, u + W * H / 4, W / 2, 1);
        fwrite(b.data(), 1, W * H * 3 / 2, video);
    }
    void say(const char* t, int p) override { fprintf(stderr, "%d%% %s\n", p, t); }
};
int main(int, char** a) { int detail = atoi(a[6]); S = detail == 4 ? 4 : 3; W = 256 * S; H = 192 * 2 * S; int who[4] = { atoi(a[7]), atoi(a[8]), 2, 3 }; video = fdopen(dup(1), "wb"); dup2(2, 1); T t; std::string r; std::string e = render_run(a[1], a[2], a[3], a[4], a[5], who, detail, t, &r); fprintf(stderr, "END [%s] %s\n", e.c_str(), r.c_str()); fflush(0); _exit(0); }
