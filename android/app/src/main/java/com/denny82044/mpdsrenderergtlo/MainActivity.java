package com.denny82044.mpdsrenderergtlo;

import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.MediaScannerConnection;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatActivity;

import android.app.AlertDialog;
import android.widget.CheckBox;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

/** The menus: find the recordings (3DS, SD card or file), pick a run, make the video. */
public class MainActivity extends AppCompatActivity {
    private static final int PICK_ROM = 1, PICK_FILE = 2, PICK_FOLDER = 3, PICK_SETUP = 4, ASK_NETWORK = 5;
    private static final String LOCAL_NETWORK = "android.permission.ACCESS_LOCAL_NETWORK";

    private interface Job { void run() throws Exception; }

    // one worker for the emulator and the network; the emulator needs a deeper stack than usual
    private final ExecutorService worker = Executors.newSingleThreadExecutor(
            job -> new Thread(null, job, "worker", 16L * 1024 * 1024));
    private final ArrayDeque<Runnable> history = new ArrayDeque<>();
    private Runnable current;
    private boolean working;
    private LinearLayout page;
    private ScrollView scroll;
    private TextView status;
    private ProgressBar bar;
    private FtpStore ftp;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        page.setPadding(pad, pad, pad, pad);
        scroll = new ScrollView(this);
        scroll.setFitsSystemWindows(true);
        scroll.addView(page);
        setContentView(scroll);
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                if (working) return;
                if (history.isEmpty()) finish(); else (current = history.pop()).run();
            }
        });
        current = this::home;
        current.run();
    }

    // ---- building screens ----
    private void go(Runnable screen) {
        history.push(current);
        current = screen;
        screen.run();
    }

    private void clear(String title, String words) {
        page.removeAllViews();
        scroll.scrollTo(0, 0);  // every screen starts at the top
        TextView heading = new TextView(this);
        heading.setTextSize(24);
        heading.setText(title);
        page.addView(heading);
        status = new TextView(this);
        status.setTextSize(17);
        status.setPadding(0, 30, 0, 30);
        status.setText(words);
        page.addView(status);
        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setVisibility(View.GONE);
        page.addView(bar);
    }

    private Button button(String label, Runnable click) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setOnClickListener(v -> click.run());
        page.addView(b);
        return b;
    }

    private void say(String words, int percent) {
        runOnUiThread(() -> {
            status.setText(words);
            bar.setVisibility(percent < 0 ? View.GONE : View.VISIBLE);
            bar.setProgress(Math.max(0, percent));
        });
    }

    private void work(String title, String words, Job job) {
        clear(title, words);
        working = true;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        worker.execute(() -> {
            try {
                job.run();
            } catch (Throwable problem) {
                String why = problem.getMessage() != null ? problem.getMessage() : problem.toString();
                runOnUiThread(() -> {
                    idle();
                    clear("That did not work", why);
                    button("Back to the start", this::restart);
                });
            }
        });
    }

    private void idle() {
        working = false;
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    private void then(Runnable screen) {
        runOnUiThread(() -> { idle(); screen.run(); });
    }

    private void restart() {
        history.clear();
        current = this::home;
        current.run();
    }

    private File file(String name) { return new File(getFilesDir(), name); }

    // ---- screens ----
    private void home() {
        boolean rom = file("rom.nds").exists();
        clear("MPDS Renderer", rom ? "Where are your recordings?"
                : "First, choose your Mario Party DS game file (.nds). You only do this once.");
        if (rom) {
            button("Connect to 3DS wirelessly", () -> go(this::wireless));
            button("SD card or folder", () -> pick(PICK_FOLDER));
            button("Open a replay.mprp or pending.bin", () -> pick(PICK_FILE));
        }
        button("Set up wireless on an SD card", () -> go(this::setUpCard));
        button("Choose game (ROM)", () -> pick(PICK_ROM));
    }

    private void setUpCard() {
        clear("Set up wireless", "Puts the ftpd app on your 3DS SD card. Our recorder already does this the "
                + "first time you launch the game, so you may not need it.\n\nChoose the top level of the SD card.");
        button("Choose the SD card", () -> pick(PICK_SETUP));
    }

    private void wireless() {
        if (Build.VERSION.SDK_INT >= 37 && checkSelfPermission(LOCAL_NETWORK) != PackageManager.PERMISSION_GRANTED) {
            clear("Permission needed", "Android needs your permission for this app to reach your 3DS over Wi-Fi.");
            button("Allow", () -> requestPermissions(new String[] { LOCAL_NETWORK }, ASK_NETWORK));
            return;
        }
        clear("Connect to your 3DS", "Open ftpd on your 3DS, on the same Wi-Fi as this phone.\n\n"
                + "Homebrew Launcher: choose ftpd.\nHOME Menu: install it once with FBI (SD, cias, ftpd-classic.cia).");
        String last = getPreferences(MODE_PRIVATE).getString("address", "");
        button("Find my 3DS", this::search);
        if (!last.isEmpty()) button("Connect to " + last, () -> connect(last));
        button("Type the address", () -> go(this::typeAddress));
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] what, int[] results) {
        super.onRequestPermissionsResult(request, what, results);
        if (request == ASK_NETWORK && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED)
            current.run();
        else if (request == ASK_NETWORK)
            status.setText("Without that permission the app cannot reach your 3DS. You can allow it in the "
                    + "phone's settings, under Apps.");
    }

    private void typeAddress() {
        clear("3DS address", "ftpd shows it at the top of the 3DS screen, for example 192.168.1.20:5000");
        EditText box = new EditText(this);
        box.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        box.setText(getPreferences(MODE_PRIVATE).getString("address", "192.168."));
        page.addView(box);
        button("Connect", () -> connect(box.getText().toString().trim()));
    }

    private void search() {
        work("Looking for your 3DS...", "Keep ftpd open.", () -> {
            List<String> hosts = new ArrayList<>();
            for (NetworkInterface card : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!card.isUp() || card.isLoopback()) continue;
                for (InetAddress a : Collections.list(card.getInetAddresses())) {
                    if (!(a instanceof Inet4Address) || !a.isSiteLocalAddress()) continue;
                    String mine = a.getHostAddress(), start = mine.substring(0, mine.lastIndexOf('.') + 1);
                    for (int i = 1; i < 255; i++) if (!hosts.contains(start + i)) hosts.add(start + i);
                }
            }
            ExecutorService pool = Executors.newFixedThreadPool(48);
            List<Future<Boolean>> asked = new ArrayList<>();
            for (String host : hosts) asked.add(pool.submit(() -> FtpStore.hasRecorder(host, 5000)));
            List<String> found = new ArrayList<>();
            for (int i = 0; i < hosts.size(); i++) {
                if (asked.get(i).get()) found.add(hosts.get(i) + ":5000");
                if (i % 8 == 0) say("Keep ftpd open.", i * 100 / hosts.size());
            }
            pool.shutdown();
            then(() -> {
                clear(found.isEmpty() ? "Not found" : "Found",
                        found.isEmpty() ? "Check ftpd is open and both are on the same Wi-Fi, or type the address."
                                : "Check this matches the address on your 3DS screen.");
                for (String address : found) button(address, () -> connect(address));
                button("Type the address", () -> go(this::typeAddress));
                button("Search again", this::search);
            });
        });
    }

    private void connect(String typed) {
        work("Connecting...", "Keep ftpd open.", () -> {
            String[] parts = typed.replaceFirst("^ftp://", "").replaceAll("/+$", "").split(":");
            if (ftp != null) ftp.close();
            ftp = new FtpStore(parts[0], parts.length > 1 ? Integer.parseInt(parts[1]) : 5000);
            getPreferences(MODE_PRIVATE).edit().putString("address", typed).apply();
            ftp.progress = percent -> say("Reading new runs. Keep ftpd open.", percent);
            say("Checking for new runs...", -1);
            String sorted = Recordings.sort(ftp, "mpdsrecorder");
            ftp.progress = null;
            then(() -> go(() -> sessions(ftp, "mpdsrecorder/gtlo", sorted)));
        });
    }

    private void sessions(Store files, String gtlo, String note) {
        work("Sessions", "Reading...", () -> {
            if (files == ftp) ftp.wake();
            List<String> found = Recordings.sessions(files, gtlo);
            then(() -> {
                clear("Which session?", found.isEmpty() ? "No recordings yet. Play a round with the recorder first."
                        : (note.isEmpty() ? "Newest first." : note + "\n\nNewest first."));
                for (String name : found)
                    button(name, () -> go(() -> session(files, Store.join(gtlo, name), name)));
                if (!found.isEmpty())
                    button("Pick from several sessions", () -> go(() -> across(files, gtlo, found)));
            });
        });
    }

    private void session(Store files, String folder, String name) {
        work(name, "Reading...", () -> {
            if (files == ftp) ftp.wake();
            List<Recordings.Run> runs = Recordings.runs(files, folder, name);
            for (Recordings.Run r : runs) r.wifi = files instanceof FtpStore;
            then(() -> scores(name, runs));
        });
    }

    /** Single runs, whole sessions, or a mix of both. */
    private void across(Store files, String gtlo, List<String> names) {
        work("Reading every session", "This can take a moment.", () -> {
            if (files == ftp) ftp.wake();
            List<List<Recordings.Run>> all = new ArrayList<>();
            for (String name : names) {
                List<Recordings.Run> runs = Recordings.runs(files, Store.join(gtlo, name), name);
                for (Recordings.Run r : runs) r.wifi = files instanceof FtpStore;
                all.add(runs);
            }
            then(() -> {
                clear("Pick runs", "Tick single runs, or a session's name to take all of it.");
                List<CheckBox> boxes = new ArrayList<>();
                List<Recordings.Run> listed = new ArrayList<>();
                for (int s = 0; s < names.size(); s++) {
                    CheckBox whole = new CheckBox(this);
                    whole.setText(names.get(s) + " (whole session)");
                    whole.setTextSize(18);
                    page.addView(whole);
                    List<CheckBox> mine = new ArrayList<>();
                    for (Recordings.Run run : all.get(s)) {
                        CheckBox box = new CheckBox(this);
                        box.setText("      " + run.label());
                        page.addView(box);
                        mine.add(box);
                        boxes.add(box);
                        listed.add(run);
                    }
                    whole.setOnCheckedChangeListener((b, on) -> {
                        for (CheckBox box : mine) box.setChecked(on);
                    });
                }
                Spinner quality = qualitySpinner();
                CheckBox wide = wideBox();
                button("Make the videos", () -> {
                    List<Recordings.Run> picked = ticked(listed, boxes);
                    List<int[]> chars = new ArrayList<>();
                    for (Recordings.Run run : picked) chars.add(run.chars);
                    if (!picked.isEmpty()) start(picked, chars, quality, wide);
                });
                button("Only save the replay files", () -> {
                    List<Recordings.Run> picked = ticked(listed, boxes);
                    if (!picked.isEmpty()) work("Saving replays", "One moment.", () -> {
                        for (Recordings.Run run : picked) keep(run);
                        then(() -> new AlertDialog.Builder(this)
                                .setMessage("Saved " + picked.size() + " replay file(s).")
                                .setPositiveButton("OK", null).show());
                        then(() -> across(files, gtlo, names));
                    });
                });
            });
        });
    }

    private List<Recordings.Run> ticked(List<Recordings.Run> runs, List<CheckBox> boxes) {
        List<Recordings.Run> picked = new ArrayList<>();
        for (int i = 0; i < runs.size(); i++)
            if (boxes.get(i).isChecked()) picked.add(runs.get(i));
        return picked;
    }

    private void scores(String title, List<Recordings.Run> runs) {
        clear(title, runs.isEmpty() ? "There are no runs here." : "Which score? Best first.");
        for (Recordings.Run run : runs) button(run.label(), () -> go(() -> options(run)));
        if (runs.size() > 1) button("Render several at once", () -> go(() -> several(runs)));
    }

    private Spinner spinner(String label, String[] choices, int selected) {
        TextView t = new TextView(this);
        t.setText(label);
        page.addView(t);
        Spinner s = new Spinner(this);
        s.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, choices));
        s.setSelection(selected);
        s.setMinimumHeight((int) (48 * getResources().getDisplayMetrics().density));
        page.addView(s);
        return s;
    }

    private void options(Recordings.Run run) {
        clear(run.score / 10 + "." + run.score % 10 + " in.",
                run.recorded ? "Characters are set to the ones you played with."
                        : "This replay has no characters saved.");
        Spinner[] who = new Spinner[run.chars.length];
        for (int i = 0; i < who.length; i++)
            who[i] = spinner(i == 0 ? "You" : who.length == 2 ? "COM" : "COM " + i, Recordings.NAMES, run.chars[i]);
        Spinner quality = qualitySpinner();
        CheckBox wide = wideBox();
        button("Make the video", () -> {
            int[] chars = new int[who.length];
            boolean[] used = new boolean[8];
            for (int i = 0; i < who.length; i++) {
                chars[i] = who[i].getSelectedItemPosition();
                if (used[chars[i]]) {
                    status.setText("Each player needs a different character.");
                    return;
                }
                used[chars[i]] = true;
            }
            start(Collections.singletonList(run), Collections.singletonList(chars), quality, wide);
        });
    }

    private Spinner qualitySpinner() {
        return spinner("Video quality", new String[] {
                "Original - looks like the DS", "HD - smooth 3D (takes longer)",
                "Ultra HD - smooth 3D, bigger (takes longest)" },
                getPreferences(MODE_PRIVATE).getInt("quality", 0));
    }

    private CheckBox wideBox() {
        CheckBox box = new CheckBox(this);
        box.setText("Widescreen 16:9, screens in the middle (recommended)");
        box.setChecked(true);
        page.addView(box);
        return box;
    }

    private void several(List<Recordings.Run> runs) {
        clear("Render several", "Tick the runs you want. Characters are the ones saved with each run.");
        List<CheckBox> boxes = new ArrayList<>();
        for (Recordings.Run run : runs) {
            CheckBox box = new CheckBox(this);
            box.setText(run.label());
            page.addView(box);
            boxes.add(box);
        }
        Spinner quality = qualitySpinner();
        CheckBox wide = wideBox();
        button("Make the videos", () -> {
            List<Recordings.Run> picked = new ArrayList<>();
            List<int[]> chars = new ArrayList<>();
            for (int i = 0; i < runs.size(); i++)
                if (boxes.get(i).isChecked()) {
                    picked.add(runs.get(i));
                    chars.add(runs.get(i).chars);
                }
            if (!picked.isEmpty()) start(picked, chars, quality, wide);
        });
    }

    /** Asks what needs asking, then renders. */
    private void start(List<Recordings.Run> runs, List<int[]> chars, Spinner quality, CheckBox wide) {
        int q = quality.getSelectedItemPosition();
        getPreferences(MODE_PRIVATE).edit().putInt("quality", q).apply();
        boolean widescreen = wide.isChecked();
        Runnable ready = () -> {
            if (!runs.get(0).wifi) render(runs, chars, q, widescreen, false);
            else new AlertDialog.Builder(this)
                    .setMessage("Also save the replay file(s) on this phone?")
                    .setPositiveButton("Save a copy", (d, w) -> render(runs, chars, q, widescreen, true))
                    .setNegativeButton("Just the video", (d, w) -> render(runs, chars, q, widescreen, false))
                    .show();
        };
        if (widescreen) ready.run();
        else new AlertDialog.Builder(this)
                .setMessage("Make a tall video? YouTube may turn it into a Short and crop it, "
                        + "which makes the run harder to read.")
                .setPositiveButton("Yes, make it tall", (d, w) -> ready.run())
                .setNegativeButton("Go back", null)
                .show();
    }

    /** Copies a replay to Downloads, named by its score. Android adds (1), (2)... to repeats. */
    private void keep(Recordings.Run run) throws IOException {
        String name = run.score / 10 + "." + run.score % 10 + "in.mprp";
        if (Build.VERSION.SDK_INT >= 29) {
            ContentValues values = new ContentValues();
            values.put(MediaStore.Downloads.DISPLAY_NAME, name);
            values.put(MediaStore.Downloads.MIME_TYPE, "application/octet-stream");
            values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/MPDS Renderer");
            Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
            if (uri == null) throw new IOException("Could not save the replay.");
            try (OutputStream out = getContentResolver().openOutputStream(uri)) {
                out.write(run.data);
            }
        } else {
            File folder = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), to = new File(folder, name);
            for (int n = 1; to.exists(); n++) to = new File(folder, name.replace(".mprp", " (" + n + ").mprp"));
            try (OutputStream out = new FileOutputStream(to)) {
                out.write(run.data);
            }
        }
    }

    private void render(List<Recordings.Run> runs, List<int[]> chars, int quality, boolean wide, boolean keepReplays) {
        work("Making the video", "Keep the app open.", () -> {
            long began = SystemClock.elapsedRealtime();
            if (keepReplays) for (Recordings.Run run : runs) keep(run);
            copy(getAssets().open("render.sav"), new FileOutputStream(file("render.sav")));
            for (int i = 0; i < runs.size(); i++) {
                Recordings.Run run = runs.get(i);
                String which = runs.size() > 1 ? "Video " + (i + 1) + " of " + runs.size() + "\n" : "";
                try (OutputStream out = new FileOutputStream(file("run.mprp"))) {
                    out.write(run.data);
                }
                File out = file("video.mp4");
                new RenderJob(getFilesDir(), (message, percent) -> say(which + message + "\nKeep the app open.", percent))
                        .run(out, chars.get(i), quality, wide);
                String name = (run.video + new String[] { "", " HD", " Ultra HD" }[quality])
                        .replaceAll("[\\\\/:*?\"<>|]", "");
                save(out, name + ".mp4", (SystemClock.elapsedRealtime() - began) / 1000, i == runs.size() - 1);
            }
        });
    }

    /** Puts the video where the phone's gallery can see it. */
    private void save(File video, String name, long seconds, boolean last) throws IOException {
        if (Build.VERSION.SDK_INT >= 29) {
            ContentValues values = new ContentValues();
            values.put(MediaStore.Video.Media.DISPLAY_NAME, name);
            values.put(MediaStore.Video.Media.MIME_TYPE, "video/mp4");
            values.put(MediaStore.Video.Media.RELATIVE_PATH, Environment.DIRECTORY_MOVIES + "/MPDS Renderer");
            Uri uri = getContentResolver().insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, values);
            if (uri == null) throw new IOException("Could not save the video.");
            copy(new FileInputStream(video), getContentResolver().openOutputStream(uri));
            video.delete();
            if (last) done(uri, seconds, "Saved in Movies/MPDS Renderer.");
        } else {
            File kept = new File(getExternalFilesDir(Environment.DIRECTORY_MOVIES), name);
            copy(new FileInputStream(video), new FileOutputStream(kept));
            video.delete();
            MediaScannerConnection.scanFile(this, new String[] { kept.getPath() }, new String[] { "video/mp4" },
                    (path, uri) -> { if (last) done(uri, seconds, "Saved: " + path); });
        }
    }

    private void done(Uri uri, long seconds, String where) {
        then(() -> {
            clear("Done", "Made in " + seconds + " seconds.\n\n" + where);
            if (uri != null) {
                button("Watch video", () -> open(Intent.ACTION_VIEW, uri));
                button("Share video", () -> open(Intent.ACTION_SEND, uri));
            }
            button("Back to the start", this::restart);
        });
    }

    private void open(String action, Uri video) {
        Intent intent = new Intent(action);
        if (action.equals(Intent.ACTION_SEND)) {
            intent.setType("video/mp4");
            intent.putExtra(Intent.EXTRA_STREAM, video);
        } else intent.setDataAndType(video, "video/mp4");
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        startActivity(Intent.createChooser(intent, null));
    }

    // ---- picking files and folders ----
    private void pick(int what) {
        Intent intent;
        if (what == PICK_FOLDER || what == PICK_SETUP) intent = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        else {
            intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            intent.setType("*/*");
        }
        startActivityForResult(intent, what);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (result != RESULT_OK || data == null || working) return;
        Uri chosen = data.getData();
        if (request == PICK_ROM) work("Choosing game", "Copying...", () -> takeRom(chosen));
        else if (request == PICK_FILE) work("Opening", "Reading...", () -> openFile(chosen));
        else if (request == PICK_FOLDER) work("Reading the card", "Looking for recordings...", () -> openFolder(chosen));
        else if (request == PICK_SETUP) work("Setting up", "Copying ftpd...", () -> installFtpd(chosen));
    }

    private void openFolder(Uri chosen) throws IOException {
        Store files = new TreeStore(getContentResolver(), chosen);
        List<String> names = files.names("");
        // the card itself, the mpdsrecorder folder, gtlo, or one session
        String base = names.contains("mpdsrecorder") ? "mpdsrecorder" : "";
        List<String> inside = files.names(base);
        if (inside.contains("pending.bin") || inside.contains("gtlo")) {
            String sorted = Recordings.sort(files, base);
            then(() -> go(() -> sessions(files, Store.join(base, "gtlo"), sorted)));
        } else if (!Recordings.sessions(files, "").isEmpty()) {
            then(() -> go(() -> sessions(files, "", "")));
        } else {
            List<Recordings.Run> runs = Recordings.runs(files, "", "Session");
            if (runs.isEmpty()) throw new IOException("No recordings found there. Choose your SD card, "
                    + "or its mpdsrecorder folder.");
            then(() -> go(() -> scores("Which run?", runs)));
        }
    }

    private void openFile(Uri chosen) throws IOException {
        java.io.ByteArrayOutputStream bytes = new java.io.ByteArrayOutputStream();
        copy(getContentResolver().openInputStream(chosen), bytes);
        byte[] data = bytes.toByteArray();
        Recordings.Run one = Recordings.describe(data);
        if (one != null) then(() -> go(() -> options(one)));
        else {
            List<Recordings.Run> runs = Recordings.inPending(data);
            if (runs.isEmpty()) throw new IOException("There are no runs in that file.");
            then(() -> go(() -> scores("Unsorted runs", runs)));
        }
    }

    private void installFtpd(Uri chosen) throws IOException {
        Store card = new TreeStore(getContentResolver(), chosen);
        if (!card.names("").contains("Nintendo 3DS"))
            throw new IOException("That does not look like a 3DS SD card (no \"Nintendo 3DS\" folder). "
                    + "Choose the top level of the card.");
        for (String[] kind : new String[][] { { "3dsx", "3ds" }, { "cia", "cias" } }) {
            card.mkdir(kind[1]);
            for (String name : new String[] { "ftpd-classic." + kind[0], "ftpd-LICENSE.txt" }) {
                java.io.ByteArrayOutputStream bytes = new java.io.ByteArrayOutputStream();
                copy(getAssets().open(name), bytes);
                card.put(kind[1] + "/" + name, bytes.toByteArray());
            }
        }
        then(() -> {
            clear("Done", "Eject the card safely and put it back in your 3DS.\n\nHomebrew Launcher: choose ftpd.\n\n"
                    + "HOME Menu: open FBI, choose SD, cias, ftpd-classic.cia, then \"Install and delete CIA\".");
            button("Back to the start", this::restart);
        });
    }

    /** The mod's code, near the start of the game, points at its own variables (at 0x02002540). */
    private static boolean has1080HzMod(File rom) throws IOException {
        byte[] code = new byte[0x2000];
        try (RandomAccessFile in = new RandomAccessFile(rom, "r")) {
            if (in.length() < 0x8000) return false;
            in.seek(0x6000);
            in.readFully(code);
        }
        for (int i = 0; i < code.length; i += 4)
            if (code[i] == 0x40 && code[i + 1] == 0x25 && code[i + 2] == 0 && code[i + 3] == 0x02) return true;
        return false;
    }

    private void takeRom(Uri from) throws IOException {
        File part = file("rom.part");
        copy(getContentResolver().openInputStream(from), new FileOutputStream(part));
        byte[] head = new byte[32];
        try (InputStream in = new FileInputStream(part)) {
            if (in.read(head) < 32 || !new String(head, 12, 4).equals("A8TE")) {
                part.delete();
                throw new IOException("That is not Mario Party DS (USA). Choose your .nds game file.");
            }
        }
        if (!has1080HzMod(part)) {
            part.delete();
            throw new IOException("That game does not have the 1080Hz mod. The 60Hz CPS overlay mod does not work.");
        }
        if (!part.renameTo(file("rom.nds"))) throw new IOException("Could not keep the game. Is the phone full?");
        // saved menu positions belong to the old copy of the game
        File[] old = getFilesDir().listFiles((folder, name) -> name.endsWith(".dst"));
        if (old != null) for (File f : old) f.delete();
        then(this::restart);
    }

    private static void copy(InputStream from, OutputStream to) throws IOException {
        try (InputStream in = from; OutputStream out = to) {
            byte[] piece = new byte[65536];
            for (int n; (n = in.read(piece)) > 0; ) out.write(piece, 0, n);
        }
    }
}
