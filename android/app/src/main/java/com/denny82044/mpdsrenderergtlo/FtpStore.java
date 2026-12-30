package com.denny82044.mpdsrenderergtlo;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The 3DS's SD card through the ftpd app. A download is never cut off part way:
 * ftpd on the 3DS cannot cope with that.
 */
final class FtpStore implements Store {
    interface Progress { void at(int percent); }

    Progress progress;
    private final String host;
    private final int port;
    private Socket control;
    private BufferedReader replies;
    private String tailPath;     // the last big download is kept, and answers later reads
    private long tailStart;
    private byte[] tail;

    FtpStore(String host, int port) throws IOException {
        this.host = host;
        this.port = port;
        connect(8000);
    }

    private void connect(int timeout) throws IOException {
        close();
        control = new Socket();
        control.connect(new InetSocketAddress(host, port), timeout);
        control.setSoTimeout(30000);
        replies = new BufferedReader(new InputStreamReader(control.getInputStream(), StandardCharsets.UTF_8));
        expect(reply(), 220);
        int code = code(send("USER anonymous"));
        if (code == 331) expect(send("PASS phone"), 230);
        expect(send("TYPE I"), 200);
    }

    void close() {
        if (control == null) return;
        try { send("QUIT"); } catch (IOException ignored) { }
        try { control.close(); } catch (IOException ignored) { }
        control = null;
    }

    /** The connection drops while a video renders; open it again if so. */
    void wake() throws IOException {
        try {
            expect(send("NOOP"), 200);
        } catch (IOException gone) {
            connect(8000);
        }
    }

    private String reply() throws IOException {
        String line = replies.readLine();
        if (line == null) throw new IOException("The 3DS closed the connection.");
        if (line.length() > 3 && line.charAt(3) == '-') {
            String end = line.substring(0, 3) + " ";
            do {
                line = replies.readLine();
                if (line == null) throw new IOException("The 3DS closed the connection.");
            } while (!line.startsWith(end));
        }
        return line;
    }

    private String send(String command) throws IOException {
        control.getOutputStream().write((command + "\r\n").getBytes(StandardCharsets.UTF_8));
        control.getOutputStream().flush();
        return reply();
    }

    private static int code(String line) {
        try { return Integer.parseInt(line.substring(0, 3)); } catch (RuntimeException e) { return 0; }
    }

    private static void expect(String line, int wanted) throws IOException {
        if (code(line) / 100 != wanted / 100) throw new IOException("The 3DS said: " + line);
    }

    private Socket data() throws IOException {
        String line = send("PASV");
        expect(line, 227);
        Matcher m = Pattern.compile("(\\d+),(\\d+),(\\d+),(\\d+),(\\d+),(\\d+)").matcher(line);
        if (!m.find()) throw new IOException("The 3DS said: " + line);
        Socket s = new Socket();
        s.connect(new InetSocketAddress(host, Integer.parseInt(m.group(5)) * 256 + Integer.parseInt(m.group(6))), 10000);
        s.setSoTimeout(30000);
        return s;
    }

    /** Null if the server refuses, for instance because there is no such file. */
    private byte[] download(String command, long at, long total) throws IOException {
        try (Socket s = data()) {
            if (at > 0) expect(send("REST " + at), 350);
            String first = send(command);
            if (code(first) >= 400) return null;
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            InputStream in = s.getInputStream();
            byte[] piece = new byte[32768];
            for (int n; (n = in.read(piece)) >= 0; ) {
                out.write(piece, 0, n);
                if (progress != null && total > 0) progress.at((int) Math.min(100, out.size() * 100L / total));
            }
            expect(reply(), 226);
            return out.toByteArray();
        }
    }

    private void upload(String command, long at, byte[] what) throws IOException {
        try (Socket s = data()) {
            if (at > 0) expect(send("REST " + at), 350);
            expect(send(command), 150);
            OutputStream out = s.getOutputStream();
            out.write(what);
            out.flush();
            s.shutdownOutput();
        }
        expect(reply(), 226);
    }

    private long size(String path) throws IOException {
        String line = send("SIZE /" + path);
        expect(line, 213);
        return Long.parseLong(line.substring(4).trim());
    }

    @Override public List<String> names(String folder) throws IOException {
        List<String> found = new ArrayList<>();
        byte[] list = download("MLSD /" + folder, 0, 0);
        if (list == null) return found;
        for (String line : new String(list, StandardCharsets.UTF_8).split("\r?\n")) {
            int space = line.indexOf(' ');
            if (space < 0) continue;
            String name = line.substring(space + 1);
            if (!name.equals(".") && !name.equals("..")) found.add(name);
        }
        return found;
    }

    @Override public byte[] readAll(String path) throws IOException {
        byte[] data = download("RETR /" + path, 0, 0);
        if (data == null) throw new IOException("Not found on the 3DS: " + path);
        return data;
    }

    @Override public byte[] read(String path, long at, int size) throws IOException {
        if (!path.equals(tailPath) || at < tailStart) {
            byte[] got = download("RETR /" + path, at, size(path) - at);
            if (got == null) throw new IOException("Not found on the 3DS: " + path);
            tailPath = path;
            tailStart = at;
            tail = got;
        }
        int from = (int) Math.min(at - tailStart, tail.length);
        return Arrays.copyOfRange(tail, from, Math.min(from + size, tail.length));
    }

    @Override public void overwrite(String path, long at, byte[] data) throws IOException {
        long before = size(path);
        upload("STOR /" + path, at, data);
        if (size(path) != before) throw new IOException("The FTP app cut pending.bin short. Please use ftpd.");
        if (path.equals(tailPath) && at >= tailStart && at - tailStart + data.length <= tail.length)
            System.arraycopy(data, 0, tail, (int) (at - tailStart), data.length);
    }

    @Override public void put(String path, byte[] data) throws IOException {
        upload("STOR /" + path, 0, data);
        if (!Arrays.equals(readAll(path), data)) throw new IOException(path + " did not arrive properly.");
    }

    @Override public void mkdir(String path) throws IOException {
        String line = send("MKD /" + path);
        if (code(line) < 300) return;
        int slash = path.lastIndexOf('/');
        if (!names(slash < 0 ? "" : path.substring(0, slash)).contains(path.substring(slash + 1)))
            throw new IOException("The 3DS said: " + line);
    }

    /** Is there an FTP server here, on a card that our recorder has used? */
    static boolean hasRecorder(String host, int port) {
        try {
            FtpStore there = new FtpStore(host, port, 1500);
            try {
                return there.names("").contains("mpdsrecorder");
            } finally {
                there.close();
            }
        } catch (IOException | RuntimeException nothing) {
            return false;
        }
    }

    private FtpStore(String host, int port, int timeout) throws IOException {
        this.host = host;
        this.port = port;
        connect(timeout);
    }
}
