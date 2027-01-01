"""The friendly text menu: pick the SD card, a session, a score and characters, then render."""
import concurrent.futures, ftplib, glob, io, os, platform, posixpath, re, shutil, socket, struct, subprocess, sys, tempfile, time
import mpds_ftpd
import mpds_render as R

FROZEN = getattr(sys, 'frozen', False)
APP = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
OUT = os.path.join(APP, 'renders')


class Back(Exception): pass


def title(text):
    os.system('cls' if os.name == 'nt' else 'clear')
    heading = 'MPDS Replay Renderer - Get the Lead Out'
    line = '=' * (len(heading) + 22)  # the same space on both sides
    print(f'{line}\n{heading.center(len(line))}\n{line}')
    print(f'\n{text}\n')


def ask(options, extra=(), back=True):
    """options: labels for 1, 2, 3...  extra: (letter, label). Returns an index or a letter."""
    for i, label in enumerate(options):
        print(f'  [{i + 1}] {label}')
    if options and extra: print()
    for key, label in list(extra) + ([('b', 'Go back')] if back else []):
        print(f'  [{key.upper()}] {label}')
    while True:
        typed = input('\nType your choice and press Enter: ').strip().lower()
        if back and typed == 'b': raise Back
        if typed.isdigit() and 0 < int(typed) <= len(options): return int(typed) - 1
        if typed in [k for k, _ in extra]: return typed
        print("That isn't one of the choices, try again.")


def pause(text):
    print(f'\n{text}')
    input('Press Enter to continue.')


def drives():
    """(path, description) of every drive that could be an SD card."""
    found = []
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.SetErrorMode(1)  # no pop-up for an empty card reader
        system = os.environ.get('SystemDrive', 'C:')[0].upper()
        mask = k.GetLogicalDrives()
        for i in range(26):
            letter = chr(65 + i)
            path = letter + ':\\'
            if not mask >> i & 1 or letter == system: continue
            kind = k.GetDriveTypeW(path)
            if kind not in (2, 3): continue  # removable, or a disk (some card readers)
            name = ctypes.create_unicode_buffer(261)
            if not k.GetVolumeInformationW(path, name, 261, None, None, None, None, 0): continue
            what = 'removable drive' if kind == 2 else 'other disk'
            found.append((path, f'{letter}:  {name.value or "(no name)"}  - {what}'))
    else:
        # Linux: /media/<you>/<card>. WSL: /mnt/<letter>, once the card is mounted there.
        places = [p for top in ('/media', '/run/media', '/Volumes')
                  for p in glob.glob(top + '/*') + glob.glob(top + '/*/*')]
        places += [p for p in glob.glob('/mnt/?') if p != '/mnt/c']
        for path in places:
            if os.path.ismount(path): found.append((path, path))
    def rank(d):
        has = os.path.isdir(os.path.join(d[0], 'mpdsrecorder'))
        return (not has, 'other disk' in d[1])
    return [(p, text + ('   <-- has recordings' if os.path.isdir(os.path.join(p, 'mpdsrecorder')) else ''))
            for p, text in sorted(found, key=rank)]


def describe(path):
    """What a replay file holds: (score, characters or None), or None if it isn't one."""
    try:
        for _, final, _, _, _, chars in R.read_replays(path):
            return final, chars
    except (OSError, struct.error):
        pass
    return None


def versus(chars):
    return f'{R.NAMES[chars[0]]} vs {", ".join(R.NAMES[c] for c in chars[1:])}'


def label(final, chars):
    who = versus(chars) if chars else 'characters not recorded'
    return f'{final / 10:6.1f} in.   ({who})'


def number_in(name):
    m = re.match(r'Session (\d+)', name)
    return int(m.group(1)) if m else 0


def runs_in(folder):
    """Every replay under a folder, best score first: (label, score, chars, load, video name)."""
    runs = []
    for at, _, names in os.walk(folder):
        for n in names:
            if not n.lower().endswith('.mprp'): continue
            path = os.path.join(at, n)
            info = describe(path)
            if not info: continue
            final, chars = info
            session = os.path.basename(os.path.dirname(at))
            video = f'{session} - {os.path.basename(at)}' if session.startswith('Session ') else f'{final / 10:.1f} in'
            again = re.search(r'\((\d+)\)$', os.path.basename(at))  # the same score twice
            runs.append((label(final, chars) + (f'  take {again.group(1)}' if again else ''), final, chars, lambda p=path: open(p, 'rb').read(), video))
    return sorted(runs, key=lambda r: -r[1])


