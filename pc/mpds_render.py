#!/usr/bin/env python3
"""Replay a recorded "Get the Lead Out" round inside DeSmuME and save video with sound.
Usage: python3 mpds_render.py ROM.nds what-to-render [output folder] [--characters You,COM]
Characters default to the ones recorded with the run. Names: Mario, Luigi, Wario,
Yoshi, Peach, Daisy, Waluigi, Toad.
what-to-render: a score folder, a session folder (or all of gtlo), a replay.mprp,
or pending.bin (the latest session, before the console has sorted it).
The renderer boots the game with its own built-in save and works the menus itself.
Run the setup once first.
As MPDS-Renderer.exe: put your ROM (ROM.nds) beside it, then drag replay folders onto it,
or double-click it for the menu (the same happens with no arguments)."""
import base64, os, shutil, struct, subprocess, sys, tempfile, time, wave, zlib
HERE = os.path.dirname(os.path.abspath(__file__))  # in the .exe: where its bundled files unpack
FROZEN = getattr(sys, 'frozen', False)             # running as the packaged .exe
if FROZEN and os.name != 'nt':  # ffmpeg and friends must not load the package's own libraries
    os.environ['LD_LIBRARY_PATH'] = os.environ.get('LD_LIBRARY_PATH_ORIG', '')
os.environ['SDL_VIDEODRIVER'] = os.environ['SDL_AUDIODRIVER'] = 'dummy'
from desmume.emulator import DeSmuME
from desmume.controls import keymask, Keys
from ctypes import create_string_buffer
from PIL import Image, ImageDraw, ImageFont

WINDOWS = os.name == 'nt'
LIB = os.environ.get('DESMUME_LIB', os.path.join(HERE, 'desmume.dll' if WINDOWS else 'libdesmume.so'))


def find_ffmpeg():
    found = shutil.which('ffmpeg')
    if found: return found
    try:
        import imageio_ffmpeg  # a copy that installs with pip, used on Windows
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit('ffmpeg not found. ' + ('Run the setup again.' if os.name == 'nt'
                                              else 'Install it with:  sudo apt install ffmpeg'))
FPS = 59.8261
PENDING = 0x02002542  # the 1080Hz mod's "presses waiting for the next frame"
NAMES = ['Mario', 'Luigi', 'Wario', 'Yoshi', 'Peach', 'Daisy', 'Waluigi', 'Toad']  # game's order
MAGICS = (b'MPRP', b'MPR2', b'MPR3')

def header_chars(info):
    """The characters kept above the score: you and the COM(s). None in old recordings."""
    if not info & (1 << 24): return None
    shifts = (16, 20, 25, 28) if info & (1 << 31) else (16, 20)
    return tuple((info >> s) & 7 for s in shifts)
COM_DECIDES = 0x0215DDD4  # in the minigame's code: compares the COM's effort with 100  # magic, sample count, session, final score, then 12 bytes per frame
RECORD = 0x0214D434   # the player's best, shown with the crown
# The "render" save file (only Get the Lead Out unlocked), compressed
SAVE = """
eNrzCwnSDdB1tAhxZWCQ5pFiYOISYzgyxW06IwMEKEy8n/cfDwCpKWJIZchjSAGSRQzIYAEnjMUEoeQRclwwhhIQMzIxQzAQMjHQ
G4B94TsAdnYy09/OUwNgJ7XAaJoZTTOjaWY0zdAqzVxgF+BbxiDA94UxhUFBRoAvBcgGQQUZEA8EIeo0gNgGiF8wQ9KXCFQ/kM8I
whPiGRlgOMANH6ReADBSwQwRbQTGBxD1OsNovT6a30bL6NE0M5pmRtPMaL0+BOp19P6732j/fzT/jpb5o2lmNM2MppnRdsJoO2G0
/z+a30bL6NE0M5pmRtPMaL0+7Pv/AFv/ZtY=
"""

def built_in_save():
    f = tempfile.NamedTemporaryFile(suffix='.sav', delete=False)
    f.write(zlib.decompress(base64.b64decode(SAVE)))
    f.close()
    return f.name

