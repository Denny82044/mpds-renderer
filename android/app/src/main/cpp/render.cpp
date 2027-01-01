// The phone's version of the PC renderer (mpds_render.py): work the menus, find the start
// of the round, then play the recorded presses and scores back frame by frame.
#include <stdio.h>
#include <string.h>
#include <vector>
#include <map>
#include <unistd.h>
#include "NDSSystem.h"
#include "GPU.h"
#include "SPU.h"
#include "MMU.h"
#include "armcpu.h"
#include "saves.h"
#include "frontend/interface/interface.h"
#include "core.h"
#include "render.h"

static const unsigned PENDING = 0x02002542, COM_DECIDES = 0x0215DDD4, RECORD = 0x0214D434;
static const int A = 1, START = 8, DOWN = 128;   // bits for core_keys
static const char* NAMES[] = { "Mario", "Luigi", "Wario", "Yoshi", "Peach", "Daisy", "Waluigi", "Toad" };

static const int PAUSE_MIN = 15;  // video frames the round timer must stand still to count as a pause
static const double FRAME_RATE = 33513982.0 / 560190.0;
static int pausedFrames;          // while above 0, fill_yuv writes PAUSED over the picture

static Listener* listener;
static int menuFrames;
static int picture[256 * 384];

// ---- the run ----
struct Run {
    int final = 0, players = 2, chars[4] = { 0, 1, 2, 3 }, width = 6, first = 1;
    bool lead = true;
    std::vector<std::vector<uint16_t>> samples;
};

static uint32_t le32(const uint8_t* p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }

static std::string read_run(const char* path, Run& run)
{
    FILE* f = fopen(path, "rb");
    if (!f) return "Could not open the replay.";
    std::vector<uint8_t> d(16 + 4095 * 16);
    d.resize(fread(d.data(), 1, d.size(), f));
    fclose(f);
    if (d.size() < 16 || (memcmp(d.data(), "MPRP", 4) && memcmp(d.data(), "MPR2", 4) && memcmp(d.data(), "MPR3", 4)))
        return "That file is not a replay. Choose a replay.mprp.";
    const uint32_t count = le32(&d[4]), info = le32(&d[12]);
    run.width = d[3] == '3' ? 8 : 6;
    run.lead = d[3] != 'P';
    run.final = info & 0xFFFF;
    if (info & (1u << 31)) run.players = 4;
    if (info & (1u << 24)) {
        const int shifts[] = { 16, 20, 25, 28 };
        for (int i = 0; i < run.players; i++) run.chars[i] = (info >> shifts[i]) & 7;
    }
    if (count < 2 || count > 4095 || d.size() < 16 + count * run.width * 2) return "That replay is damaged.";
    for (uint32_t i = 0; i < count; i++) {
        std::vector<uint16_t> s(8, 0);
        for (int k = 0; k < run.width; k++) s[k] = d[16 + (i * run.width + k) * 2] | (d[17 + (i * run.width + k) * 2] << 8);
        if (s[4] == 0x8000 && !run.samples.empty()) {  // a long wait, counted by the recorder
            std::vector<uint16_t> before = run.samples.back(), same = s;
            same[4] = 0; same[5] = before[5]; same[6] = before[6]; same[7] = before[7];
            run.samples.insert(run.samples.end(), s[6] | ((uint32_t)s[7] << 16), same);
        } else run.samples.push_back(s);
    }
    for (uint32_t i = 1; i < run.samples.size(); i++)
        if (run.samples[i - 1][0] == 599 && run.samples[i][0] > 500 && run.samples[i][0] < 599) { run.first = i; break; }
    return "";
}

// Cut out the frames where the round was paused (the timer stood still), and note
// how many there were before each sample that is left
static std::map<int, int> take_out_pauses(Run& run)
{
    std::map<int, int> pauses;
    std::vector<std::vector<uint16_t>> kept(run.samples.begin(), run.samples.begin() + run.first + 1);
    const int count = run.samples.size();
    for (int i = run.first + 1; i < count;) {
        const int timer = run.samples[i - 1][0];
        int n = 0;
        if (timer > 0 && timer < 599)
            while (i + n < count && run.samples[i + n][0] == timer && !run.samples[i + n][1]) n++;
        if (n >= PAUSE_MIN) { pauses[kept.size()] = n; i += n; }
        else if (n) {  // the console dropped a frame, which the emulator will not: merge them
            for (; n; n--, i++) {
                const int presses = kept.back()[4] + run.samples[i][4];
                kept.back() = run.samples[i];
                kept.back()[4] = presses < 255 ? presses : 255;
            }
        } else kept.push_back(run.samples[i++]);
    }
    run.samples.swap(kept);
    return pauses;
}