def runs_in_pending(path):
    """The latest session, which the console only sorts into folders at its next launch."""
    try:
        data = open(path, 'rb').read()
    except OSError:
        return []
    runs = []
    for at in range(0x4BD000, len(data), 0x10000):
        if data[at:at + 4] not in R.MAGICS: continue
        slot = data[at:at + 0x10000]
        count, _, info = struct.unpack_from('<3I', slot, 4)
        if not 0 < count <= (len(slot) - 16) // 12: continue
        final = info & 0xFFFF
        chars = R.header_chars(info)
        n = len(runs) + 1
        runs.append((f'Run {n}: ' + label(final, chars), final, chars, lambda s=slot: s,
                     f'Latest session - run {n} - {final / 10:.1f} in'))
    return runs


MONTHS = ('January February March April May June July August September October '
          'November December').split()


def write_safely(f, data):
    f.write(data)
    f.flush()
    os.fsync(f.fileno())


class LocalFiles:
    """Files on this computer or a plugged-in card."""
    empty_limit = None  # read every slot
    join, parent = staticmethod(os.path.join), staticmethod(os.path.dirname)

    def read(self, path, at, size):
        with open(path, 'rb') as f:
            f.seek(at)
            return f.read(size)

    def overwrite(self, path, at, data):
        with open(path, 'r+b') as f:
            f.seek(at)
            write_safely(f, data)

    def put(self, path, data):
        with open(path, 'wb') as f:
            write_safely(f, data)
        with open(path, 'rb') as f:
            if f.read() != data: raise OSError(f'{path} did not save properly')

    def names(self, folder):
        return os.listdir(folder) if os.path.isdir(folder) else []

    def mkdir(self, path):
        os.makedirs(path, exist_ok=True)


def sort_runs(files, pending):
    """Sort the runs in pending.bin into gtlo/Session N - date at time/score in/replay.mprp
    beside it, exactly as the console does when it next starts the game.
    Returns (how many, the session folder)."""
    info = files.read(pending, 0x4BCC00, 8)
    if info[:4] == b'MPSI':  # when the game was launched, by the console's clock
        started = struct.unpack_from('<I', info, 4)[0]
    else:
        started = time.time() - time.timezone
    moved, session, number, empty = 0, None, 0, 0
    for at in range(0x4BD000, 0x4BD000 + 200 * 0x10000, 0x10000):
        head = files.read(pending, at, 16)
        if len(head) < 16: break
        magic, count, _, extra = struct.unpack('<4s3I', head)
        if magic not in (b'MPR2', b'MPR3'):
            empty += 1
            # runs fill the slots in order, so a few empty ones in a row is the end
            if files.empty_limit and empty >= files.empty_limit: break
            continue
        empty = 0
        size = count * (16 if magic == b'MPR3' else 12)
        if not 0 < count <= 4095: continue
        samples = files.read(pending, at + 16, size)
        if len(samples) != size: continue
        if session is None:
            gtlo = files.join(files.parent(pending), 'gtlo')
            files.mkdir(gtlo)
            number = max((number_in(n) for n in files.names(gtlo)), default=0) + 1
            t = time.gmtime(started)
            session = files.join(gtlo, f'Session {number} - {t.tm_mday} {MONTHS[t.tm_mon - 1]} '
                                       f'{t.tm_year} at {t.tm_hour:02d}.{t.tm_min:02d}')
            files.mkdir(session)
        score = extra & 0xFFFF
        name = base = f'{score // 10}.{score % 10} in'
        taken, n = files.names(session), 2
        while name in taken:
            name, n = f'{base} ({n})', n + 1
        folder = files.join(session, name)
        files.mkdir(folder)
        files.put(files.join(folder, 'replay.mprp'), struct.pack('<4s3I', magic, count, number, extra) + samples)
        files.overwrite(pending, at, bytes(16))  # only forget a run once it is safely copied
        moved += 1
    return moved, session


def sort_pending(pending):
    return sort_runs(LocalFiles(), os.path.abspath(pending))