def read_replays(path):
    data = open(path, 'rb').read()
    if data[:4] in MAGICS:
        offsets = [0]
    elif len(data) > 0x4BD000:  # pending.bin: one 64 KB slot per run
        offsets = range(0x4BD000, len(data), 0x10000)
    else:                       # screenshots.tar from the older recorder
        offsets = [0x200 + (40 + i) * 0x18400 for i in range(10)]
    for at in offsets:
        if data[at:at + 4] not in MAGICS:
            continue
        count, session, info = struct.unpack_from('<3I', data, at + 4)
        final = info & 0xFFFF  # newer recordings keep the two characters above the score
        chars = header_chars(info)
        width = 8 if data[at:at + 4] == b'MPR3' else 6  # MPR3 adds the third and fourth players
        samples = [struct.unpack_from(f'<{width}H', data, at + 16 + i * width * 2) for i in range(count)]
        lead = data[at:at + 4] != b'MPRP'  # has the run-up, presses and record
        samples = expand(samples)
        first = next((i for i in range(1, len(samples)) if samples[i - 1][0] == 599 and 500 < samples[i][0] < 599), 1)
        yield session, final, samples, first, lead, chars

def plain_savestate(path):
    """Our library is built without zlib, so hand it an unpacked copy."""
    d = open(path, 'rb').read()
    if struct.unpack_from('<I', d, 28)[0] == 0xFFFFFFFF:
        return path
    raw = zlib.decompress(d[32:])
    f = tempfile.NamedTemporaryFile(suffix='.dst', delete=False)
    f.write(d[:24] + struct.pack('<II', len(raw) + 32, 0xFFFFFFFF) + raw)
    f.close()
    return f.name

PAUSE_MIN = 15  # video frames the round timer must stand still to count as a pause
ROM_NEEDS_MOD = ('This game does not have the 1080Hz mod, so replays cannot be rendered with it.\n'
                 'Use Mario Party DS (USA, Rev 2) with the 1080Hz mod. The 60Hz CPS overlay mod does not work.')

def has_1080hz_mod(rom):
    """The mod's code, near the start of the game, points at its own variables."""
    with open(rom, 'rb') as f:
        f.seek(0x6000)
        return struct.pack('<I', PENDING - 2) in f.read(0x2000)

def expand(samples):
    """The recorder counts a long wait instead of storing each frame: write them out again."""
    out = []
    for s in samples:
        if s[4] == 0x8000 and out:
            before = out[-1]
            out += [(s[0], s[1], s[2], s[3], 0, s[5], before[6], before[7])] * (s[6] | s[7] << 16)
        else:
            out.append(s)
    return out

def find_pauses(samples, first):
    """Cut out the frames where the round was paused (the timer stood still).
    Returns the shortened samples, and {sample index: frames paused before it}."""
    kept, pauses, i = list(samples[:first + 1]), {}, first + 1
    while i < len(samples):
        timer = samples[i - 1][0]
        n = 0
        if 0 < timer < 599:
            while i + n < len(samples) and samples[i + n][0] == timer and not samples[i + n][1]: n += 1
        if n >= PAUSE_MIN:
            pauses[len(kept)] = n
            i += n
        elif n:  # the console dropped a frame, which the emulator will not: merge them
            for same in samples[i:i + n]:
                kept[-1] = (*same[:4], min(kept[-1][4] + same[4], 255), *same[5:])
            i += n
        else:
            kept.append(samples[i])
            i += 1
    return kept, pauses

def paused_picture(shot, frames):
    """The game's pause menu, with how long it has been up along the very bottom."""
    picture = shot.copy()
    draw = ImageDraw.Draw(picture)
    unit = picture.width / 256
    text = f'{frames} frames   {int(frames / FPS // 60)}:{frames / FPS % 60:05.2f}'
    draw.text((picture.width / 2, 140 * unit), text, font=ImageFont.load_default(size=round(13 * unit)),
              fill='white', anchor='mm', stroke_width=max(1, round(1.5 * unit)), stroke_fill='black')
    return picture

