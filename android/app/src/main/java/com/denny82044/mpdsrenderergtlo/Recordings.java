package com.denny82044.mpdsrenderergtlo;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Calendar;
import java.util.GregorianCalendar;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** What the recorder writes: replays, and pending.bin, which holds the newest session unsorted. */
final class Recordings {
    static final String[] NAMES = { "Mario", "Luigi", "Wario", "Yoshi", "Peach", "Daisy", "Waluigi", "Toad" };
    static final long INFO_AT = 0x4BCC00, SLOTS_AT = 0x4BD000, SLOT = 0x10000;
    private static final String[] MONTHS = { "January", "February", "March", "April", "May", "June", "July",
            "August", "September", "October", "November", "December" };

    /** One run that can be rendered. */
    static final class Run {
        byte[] data;
        int score;                 // tenths of an inch
        int[] chars = { 0, 1 };    // you, then the COM(s)
        boolean wifi;            // fetched from the 3DS over Wi-Fi
        boolean recorded;          // were the characters saved with it?
        String name, video;

        String label() {
            StringBuilder who = new StringBuilder(NAMES[chars[0]] + " vs " + NAMES[chars[1]]);
            for (int i = 2; i < chars.length; i++) who.append(", ").append(NAMES[chars[i]]);
            return score / 10 + "." + score % 10 + " in.  (" + (recorded ? who : "characters not recorded") + ")" + name;
        }
    }

    private static int le32(byte[] d, int at) {
        return (d[at] & 255) | (d[at + 1] & 255) << 8 | (d[at + 2] & 255) << 16 | (d[at + 3] & 255) << 24;
    }

    private static boolean is(byte[] d, String magic) {
        return d.length >= 16 && new String(d, 0, 4).equals(magic);
    }

    /** Null if this is not a replay. */
    static Run describe(byte[] data) {
        if (!(is(data, "MPRP") || is(data, "MPR2") || is(data, "MPR3"))) return null;
        Run run = new Run();
        run.data = data;
        int info = le32(data, 12);
        run.score = info & 0xFFFF;
        if (info < 0) run.chars = new int[] { 0, 1, 2, 3 };  // the top bit: four players
        if ((info & (1 << 24)) != 0) {
            run.recorded = true;
            int[] shifts = { 16, 20, 25, 28 };
            for (int i = 0; i < run.chars.length; i++) run.chars[i] = (info >> shifts[i]) & 7;
        }
        run.name = "";
        run.video = run.score / 10 + "." + run.score % 10 + " in";
        return run;
    }

    /** The runs still inside a whole pending.bin. */
    static List<Run> inPending(byte[] data) {
        List<Run> runs = new ArrayList<>();
        for (long at = SLOTS_AT; at + 16 <= data.length; at += SLOT) {
            Run run = describe(Arrays.copyOfRange(data, (int) at, (int) Math.min(at + SLOT, data.length)));
            if (run != null && le32(run.data, 4) > 0 && le32(run.data, 4) <= 4095) runs.add(run);
        }
        runs.sort((a, b) -> b.score - a.score);
        return runs;
    }

    static int sessionNumber(String name) {
        Matcher m = Pattern.compile("Session (\\d+)").matcher(name);
        return m.lookingAt() ? Integer.parseInt(m.group(1)) : 0;
    }

    /** Sessions, newest first. */
    static List<String> sessions(Store files, String gtlo) throws IOException {
        List<String> found = new ArrayList<>();
        for (String name : files.names(gtlo)) if (sessionNumber(name) > 0) found.add(name);
        found.sort((a, b) -> sessionNumber(b) - sessionNumber(a));
        return found;
    }

    /** Every replay in a session folder, best score first. */
    static List<Run> runs(Store files, String session, String sessionName) throws IOException {
        List<Run> runs = new ArrayList<>();
        for (String folder : files.names(session)) {
            if (!files.names(Store.join(session, folder)).contains("replay.mprp")) continue;
            Run run = describe(files.readAll(Store.join(session, folder) + "/replay.mprp"));
            if (run == null) continue;
            Matcher again = Pattern.compile("\\((\\d+)\\)$").matcher(folder);
            if (again.find()) run.name = "  take " + again.group(1);
            run.video = sessionName + " - " + folder;
            runs.add(run);
        }
        runs.sort((a, b) -> b.score - a.score);
        return runs;
    }

    /**
     * Sorts pending.bin into gtlo/Session N - date at time/score in/replay.mprp beside it,
     * exactly as the console does. Returns "" if there was nothing new.
     */
    static String sort(Store files, String base) throws IOException {
        if (!files.names(base).contains("pending.bin")) return "";
        String pending = Store.join(base, "pending.bin");
        byte[] info = files.read(pending, INFO_AT, 8);
        long started = info.length == 8 && new String(info, 0, 4).equals("MPSI")
                ? le32(info, 4) & 0xFFFFFFFFL
                : (System.currentTimeMillis() + TimeZone.getDefault().getOffset(System.currentTimeMillis())) / 1000;
        String gtlo = Store.join(base, "gtlo"), session = null, sessionName = null;
        int moved = 0, number = 0;
        for (int slot = 0; slot < 200; slot++) {
            long at = SLOTS_AT + slot * SLOT;
            byte[] head = files.read(pending, at, 16);
            if (head.length < 16) break;
            if (!(is(head, "MPR2") || is(head, "MPR3"))) continue;
            int count = le32(head, 4), extra = le32(head, 12);
            if (count <= 0 || count > 4095) continue;
            int size = count * (is(head, "MPR3") ? 16 : 12);
            byte[] samples = files.read(pending, at + 16, size);
            if (samples.length != size) continue;
            if (session == null) {
                files.mkdir(gtlo);
                for (String name : files.names(gtlo)) number = Math.max(number, sessionNumber(name));
                number++;
                Calendar t = new GregorianCalendar(TimeZone.getTimeZone("UTC"), Locale.US);
                t.setTimeInMillis(started * 1000);
                sessionName = String.format(Locale.US, "Session %d - %d %s %d at %02d.%02d", number,
                        t.get(Calendar.DAY_OF_MONTH), MONTHS[t.get(Calendar.MONTH)], t.get(Calendar.YEAR),
                        t.get(Calendar.HOUR_OF_DAY), t.get(Calendar.MINUTE));
                session = Store.join(gtlo, sessionName);
                files.mkdir(session);
            }
            int score = extra & 0xFFFF;
            String first = score / 10 + "." + score % 10 + " in", name = first;
            List<String> taken = files.names(session);
            for (int n = 2; taken.contains(name); n++) name = first + " (" + n + ")";
            String folder = Store.join(session, name);
            files.mkdir(folder);
            byte[] replay = new byte[16 + size];
            System.arraycopy(head, 0, replay, 0, 16);
            for (int k = 0; k < 4; k++) replay[8 + k] = (byte) (number >> (8 * k));
            System.arraycopy(samples, 0, replay, 16, size);
            files.put(folder + "/replay.mprp", replay);
            files.overwrite(pending, at, new byte[16]);  // only forget a run once it is safely copied
            moved++;
        }
        return moved == 0 ? "" : "Sorted " + moved + " new run(s) into \"" + sessionName + "\".";
    }
}