class Card3DS:
    """The 3DS's SD card, reached through the ftpd app over Wi-Fi."""
    empty_limit = None  # the slots are all in memory after one download
    join, parent = staticmethod(posixpath.join), staticmethod(posixpath.dirname)

    def __init__(self, host, port):
        self.address, self.ftp = (host, port), None
        self.tail = None  # (path, start, bytes) of the last big download
        self.connect()

    def connect(self):
        self.close()
        self.ftp = ftplib.FTP()
        self.ftp.connect(*self.address, timeout=30)
        self.ftp.login()

    def close(self):
        if not self.ftp: return
        try:
            self.ftp.quit()
        except ftplib.all_errors:
            self.ftp.close()
        self.ftp = None

    def wake(self):
        """The connection drops while a video renders; open it again if so."""
        try:
            self.ftp.voidcmd('NOOP')
        except ftplib.all_errors:
            self.connect()

    def read(self, path, at, size):
        """ftpd on the 3DS cannot cope with a download being cut off part way, so fetch
        everything from the first piece asked for to the end, once, and answer from that."""
        if not self.tail or self.tail[0] != path or at < self.tail[1]:
            self.tail = (path, at, self.download(path, at))
        _, start, data = self.tail
        return data[at - start:at - start + size]

    def download(self, path, at):
        self.ftp.voidcmd('TYPE I')  # ftpd wants this before it will give a size
        total = max(self.ftp.size(path) - at, 1)
        data = bytearray()

        def arrived(part):
            data.extend(part)
            bar(min(len(data) / total, 1), 'Reading new runs...')
        self.ftp.retrbinary(f'RETR {path}', arrived, rest=at)
        print()
        if len(data) < total: raise OSError('the download stopped early')
        return bytes(data)

    def get(self, path):
        data = io.BytesIO()
        self.ftp.retrbinary(f'RETR {path}', data.write)
        return data.getvalue()

    def overwrite(self, path, at, data):
        before = self.ftp.size(path)
        self.ftp.storbinary(f'STOR {path}', io.BytesIO(data), rest=at)
        if self.ftp.size(path) != before:
            raise OSError('the FTP app cut pending.bin short. Please use ftpd.')
        if self.tail and self.tail[0] == path and at >= self.tail[1]:  # keep our copy in step
            start, held = self.tail[1], bytearray(self.tail[2])
            held[at - start:at - start + len(data)] = data
            self.tail = (path, start, bytes(held))

    def put(self, path, data):
        self.ftp.storbinary(f'STOR {path}', io.BytesIO(data))
        if self.get(path) != data: raise OSError(f'{path} did not arrive properly')

    def names(self, folder):
        try:
            return [n for n, _ in self.ftp.mlsd(folder) if n not in ('.', '..')]
        except ftplib.error_perm:
            return []

    def mkdir(self, path):
        try:
            self.ftp.mkd(path)
        except ftplib.error_perm:  # it is already there
            if posixpath.basename(path) not in self.names(posixpath.dirname(path)): raise


def remembered_address():
    try:
        with open(os.path.join(APP, '3ds-address.txt')) as f:
            return f.read().strip()
    except OSError:
        return ''


def my_addresses():
    """This computer's addresses on the home network."""
    found = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))  # sends nothing, just picks the network in use
            found.add(s.getsockname()[0])
        found.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    if 'microsoft' in platform.release().lower():  # WSL has its own network: ask Windows
        try:
            said = subprocess.check_output(['ipconfig.exe'], text=True, errors='replace')
            found.update(re.findall(r'IPv4[^\r\n]*?: (\d+\.\d+\.\d+\.\d+)', said))
        except (OSError, subprocess.CalledProcessError):
            pass
    return [a for a in found if a.startswith(('192.168.', '10.')) or re.match(r'172\.(1[6-9]|2\d|3[01])\.', a)]


def has_recorder(host, port=5000):
    """Is this an FTP server on a card that our recorder has used?"""
    ftp = ftplib.FTP()
    try:
        ftp.connect(host, port, timeout=1.5)  # most addresses have nothing there
        ftp.timeout = 8
        ftp.sock.settimeout(8)
        ftp.login()
        found = any(n == 'mpdsrecorder' for n, _ in ftp.mlsd('/'))
        ftp.quit()
        return found
    except ftplib.all_errors:
        return False
    finally:
        ftp.close()