class Game:
    def __init__(self, rom, state):
        if not has_1080hz_mod(rom): sys.exit(ROM_NEEDS_MOD)
        self.e = DeSmuME(LIB)
        self.e.open(rom)
        self.com_target = None  # the COM score your console had on this frame
        self.e.memory.register_exec(COM_DECIDES, self.com_decides)
        # A .sav is booted and clicked through; a .dst is a ready-made savestate
        self.sav = state if state.lower().endswith('.sav') else None
        self.base = self.state = None if self.sav else plain_savestate(state)
        self.made = {}

    def com_decides(self, address, size):
        """The game is deciding whether the COM pushes this frame: push exactly when yours did."""
        reg = self.e.memory.register_arm9
        if self.com_target is None or not 1 <= reg.r7 <= len(self.com_target): return
        p = self.work()
        if p: reg.r0 = 100 if self.u16(p + 0x200 + 12 * reg.r7) < self.com_target[reg.r7 - 1] else 0

    def characters(self, players=2):
        mode = (self.u32(0x0214CD74) >> 7) & 7
        base = {0: 0x0214CD88, 3: 0x0214CFBC}.get(mode, 0x0214D1F0)
        return tuple(self.u32(base + 0x24 + i * 0x74) & 7 for i in range(players))

    def run(self, frames):
        for _ in range(frames): self.e.cycle(False)

    def press(self, key, wait):
        self.e.input.keypad_add_key(keymask(key)); self.run(4)
        self.e.input.keypad_rm_key(keymask(key)); self.run(wait)

    def touch(self, x, y):
        self.e.input.touch_set_pos(x, y); self.run(6)
        self.e.input.touch_release(); self.run(90)

    def ok_lit(self):
        """Is the OK button at the bottom right usable (white) rather than greyed out?"""
        grey = self.e.screenshot().convert('L').crop((196, 192 + 172, 240, 192 + 189))
        return sum(grey.getdata()) / (grey.width * grey.height) > 160

    def pick(self, chars):
        """On the character select: you, OK, then every COM, OK."""
        for group in (chars[:1], chars[1:]):
            for c in group:
                spot = 78 + 90 * (c // 4), 36 + 30 * (c % 4)
                self.touch(*spot)
            if not self.ok_lit(): self.touch(*spot)  # it was already picked, so that tap un-picked it
            self.touch(218, 180); self.run(60)  # OK

    def to_minigame(self, players=2):
        """From the difficulty screen to the instructions of Get the Lead Out:
        minigame 14 of the duel list, or 15 of the four-player list."""
        if players == 4:  # it has its own unlock, so just open the whole list for this render
            for i in range(10): self.e.memory.unsigned[0x0214CD7C + i] = 0xFF
        self.touch(218, 180); self.run(120)
        for _ in range(14 if players == 4 else 13): self.press(Keys.KEY_DOWN, 20)
        self.press(Keys.KEY_A, 300)

    def boot(self, chars):
        """Turn the game on with the save file and walk to Get the Lead Out."""
        if not self.e.backup.import_file(self.sav):
            sys.exit(f'Could not load the save file: {self.sav}')
        self.e.reset(); self.run(600)
        self.press(Keys.KEY_START, 200)
        for _ in range(3): self.press(Keys.KEY_A, 200)  # title, then save file 1
        self.e.memory.unsigned[0x0214CD7E] |= 2         # make sure the minigame is unlocked
        self.touch(208, 58); self.run(110)              # Minigame Mode
        self.touch(218, 180); self.run(110)
        for wait in (200, 200, 300):                    # Free Play
            self.press(Keys.KEY_A, wait)
        if len(chars) == 4:
            self.touch(190, 75); self.run(160)          # Four-Player Match
            self.touch(218, 180); self.run(400)
        else:
            self.press(Keys.KEY_A, 300); self.press(Keys.KEY_A, 400)  # Two-Player Match
        self.pick(chars)
        self.to_minigame(len(chars))

    def choose(self, chars):
        """Get to the instructions screen with these characters, so the game loads the right models."""
        if self.sav:
            chars = chars or (0, 1)
        else:
            self.state = self.base
            self.restart(); self.run(1)
            if chars is None or chars == self.characters(): return
            if len(chars) != 2: sys.exit('Four players need the built-in save, not a savestate.')
        if chars not in self.made:
            print(f'Setting up {NAMES[chars[0]]} vs {", ".join(NAMES[c] for c in chars[1:])} in the menus...', flush=True)
            if self.sav:
                self.boot(chars)
            else:
                for _ in range(5): self.press(Keys.KEY_B, 180)
                self.pick(chars)
                self.to_minigame()
            if self.characters(len(chars)) != chars:
                sys.exit('Could not get through the menus. Use render.sav as the save file.')
            f = tempfile.NamedTemporaryFile(suffix='.dst', delete=False); f.close()
            self.e.savestate.save_file(f.name)
            self.made[chars] = f.name
        self.state = self.made[chars]

    def restart(self):
        self.e.savestate.load_file(self.state)

    def u16(self, a): return self.e.memory.unsigned.read_short(a)
    def u32(self, a): return self.e.memory.unsigned.read_long(a)

    def work(self):
        if self.u32(0x0215C260) != 0xE24DD008 or self.u32(0x0215C660) != 0x13A0000C:
            return None
        p = self.u32(0x0215F0A0)
        return p if 0x02000000 <= p < 0x023FF000 else None

    def timer_and_score(self):
        p = self.work()
        return (self.u16(p + 0x230), self.u16(p + 0x200)) if p else (None, 0)

    def start_keys(self, frame):
        """Press A on the instructions screen for the first few frames."""
        if frame == 0: self.e.input.keypad_add_key(keymask(Keys.KEY_A))
        if frame == 4: self.e.input.keypad_rm_key(keymask(Keys.KEY_A))

    def find_start(self):
        """Dry run: the first frame on which the round timer moves.
        Also notes self.fade_in, the last all-black frame before the round appears."""
        self.restart()
        armed = False
        self.fade_in = 0
        for f in range(1800):
            self.start_keys(f)
            self.e.cycle(False)
            shot = self.e.screenshot().convert('RGB')
            if max(hi for _, hi in shot.getextrema()) < 12: self.fade_in = f
            timer = self.timer_and_score()[0]
            if timer == 599: armed = True
            elif armed and timer is not None and 500 < timer < 599:
                self.pause_key = self.find_pause_key()
                return f
        sys.exit('Could not reach the start of the round. Did the menus get to the instructions screen?')

    def find_pause_key(self):
        """Start pauses the normal game, Down the down-pause build. The dry run can try it."""
        self.e.input.keypad_add_key(keymask(Keys.KEY_START))
        for n in range(16):
            if n == 4: self.e.input.keypad_rm_key(keymask(Keys.KEY_START))
            self.e.cycle(False)
            if n == 11: before = self.timer_and_score()[0]
        return 'KEY_START' if self.timer_and_score()[0] == before else 'KEY_DOWN'

    def pause_game(self, length, on_frame):
        """Open the game's own pause menu for as long as the console's timer stood still."""
        keys = self.e.input
        def hold(name, down):
            (keys.keypad_add_key if down else keys.keypad_rm_key)(keymask(getattr(Keys, name)))
        leave = max(12, length - 30)  # the menu takes about 30 frames to close
        for n in range(length):
            if n in (0, 4): hold(self.pause_key, n == 0)
            if n in (leave, leave + 4): hold('KEY_B', n == leave)
            self.e.cycle(False)
            on_frame(n + 1)
        hold('KEY_B', False)

    def replay(self, samples, first, lead, start, on_frame, on_pause=None):
        """samples[first] belongs to emulated frame `start`."""
        samples, pauses = find_pauses(samples, first)  # already expanded
        self.restart()
        finished = dark = 0
        com = [0] * (3 if len(samples[0]) == 8 else 1)
        if lead and samples[first - 1][5]:
            self.e.memory.write_short(RECORD, samples[first - 1][5])
        for f in range(start + len(samples) + 1500):
            self.start_keys(f)
            i = f - start + first
            if on_pause and i in pauses: self.pause_game(pauses[i], on_pause)
            if 0 <= i < len(samples):
                if i >= first:  # during the round, follow the score exactly
                    need = (samples[i][2] - self.timer_and_score()[1]) // 3
                    # Once time is up and the console's score has settled, only repeat its late presses
                    if not 0 < samples[i][0] <= 599 and samples[i][2] == samples[max(first, i - 4)][2]:
                        need = samples[i][4] if lead else 0
                else:           # before it, repeat the presses seen on each frame
                    need = samples[i][4] if lead else 0
                if need > 0:
                    self.e.memory.write_short(PENDING, min(need, 255))
            if first <= i < len(samples) and not samples[i][1]:
                com = [samples[i][3], *samples[i][6:8]]  # the COMs' scores on your console, until the results
            self.com_target = com if i >= first else None
            self.e.cycle(False)
            shot = on_frame()
            if f % 120 == 0:
                print(f'  rendering: frame {f} of about {start + len(samples) + 1200}, score {self.timer_and_score()[1] / 10:.1f} in.', flush=True)
            p = self.work()
            if p and self.u16(p + 0x202): finished = 1
            if finished and shot is not None:  # keep going until both screens have faded out
                dark = dark + 1 if max(hi for _, hi in shot.getextrema()) < 12 else 0
                if dark >= 20: break
        self.com_target = None

def can_scale():
    """Only our own build of the emulator core can draw at higher resolutions."""
    from ctypes import CDLL
    try:
        return hasattr(CDLL(LIB), 'desmume_get_frame')
    except OSError:
        return False

def render(game, samples, first, lead, start, out, scale=1, wide=True):
    w, h = 256 * scale, 384 * scale
    # The DS picture is tiny, so it is at least tripled (with hard pixel edges)
    enlarge = max(1, 3 // scale) if scale < 3 else 1
    big = create_string_buffer(w * h * 3) if scale > 1 else None
    with tempfile.TemporaryDirectory() as tmp:
        video, audio = os.path.join(tmp, 'v.mp4'), os.path.join(tmp, 'a.wav')
        ff = subprocess.Popen([find_ffmpeg(), '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
            '-s', f'{w}x{h}', '-r', str(FPS), '-i', '-', '-vf', f'scale={w * enlarge}:{h * enlarge}:flags=neighbor'
            + (',pad=ceil(ih*16/18)*2:ih:(ow-iw)/2:0:black' if wide else ''),  # 16:9, so YouTube keeps it whole
            '-c:v', 'libx264', '-crf', '16', '-pix_fmt', 'yuv420p', video], stdin=subprocess.PIPE)
        # Picture and sound both begin at the fade-in, leaving out the instructions screen
        frame = 0
        def record_sound():
            game.e.lib.desmume_wav_begin(os.fsencode(audio))
        if game.fade_in == 0: record_sound()
        shot = None
        def on_frame(paused=0):  # paused: frames the pause menu has been up
            nonlocal frame, shot
            if big is None:
                shot = game.e.screenshot().convert('RGB')
            else:
                game.e.lib.desmume_get_frame(big)
                shot = Image.frombuffer('RGB', (w, h), big, 'raw', 'RGB', 0, 1)
            if paused: shot = paused_picture(shot, paused)
            if frame >= game.fade_in: ff.stdin.write(shot.tobytes())
            frame += 1
            if frame == game.fade_in: record_sound()
            return shot
        if scale > 1: game.e.lib.desmume_set_scale(scale)
        game.replay(samples, first, lead, start, on_frame, on_frame)
        if scale > 1: game.e.lib.desmume_set_scale(1)  # the menus are worked at the DS's own size
        game.e.lib.desmume_wav_end()
        ff.stdin.close(); ff.wait()
        subprocess.run([find_ffmpeg(), '-y', '-loglevel', 'error', '-i', video, '-i', audio,
            '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', out], check=True)

def find_rom():
    """The game beside the program: ROM.nds, or the only .nds file there."""
    beside = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else HERE
    roms = [n for n in os.listdir(beside) if n.lower().endswith('.nds')]
    for n in roms:
        if n.lower() == 'rom.nds': return os.path.join(beside, n)
    if len(roms) == 1: return os.path.join(beside, roms[0])
    sys.exit(f'Put your game next to this program and name it ROM.nds.\nFolder: {beside}')

def main():
    wanted = None
    if '--characters' in sys.argv:
        at = sys.argv.index('--characters')
        given = ''.join(sys.argv[at + 1:at + 2]).lower().split(',')
        lower = [n.lower() for n in NAMES]
        if len(given) not in (2, 4) or any(g not in lower for g in given) or len(set(given)) != len(given):
            sys.exit('Use --characters You,COM (or You,COM,COM,COM) with different names from: ' + ', '.join(NAMES))
        wanted = tuple(lower.index(g) for g in given)
        del sys.argv[at:at + 2]
    scale = 1
    if '--scale' in sys.argv:
        at = sys.argv.index('--scale')
        given = ''.join(sys.argv[at + 1:at + 2])
        if given not in ('1', '2', '3', '4', '5', '6'): sys.exit('Use --scale with a number from 1 to 6.')
        scale = int(given)
        if scale > 1 and not can_scale(): sys.exit('This emulator core cannot draw at higher resolutions.')
        del sys.argv[at:at + 2]
    args = sys.argv[1:]
    if FROZEN and args and not args[0].lower().endswith('.nds'):
        args = [find_rom()] + args  # replay folders dragged onto the .exe
    # An old-style .sav or .dst argument is still accepted in place of the built-in save
    state = args.pop(1) if len(args) > 1 and args[1].lower().endswith(('.sav', '.dst')) else None
    if len(args) < 2: sys.exit(__doc__)
    rom, source = args[:2]
    folder = args[2] if len(args) > 2 else None
    if folder: os.makedirs(folder, exist_ok=True)
    if os.path.isdir(source):
        files = sorted(os.path.join(at, n) for at, _, names in os.walk(source)
                       for n in names if n.lower().endswith('.mprp'))
    elif os.path.isfile(source):
        files = [source]
    else:
        sys.exit(f'Not found: {source}')
    replays = []
    for f in files:
        # A lone replay gets its video next to it; otherwise the current folder
        beside = os.path.dirname(f) or '.' if f.lower().endswith('.mprp') else '.'
        replays += [(beside, r) for r in read_replays(f)]
    if not replays: sys.exit('No replay in that file.')
    game = Game(rom, state or built_in_save())
    print('Ignore any "error loading the savestate" message below if frames keep counting.')
    starts = {}
    used = set()
    for beside, (session, final, samples, first, lead, chars) in replays:
        name = f'{final / 10:.1f}in'
        out = os.path.join(folder or beside, name + '_render.mp4')
        n = 2
        while out in used:
            out = os.path.join(folder or beside, f'{name}_{n}_render.mp4')
            n += 1
        used.add(out)
        began = time.time()
        players = len(chars) if chars else 2
        if wanted and len(wanted) != players:
            sys.exit(f'That replay has {players} players, so --characters needs {players} names.')
        game.choose(wanted or chars)
        if game.state not in starts:
            print('Finding the start of the round...', flush=True)
            starts[game.state] = game.find_start()
        start = starts[game.state]
        render(game, samples, first, lead, start, out, scale, '--tall' not in sys.argv)
        print(f'  took {time.time() - began:.0f} seconds')
        print(f'Saved {out}')

if __name__ == '__main__':
    sys.modules['mpds_render'] = sys.modules[__name__]  # the menu uses this same copy
    child = os.environ.get('MPDS_CHILD')                # started by the menu to do one render
    try:
        if len(sys.argv) == 1:
            import mpds_menu
            mpds_menu.run_menu()
        else:
            main()
            if FROZEN and not child: input('\nPress Enter to close.')
    except SystemExit as stop:
        if not FROZEN or child: raise
        if stop.code: print(stop.code)
        input('\nPress Enter to close.')
    except Exception:
        if not FROZEN or child: raise
        import traceback
        traceback.print_exc()
        input('\nPress Enter to close.')