// The recorder's mod code, near the start of the game, points at its own variables
static bool has_1080hz_mod(const char* rom)
{
    std::vector<uint8_t> d(0x2000);
    FILE* f = fopen(rom, "rb");
    if (!f) return false;
    const bool read = fseek(f, 0x6000, SEEK_SET) == 0 && fread(d.data(), 1, d.size(), f) == d.size();
    fclose(f);
    for (size_t i = 0; read && i + 4 <= d.size(); i += 4)
        if (le32(&d[i]) == PENDING - 2) return true;
    return false;
}

// ---- the PAUSED lettering: 5x7 dots, one row per byte ----
static bool dot(const char* text, int size, double top, double x, double y)
{
    static const char* LETTERS = "PAUSED0123456789:.FRM";
    static const uint8_t ROWS[][7] = {
        {30,17,17,30,16,16,16}, {14,17,17,31,17,17,17}, {17,17,17,17,17,17,14}, {15,16,16,14,1,1,30},
        {31,16,16,30,16,16,31}, {30,17,17,17,17,17,30}, {14,17,19,21,25,17,14}, {4,12,4,4,4,4,14},
        {14,17,1,2,4,8,31}, {30,1,1,14,1,1,30}, {2,6,10,18,31,2,2}, {31,16,30,1,1,17,14},
        {6,8,16,30,17,17,14}, {31,1,2,4,8,8,8}, {14,17,17,14,17,17,14}, {14,17,17,15,1,2,12},
        {0,4,4,0,4,4,0}, {0,0,0,0,0,12,12},
        {31,16,16,30,16,16,16}, {30,17,17,30,20,18,17}, {17,27,21,21,17,17,17} };
    const int length = strlen(text);
    const double left = 128 - (length * 6 - 1) * size / 2.0;
    if (x < left || y < top) return false;
    const int column = (int)((x - left) / size), row = (int)((y - top) / size);
    if (row >= 7 || column >= length * 6 - 1 || column % 6 == 5) return false;
    const char* found = strchr(LETTERS, text[column / 6]);
    return found && ((ROWS[found - LETTERS][row] >> (4 - column % 6)) & 1);
}

// White lettering with a black edge: how long the game's pause menu has been up
static int paused_colour(int c, const char* text, double x, double y)
{
    if (y < 136 || y > 158) return c;
    if (dot(text, 2, 140, x, y)) return 0xFFFFFF;
    for (int dy = -1; dy <= 1; dy++)
        for (int dx = -1; dx <= 1; dx++)
            if (dot(text, 2, 140, x + dx, y + dy)) return 0;
    return c;
}

// ---- the game ----
static void frames(int n)
{
    for (int i = 0; i < n; i++) {
        core_frames(1);
        if (++menuFrames % 120 == 0)
            listener->say("Working the menus...", menuFrames > 4600 ? 45 : menuFrames * 45 / 4600);
    }
}
static void press(int key, int wait) { core_keys(key); frames(4); core_keys(0); frames(wait); }
static void touch(int x, int y) { core_touch(x, y); frames(6); core_release(); frames(90); }

static bool ok_lit()  // is the OK button white rather than greyed out?
{
    core_picture(picture);
    long sum = 0;
    for (int y = 192 + 172; y < 192 + 189; y++)
        for (int x = 196; x < 240; x++) {
            const int c = picture[y * 256 + x];
            sum += (((c >> 16) & 255) * 299 + ((c >> 8) & 255) * 587 + (c & 255) * 114) / 1000;
        }
    return sum / (44 * 17) > 160;
}