def find_3ds():
    """Ask every address on the home network whether it is a 3DS running ftpd."""
    hosts = {f'{mine.rsplit(".", 1)[0]}.{i}' for mine in my_addresses() for i in range(1, 255)}
    with concurrent.futures.ThreadPoolExecutor(64) as pool:
        return sorted(h for h, yes in zip(hosts, pool.map(has_recorder, hosts)) if yes)


def type_address():
    title('On your 3DS, open ftpd. It shows an address like 192.168.1.20:5000\n'
          'Your 3DS and this computer must be on the same Wi-Fi.')
    last = remembered_address()
    hint = f' (or just press Enter for {last})' if last else ''
    typed = input(f'Type the address{hint}, or B to go back: ').strip() or last
    if typed.lower() == 'b' or not typed: raise Back
    return typed


def connect_3ds():
    title('Connecting needs the ftpd app open on your 3DS.\n\n'
          'You may already have it: our recorder puts ftpd on your SD card\n'
          'the first time you launch Mario Party DS with it.\n\n'
          '  - Homebrew Launcher: choose ftpd\n'
          '  - or HOME Menu: install it once with FBI\n'
          '    (SD, cias, ftpd-classic.cia)\n\n'
          'Open ftpd, with your 3DS on the same Wi-Fi as this computer.')
    if input('Press Enter when ftpd is open, or B to go back: ').strip().lower() == 'b': raise Back
    print('\nLooking for your 3DS...')
    found = find_3ds()
    typed = None
    if found:
        title('Found. Check this matches the address on your 3DS screen.')
        picked = ask([f'{h}:5000' for h in found], extra=[
            ('m', 'It does not match: let me type the address')])
        if picked != 'm': typed = found[picked] + ':5000'
    else:
        pause('Could not find your 3DS by itself. You can type its address instead.')
    typed = typed or type_address()
    host, _, port = re.sub(r'^ftp://', '', typed).strip('/').partition(':')
    print('\nConnecting...')
    card = Card3DS(host, int(port) if port.isdigit() else 5000)
    try:
        with open(os.path.join(APP, '3ds-address.txt'), 'w') as f:
            f.write(typed)
    except OSError:
        pass
    return card


def install_ftpd(card, kinds):
    """Copy ftpd onto the card at `card`. kinds: '3dsx' and/or 'cia'. Returns what was written."""
    files, done = LocalFiles(), []
    for kind, folder in (('3dsx', '3ds'), ('cia', 'cias')):
        if kind not in kinds: continue
        where = os.path.join(card, folder)
        files.mkdir(where)
        target = os.path.join(where, f'ftpd-classic.{kind}')
        files.put(target, mpds_ftpd.data(f'ftpd-classic.{kind}'))
        files.put(os.path.join(where, 'ftpd-LICENSE.txt'),
                  b'ftpd by Michael Theall. Source: https://github.com/mtheall/ftpd\n\n' + mpds_ftpd.data('LICENSE'))
        done.append(target)
    return done


def set_up_card():
    """Put ftpd on the SD card, so wireless connecting works from then on."""
    while True:
        found = drives()
        title('Set up wireless connecting.\nWhich drive is your 3DS SD card?')
        picked = ask([d[1] for d in found], extra=[('r', 'Look for drives again')])
        if picked != 'r': break
    card = found[picked][0]
    if not os.path.isdir(os.path.join(card, 'Nintendo 3DS')):
        title('That drive does not look like a 3DS SD card (no "Nintendo 3DS" folder).')
        ask(['Use it anyway'])
    title('Which version of ftpd? (the app that lets this computer connect)')
    kinds = [('3dsx', 'cia'), ('3dsx',), ('cia',)][ask([
        'Both (recommended)',
        'Homebrew Launcher version (3DSX): nothing to install',
        'HOME Menu version (CIA): install it once with FBI'])]
    install_ftpd(card, kinds)
    lines = ['Done! Eject the card safely and put it back in your 3DS.', '']
    if '3dsx' in kinds:
        lines.append('Homebrew Launcher: open it and choose ftpd.')
    if 'cia' in kinds:
        lines.append('HOME Menu: open FBI, choose SD, then cias, then ftpd-classic.cia,\n'
                     'then "Install and delete CIA". ftpd then appears on your HOME Menu.')
    pause('\n'.join(lines))


def fetch_session(card, remote, local):
    """Copy one session's replays here, ready to render."""
    scores = card.names(remote)
    for i, score in enumerate(scores):
        bar((i + 1) / len(scores), 'Fetching replays...')
        if 'replay.mprp' not in card.names(card.join(remote, score)): continue
        os.makedirs(os.path.join(local, score), exist_ok=True)
        target = os.path.join(local, score, 'replay.mprp')
        if not os.path.exists(target):
            data = card.get(card.join(remote, score, 'replay.mprp'))
            with open(target, 'wb') as f: f.write(data)


def wireless(rom, base='/mpdsrecorder'):
    """The same as a plugged-in SD card, over Wi-Fi."""
    card = None
    try:
        card = connect_3ds()
        pending = card.join(base, 'pending.bin')
        title('Checking for new runs. Keep ftpd open on your 3DS...')
        if 'pending.bin' in card.names(base):
            moved, session = sort_runs(card, pending)
            card.tail = None  # free the copy of pending.bin
            if moved: pause(f'Sorted {moved} new run(s) into "{posixpath.basename(session)}".')
        with tempfile.TemporaryDirectory() as cache:
            while True:
                card.wake()
                gtlo = card.join(base, 'gtlo')
                sessions = sorted((n for n in card.names(gtlo) if n.startswith('Session ')),
                                  key=number_in, reverse=True)
                if not sessions:
                    pause('No recordings found on your 3DS yet.\nPlay a round with the recorder first.')
                    return
                title('Connected to your 3DS. Which session? (newest first)')
                picked = ask(sessions, extra=[('m', 'Pick from several sessions')])
                if picked == 'm':
                    everything = []
                    for name in sessions:
                        local = os.path.join(cache, name)
                        print()
                        fetch_session(card, card.join(gtlo, name), local)
                        everything.append((name, runs_in(local)))
                    try: pick_across(rom, everything, True)
                    except Back: continue
                name = sessions[picked]
                local = os.path.join(cache, name)
                print()
                fetch_session(card, card.join(gtlo, name), local)
                runs = runs_in(local)
                if runs: pick_run(rom, name + '\nWhich score? (best first)', runs, wireless=True)
                else: pause('That session is empty.')
    except Back:
        pass
    except (*ftplib.all_errors, ValueError) as problem:
        pause(f'Could not talk to the 3DS: {problem or "the connection closed"}\n'
              'Check that ftpd is still open, the address is right,\n'
              'and both are on the same Wi-Fi.')
    finally:
        if card: card.close()


def open_pending(rom, path):
    """A pending.bin picked by hand: sort it, or just look inside."""
    runs = runs_in_pending(path)
    if not runs:
        pause('There are no unsorted runs in that file.\n'
              'They may have been sorted already: look in the gtlo folder next to it.')
        return
    title(f'{len(runs)} unsorted run(s) in this file.')
    picked = ask(['Sort them into folders next to the file (this empties pending.bin)',
                  'Just pick a run to render, without sorting'])
    if picked == 1:
        pick_run(rom, 'Which score?', runs)
        return
    moved, session = sort_pending(path)
    pick_run(rom, f'Sorted {moved} run(s) into:\n{session}\n\nWhich score? (best first)', runs_in(session))


def choose_characters(recorded):
    default = recorded or (0, 1)
    title('Which characters?')
    note = 'as recorded' if recorded else 'this replay has none saved'
    first = ask(R.NAMES, extra=[('k', f'Keep {versus(default)} ({note})')])
    if first == 'k': return default
    chosen = [first]
    while len(chosen) < len(default):
        number = f' {len(chosen)}' if len(default) == 4 else ''
        title(f'You are {R.NAMES[first]}. Who is COM{number}?')
        others = [i for i in range(8) if i not in chosen]
        chosen.append(others[ask([R.NAMES[i] for i in others])])
    return tuple(chosen)


def choose_quality():
    """How finely the 3D is drawn. The DS itself is scale 1."""
    if not R.can_scale(): return 1
    title('Video quality?')
    return (1, 3, 4)[ask([
        'Original - looks like the DS      (768 x 1152)',
        'HD       - smooth 3D              (768 x 1152, takes longer)',
        'Ultra HD - smooth 3D, bigger video (1024 x 1536, takes longest)'])]