static void boot(const Run& run)
{
    frames(600);
    press(START, 200);
    for (int i = 0; i < 3; i++) press(A, 200);             // title, then save file 1
    core_write8(0x0214CD7E, core_read16(0x0214CD7E) | 2);  // make sure the minigame is unlocked
    touch(208, 58); frames(110);                           // Minigame Mode
    touch(218, 180); frames(110);
    press(A, 200); press(A, 200); press(A, 300);           // Free Play
    if (run.players == 4) { touch(190, 75); frames(160); touch(218, 180); frames(400); }
    else { press(A, 300); press(A, 400); }
    // you, OK, then every COM, OK
    for (int group = 0; group < 2; group++) {
        int x = 0, y = 0;
        for (int i = group ? 1 : 0; i < (group ? run.players : 1); i++) {
            x = 78 + 90 * (run.chars[i] / 4);
            y = 36 + 30 * (run.chars[i] % 4);
            touch(x, y);
        }
        if (!ok_lit()) touch(x, y);
        touch(218, 180); frames(60);
    }
    if (run.players == 4) for (int i = 0; i < 10; i++) core_write8(0x0214CD7C + i, 0xFF);
    touch(218, 180); frames(120);
    for (int i = 0; i < (run.players == 4 ? 14 : 13); i++) press(DOWN, 20);
    press(A, 300);
}

static bool characters_match(const Run& run)
{
    const int mode = (core_read32(0x0214CD74) >> 7) & 7;
    const unsigned base = mode == 0 ? 0x0214CD88 : mode == 3 ? 0x0214CFBC : 0x0214D1F0;
    for (int i = 0; i < run.players; i++)
        if ((int)(core_read32(base + 0x24 + i * 0x74) & 7) != run.chars[i]) return false;
    return true;
}

static unsigned work()
{
    if (core_read32(0x0215C260) != 0xE24DD008 || core_read32(0x0215C660) != 0x13A0000C) return 0;
    const unsigned p = core_read32(0x0215F0A0);
    return (p >= 0x02000000 && p < 0x023FF000) ? p : 0;
}

// The game is deciding whether a COM pushes this frame: push exactly when it did on the console
static const uint16_t* comTarget;
static int comCount;
static BOOL com_decides(unsigned int, int)
{
    const unsigned player = NDS_ARM9.R[7];
    const unsigned p = work();
    if (comTarget && p && player >= 1 && player <= (unsigned)comCount)
        NDS_ARM9.R[0] = core_read16(p + 0x200 + 12 * player) < comTarget[player - 1] ? 100 : 0;
    return 1;
}

static void hook_com()
{
    std::vector<unsigned int> bytes;
    for (int i = 0; i < 4; i++) { hooks[HOOK_EXEC][COM_DECIDES + i] = com_decides; bytes.push_back(COM_DECIDES + i); }
    hooked_regions[HOOK_EXEC].Calculate(bytes);
}

static void start_keys(int f) { if (f == 0) core_keys(A); if (f == 4) core_keys(0); }

static int detail = 1;  // how many times the DS's own size the 3D is drawn at

// The current picture at `detail` times the DS's size, top screen above bottom, as 0xAARRGGBB
static std::vector<int> big;
static const int* current_picture()
{
    if (detail == 1) { core_picture(picture); return picture; }
    const NDSDisplayInfo& info = GPU->GetDisplayInfo();
    const int w = 256 * detail, h = 192 * detail;
    big.resize((size_t)w * h * 2);
    for (int screen = 0; screen < 2; screen++) {
        const u16* src = (const u16*)info.renderedBuffer[screen];
        const int sw = info.renderedWidth[screen], sh = info.renderedHeight[screen];
        const float light = info.backlightIntensity[screen];
        int* to = &big[(size_t)screen * w * h];
        for (int y = 0; y < h; y++)
            for (int x = 0; x < w; x++) {
                const u16 c = src[(y * sh / h) * sw + (x * sw / w)];
                const int r = (int)(((c & 31) << 3) * light), g = (int)((((c >> 5) & 31) << 3) * light),
                          b = (int)((((c >> 10) & 31) << 3) * light);
                *to++ = 0xFF000000 | (r << 16) | (g << 8) | b;
            }
    }
    return big.data();
}

static int darkest()  // the brightest value anywhere on either screen
{
    const int* src = current_picture();
    int most = 0;
    for (int i = 0; i < 256 * 384 * detail * detail; i++)
        for (int k = 0; k < 24; k += 8) { const int v = (src[i] >> k) & 255; if (v > most) most = v; }
    return most;
}