def choose_shape():
    """True for a 16:9 video, False for just the two screens."""
    while True:
        title('Video shape?')
        if ask(['Widescreen 16:9, screens in the middle (recommended)', 'Just the two screens (tall)']) == 0:
            return True
        title('Are you sure?\nYouTube may turn a tall video into a Short and crop it,\nwhich makes the run harder to read.')
        if ask(['No, go back', 'Yes, make it tall']) == 1:
            return False


def free_name(name):
    name = re.sub(r'[<>:"/\\|?*]', '-', name)
    path, n = os.path.join(OUT, name + '.mp4'), 2
    while os.path.exists(path):
        path, n = os.path.join(OUT, f'{name} ({n}).mp4'), n + 1
    return path


def bar(part, text):
    filled = int(part * 30)
    print(f'\r  [{"#" * filled}{"." * (30 - filled)}] {int(part * 100):3d}%  {text:<28}', end='', flush=True)


def render(rom, run, chars, scale=1, wide=True, batch=False):
    """Render in a second copy of this program, so the emulator's chatter stays out of sight."""
    _, _, _, load, video = run
    video += {3: ' HD', 4: ' Ultra HD'}.get(scale, '')
    title(f'Rendering {video}\nThis takes a few minutes at most. Please leave this window open.')
    os.makedirs(OUT, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        replay = os.path.join(tmp, 'replay.mprp')
        with open(replay, 'wb') as f: f.write(load())
        command = [sys.executable] if FROZEN else [sys.executable, os.path.abspath(R.__file__)]
        command += [rom, replay, tmp, '--characters', ','.join(R.NAMES[c] for c in chars),
                    '--scale', str(scale)] + ([] if wide else ['--tall'])
        env = dict(os.environ, MPDS_CHILD='1', PYTHONUNBUFFERED='1')
        if FROZEN and os.name != 'nt':  # the second copy needs the package's libraries again
            env['LD_LIBRARY_PATH'] = sys._MEIPASS
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, errors='replace', env=env)
        seen = []
        bar(0, 'Starting the game...')
        for line in child.stdout:
            seen = (seen + [line.rstrip()])[-25:]
            frame = re.search(r'rendering: frame (\d+)', line)
            if frame:  # a round is usually about 2100 frames with its results
                bar(min(int(frame.group(1)) / 2100, .97), 'Recording the video...')
            elif 'Finding the start' in line:
                bar(0, 'Getting ready...')
        child.wait()
        made = [n for n in os.listdir(tmp) if n.endswith('_render.mp4')]
        if child.returncode or not made:
            print('\n\nSomething went wrong. Please send a picture of this:\n')
            print('\n'.join(seen))
            if not batch: pause('')
            return None
        out = free_name(video)
        shutil.move(os.path.join(tmp, made[0]), out)
    bar(1, 'Done!')
    print(f'\n\nYour video is here:\n  {out}\n')
    if batch: return out
    choice = ask([], extra=[('o', 'Watch it now'), ('f', 'Open the videos folder'), ('m', 'Make another')], back=False)
    if choice in ('o', 'f'):
        open_it(out if choice == 'o' else OUT)


REPLAYS = os.path.join(APP, 'replays')


def save_replays(runs, confirm=True):
    """Keep copies of replays from the 3DS, named by score: 28.8in.mprp, 28.8in (1).mprp ..."""
    if confirm:
        title(f'Also save the replay file(s) on this computer? ({len(runs)})')
        if ask(['Yes, save a copy', 'No, only make the video'], back=False): return
    os.makedirs(REPLAYS, exist_ok=True)
    for run in runs:
        name, n = f'{run[1] / 10:.1f}in', 0
        path = os.path.join(REPLAYS, name + '.mprp')
        while os.path.exists(path):
            n += 1
            path = os.path.join(REPLAYS, f'{name} ({n}).mprp')
        with open(path, 'wb') as f: f.write(run[3]())
    print(f'\nSaved in {REPLAYS}')


def choose_several(heading, runs):
    """Which runs to render in one go, typed as numbers: 1,3,5-7 or all."""
    while True:
        title(heading)
        for i, run in enumerate(runs): print(f'  [{i + 1}] {run[0]}')
        typed = input('\nType numbers (like 1,3,5-7) or "all", or B to go back: ').strip().lower()
        if typed == 'b': raise Back
        if typed == 'all': return list(runs)
        try:
            picked = []
            for part in typed.split(','):
                low, _, high = part.partition('-')
                picked += range(int(low), int(high or low) + 1)
            if picked and all(0 < i <= len(runs) for i in picked):
                return [runs[i - 1] for i in dict.fromkeys(picked)]
        except ValueError:
            pass
        pause("Those numbers didn't work.")


def pick_across(rom, sessions, wireless):
    """sessions: [(name, runs)]. Pick single runs, whole sessions, or a mix of both."""
    runs = [run for _, found in sessions for run in found]
    while True:
        title('Pick runs from any session')
        number = 0
        for s, (name, found) in enumerate(sessions):
            print(f'\n  S{s + 1}: {name}')
            for run in found:
                number += 1
                print(f'    [{number}] {run[0]}')
        typed = input('\nRuns (1,3,5-7), whole sessions (S1,S3), a mix, or "all". B goes back: ').strip().lower()
        if typed == 'b': raise Back
        picked = []
        try:
            for part in (typed.split(',') if typed != 'all' else []):
                part = part.strip()
                if part.startswith('s'):
                    s = int(part[1:])
                    if s < 1: raise ValueError
                    picked += sessions[s - 1][1]
                else:
                    low, _, high = part.partition('-')
                    low, high = int(low), int(high or low)
                    if not 0 < low <= high <= len(runs): raise ValueError
                    picked += runs[low - 1:high]
        except (ValueError, IndexError):
            pause("Those choices didn't work.")
            continue
        picked = runs if typed == 'all' else list({id(run): run for run in picked}.values())
        if not picked: continue
        title(f'{len(picked)} run(s) picked. What should happen?')
        if ask(['Make the videos', 'Only save the replay files']) == 0:
            render_picked(rom, picked, wireless)
        else:
            save_replays(picked, confirm=False)
            pause('')


def render_several(rom, heading, runs, wireless):
    render_picked(rom, choose_several(heading, runs), wireless)


def render_picked(rom, picked, wireless):
    chars = [run[2] or choose_characters(run[2]) for run in picked]  # as recorded, where known
    scale, wide = choose_quality(), choose_shape()
    if wireless: save_replays(picked)
    made = 0
    for run, who in zip(picked, chars):
        made += bool(render(rom, run, who, scale, wide, batch=True))
    pause(f'Made {made} of {len(picked)} video(s). They are in:\n{OUT}')


def pick_run(rom, heading, runs, wireless=False):
    """Choose a score, then characters, then render. Stays here until 'go back'."""
    while True:
        title(heading)
        try:
            picked = ask([r[0] for r in runs], extra=[('s', 'Render several at once')])
            if picked == 's':
                render_several(rom, heading, runs, wireless)
                continue
            run = runs[picked]
        except Back:
            return
        try:
            chars = choose_characters(run[2])
            scale = choose_quality()
            wide = choose_shape()
            if wireless: save_replays([run])
        except Back:
            continue
        render(rom, run, chars, scale, wide)


def browse_card(rom, drive):
    base = os.path.join(drive, 'mpdsrecorder')
    pending = os.path.join(base, 'pending.bin')
    if runs_in_pending(pending):  # sort the card now, so the console does not have to
        title('Sorting your new runs. Please do not remove the card...')
        try:
            moved, session = sort_pending(pending)
            pause(f'Sorted {moved} new run(s) into "{os.path.basename(session)}".\n'
                  'When you have finished, eject the card safely.')
        except OSError as problem:
            pause(f'Could not sort the new runs: {problem}\n'
                  'Is the card locked or full? You can still render them.')
    while True:
        gtlo = os.path.join(base, 'gtlo')
        sessions = []
        if os.path.isdir(gtlo):
            sessions = sorted((n for n in os.listdir(gtlo) if os.path.isdir(os.path.join(gtlo, n))),
                              key=number_in, reverse=True)
        latest = runs_in_pending(pending)
        if not sessions and not latest:
            pause('No recordings found on that drive.\nPlay a round with the recorder first, or pick a different drive.')
            return
        names = ([f'Latest session ({len(latest)} run(s), newest recordings)'] if latest else []) + sessions
        title('Which session? (newest first)')
        picked = ask(names, extra=[('m', 'Pick from several sessions')])
        if picked == 'm':
            everything = [('Latest session', latest)] if latest else []
            everything += [(name, runs_in(os.path.join(gtlo, name))) for name in sessions]
            try: pick_across(rom, everything, False)
            except Back: continue
        if latest and picked == 0:
            pick_run(rom, 'Latest session - which score?', latest)
            continue
        folder = os.path.join(gtlo, names[picked])
        runs = runs_in(folder)
        if runs: pick_run(rom, names[picked] + '\nWhich score? (best first)', runs)
        else: pause('That session is empty.')