std::string render_run(const char* rom, const char* save, const char* replayPath, const char* cache, const char* wav,
                       const int* chars, int wanted, Listener& out, std::string* result)
{
    listener = &out;
    menuFrames = 0;
    comTarget = 0;
    Run run;
    std::string problem = read_run(replayPath, run);
    if (!problem.empty()) return problem;
    if (chars) for (int i = 0; i < run.players; i++) run.chars[i] = chars[i] & 7;
    detail = 1;

    pausedFrames = 0;
    if (!has_1080hz_mod(rom))
        return "This game does not have the 1080Hz mod. Choose Mario Party DS (USA, Rev 2) with the 1080Hz mod. The 60Hz CPS overlay mod does not work.";
    out.say("Starting the game...", 0);
    if (!core_open(rom, save)) return "Could not open the game. Is it Mario Party DS (USA)?";
    GPU->SetCustomFramebufferSize(256, 192);
    // the position at the instructions screen is kept, so the menus are only worked once per line-up
    char state[1024];
    snprintf(state, sizeof state, "%s/menus-%d-%d%d%d%d.dst", cache, run.players, run.chars[0], run.chars[1],
             run.players == 4 ? run.chars[2] : 0, run.players == 4 ? run.chars[3] : 0);
    if (!(access(state, R_OK) == 0 && savestate_load(state) && characters_match(run))) {
        if (!core_open(rom, save)) return "Could not restart the game.";
        boot(run);
        if (!characters_match(run)) return "Could not get through the menus. Is the game Mario Party DS (USA, Rev 2)?";
        savestate_save(state);
    }
    if (!savestate_load(state)) return "Could not keep the game's position. Is the phone out of space?";

    // dry run: the first frame on which the round timer moves, and the last black frame before the round
    out.say("Finding the start of the round...", 45);
    int start = -1, fadeIn = 0;
    bool armed = false;
    for (int f = 0; f < 1800 && start < 0; f++) {
        start_keys(f);
        core_frames(1);
        if (darkest() < 12) fadeIn = f;
        const unsigned p = work();
        const int timer = p ? (int)core_read16(p + 0x230) : -1;
        if (timer == 599) armed = true;
        else if (armed && timer > 500 && timer < 599) start = f;
    }
    core_keys(0);
    if (start < 0) return "Could not reach the start of the round.";
    // Start pauses the normal game, Down the down-pause build: try one
    int pauseKey = START;
    core_keys(START);
    core_frames(4);
    core_keys(0);
    core_frames(8);
    const unsigned probe = work();
    const int before = probe ? core_read16(probe + 0x230) : -1;
    core_frames(4);
    if (!probe || core_read16(probe + 0x230) != before) pauseKey = DOWN;
    if (!savestate_load(state)) return "Could not go back to the instructions screen.";

    hook_com();
    detail = wanted;
    GPU->SetCustomFramebufferSize(256 * detail, 192 * detail);
    CommonSettings.spuInterpolationMode = SPUInterpolation_Cosine;
    const std::map<int, int> pauses = take_out_pauses(run);
    const int count = run.samples.size(), first = run.first;
    comCount = run.width == 8 ? 3 : 1;
    uint16_t com[3] = { 0, 0, 0 };
    if (run.lead && run.samples[first - 1][5]) core_write16(RECORD, run.samples[first - 1][5]);
    int finished = 0, dark = 0, shown = 0;
    if (fadeIn == 0 && !WAV_Begin(wav, WAVMODE_CORE)) return "Could not record the sound.";
    for (int f = 0; f < start + count + 1500; f++) {
        start_keys(f);
        const int i = f - start + first;
        const auto pause = pauses.find(i);
        if (pause != pauses.end()) {  // the game holds still meanwhile
            const int n = pause->second, leave = n - 30 > 12 ? n - 30 : 12;  // closing takes 30 frames
            for (int k = 0; k < n; k++) {
                if (k == 0) core_keys(pauseKey);
                if (k == leave) core_keys(2);  // B
                if (k == 4 || k == leave + 4) core_keys(0);
                core_frames(1);
                pausedFrames = k + 1;
                out.frame();
                shown++;
            }
            core_keys(0);
            pausedFrames = 0;
        }
        if (i >= 0 && i < count) {
            const std::vector<uint16_t>& s = run.samples[i];
            int need;
            if (i >= first) {  // during the round, follow the score exactly
                const unsigned p = work();
                need = ((int)s[2] - (int)(p ? core_read16(p + 0x200) : 0));
                need = need >= 0 ? need / 3 : -((-need + 2) / 3);
                // Once time is up and the console's score has settled, only repeat its late presses
                if (!(s[0] > 0 && s[0] <= 599) && s[2] == run.samples[i - 4 > first ? i - 4 : first][2])
                    need = run.lead ? s[4] : 0;
            } else need = run.lead ? s[4] : 0;
            if (need > 0) core_write16(PENDING, need < 255 ? need : 255);
        }
        if (i >= first && i < count && !run.samples[i][1]) {
            com[0] = run.samples[i][3]; com[1] = run.samples[i][6]; com[2] = run.samples[i][7];
        }
        comTarget = i >= first ? com : 0;
        core_frames(1);
        if (f >= fadeIn) { out.frame(); shown++; }
        if (f + 1 == fadeIn && !WAV_Begin(wav, WAVMODE_CORE)) return "Could not record the sound.";
        const unsigned p = work();
        if (f % 60 == 0) {
            const int percent = 50 + f * 48 / (start + count + 200);
            out.say("Rendering...", percent > 98 ? 98 : percent);
        }
        if (p && core_read16(p + 0x202)) finished = 1;
        if (finished) {
            dark = darkest() < 12 ? dark + 1 : 0;
            if (dark >= 20) break;
        }
    }
    comTarget = 0;
    const unsigned p = work();
    WAV_End();
    core_keys(0);
    detail = 1;
    GPU->SetCustomFramebufferSize(256, 192);
    if (result) {
        char text[200];
        snprintf(text, sizeof text, "%d.%d in.  %s vs %s%s", run.final / 10, run.final % 10, NAMES[run.chars[0]],
                 NAMES[run.chars[1]], run.players == 4 ? " and two more" : "");
        *result = text;
        if (p) { snprintf(text, sizeof text, "\n(game shows %d.%d, %d frames)", core_read16(p + 0x200) / 10, core_read16(p + 0x200) % 10, shown); *result += text; }
    }
    return "";
}

void fill_yuv(int width, int scale, uint8_t* y, int yRow, int yStep, uint8_t* u, int uRow, int uStep, uint8_t* v, int vRow, int vStep)
{
    const int* source = current_picture();
    char clock[40] = "";
    if (pausedFrames > 0) {
        const int hundredths = (int)(pausedFrames / FRAME_RATE * 100);
        snprintf(clock, sizeof clock, "%d FRAMES  %d:%02d.%02d", pausedFrames, hundredths / 6000,
                 hundredths / 100 % 60, hundredths % 100);
    }
    const int left = (width - 256 * scale) / 2 & ~1;
    for (int py = 0; py < 384 * scale; py++) {
        memset(y + (size_t)py * yRow, 16, yStep * (width - 1) + 1);
        if (!(py & 1))
            for (int px = 0; px < width / 2; px++) u[(py / 2) * uRow + px * uStep] = v[(py / 2) * vRow + px * vStep] = 128;
        const int* line = source + (size_t)(py * detail / scale) * 256 * detail;
        for (int px = 0; px < 256 * scale; px++) {
            int c = line[px * detail / scale];
            if (pausedFrames > 0) c = paused_colour(c, clock, (double)px / scale, (double)py / scale);
            const int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
            y[py * yRow + (px + left) * yStep] = (uint8_t)(((66 * r + 129 * g + 25 * b + 128) >> 8) + 16);
            if (!(px & 1) && !(py & 1)) {
                u[(py / 2) * uRow + ((px + left) / 2) * uStep] = (uint8_t)(((-38 * r - 74 * g + 112 * b + 128) >> 8) + 128);
                v[(py / 2) * vRow + ((px + left) / 2) * vStep] = (uint8_t)(((112 * r - 94 * g - 18 * b + 128) >> 8) + 128);
            }
        }
    }
}