def open_it(path):
    """Play a video or show a folder with whatever the computer normally uses."""
    if os.name == 'nt':
        os.startfile(path)
        return
    env = dict(os.environ)  # other programs must not see the package's own libraries
    env.pop('LD_LIBRARY_PATH', None)
    if 'LD_LIBRARY_PATH_ORIG' in env: env['LD_LIBRARY_PATH'] = env['LD_LIBRARY_PATH_ORIG']
    quiet = dict(env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if 'microsoft' in platform.release().lower():  # WSL: hand it to Windows
            windows = subprocess.check_output(['wslpath', '-w', path], text=True, env=env).strip()
            subprocess.Popen(['explorer.exe', windows], **quiet)
        else:
            subprocess.Popen(['xdg-open', path], **quiet)
    except (OSError, subprocess.CalledProcessError):
        pause(f'Could not open it. You can find it here:\n  {path}')


def dialog(folder, pending=False):
    """A file-explorer window, or a typed path where there is no desktop."""
    try:
        return window_dialog(folder, pending)
    except Exception:
        typed = input('\nType or paste the full path, then press Enter: ').strip().strip('"\'')
        return typed if os.path.exists(typed) else ''


def window_dialog(folder, pending):
    import tkinter
    from tkinter import filedialog
    window = tkinter.Tk()
    window.withdraw()
    window.attributes('-topmost', True)
    if folder:
        chosen = filedialog.askdirectory(title='Choose a session or score folder', parent=window)
    elif pending:
        chosen = filedialog.askopenfilename(title='Choose a pending.bin file', parent=window,
                                            filetypes=[('pending.bin', '*.bin'), ('All files', '*.*')])
    else:
        chosen = filedialog.askopenfilename(title='Choose a replay.mprp file', parent=window,
                                            filetypes=[('MPDS replay', '*.mprp'), ('All files', '*.*')])
    window.destroy()
    return chosen


def run_menu():
    try:
        rom = R.find_rom()
        while True:
            found = drives()
            title('Where is your replay?\nPick your SD card, or one of the other options.' +
                  ('' if found else '\n(No SD card found. Plug it in, then press R.)'))
            picked = ask([d[1] for d in found], back=False, extra=[
                ('w', 'Connect to 3DS wirelessly'),
                ('s', 'Set up an SD card for wireless connecting'),
                ('f', 'Choose a replay file'), ('d', 'Choose a folder'),
                ('p', 'Choose a pending.bin file (runs not sorted yet)'),
                ('r', 'Look for drives again'), ('q', 'Quit')])
            try:
                if picked == 'q': return
                if picked == 'r': continue
                if picked == 's':
                    set_up_card()
                    continue
                if picked == 'w':
                    wireless(rom)
                    continue
                if picked == 'd':
                    path = dialog(folder=True)
                    if not path: continue
                    runs = runs_in(path)
                    if runs: pick_run(rom, 'Which score? (best first)', runs)
                    else: pause('There are no replays in that folder.')
                elif picked == 'p':
                    path = dialog(folder=False, pending=True)
                    if path: open_pending(rom, path)
                elif picked == 'f':
                    path = dialog(folder=False)
                    if not path: continue
                    info = describe(path)
                    if path.lower().endswith('.bin'):
                        open_pending(rom, path)
                    elif not info:
                        pause('That file is not one of our replays.')
                    else:  # one file: straight on to the characters
                        folder = os.path.dirname(os.path.abspath(path))
                        session = os.path.basename(os.path.dirname(folder))
                        video = (f'{session} - {os.path.basename(folder)}' if session.startswith('Session ')
                                 else f'{info[0] / 10:.1f} in')
                        run = (label(*info), *info, lambda: open(path, 'rb').read(), video)
                        render(rom, run, choose_characters(info[1]))
                else:
                    browse_card(rom, found[picked][0])
            except Back:
                pass
            except OSError as problem:
                pause(f'Could not read that: {problem}\nIs the SD card still plugged in?')
    except (KeyboardInterrupt, EOFError):
        print()
