package com.denny82044.mpdsrenderergtlo;
public class T {
    public static void main(String[] a) throws Exception {
        FtpStore f = new FtpStore("127.0.0.1", 5000);
        String base = "tmp/and/card/a/mpdsrecorder";
        System.out.println(Recordings.sort(f, base));
        System.out.println("again: [" + Recordings.sort(f, base) + "]");
        f.wake();
        for (String s : Recordings.sessions(f, base + "/gtlo")) {
            System.out.println(s);
            for (Recordings.Run r : Recordings.runs(f, base + "/gtlo/" + s, s)) System.out.println("  " + r.label() + " | " + r.video);
        }
        System.out.println("missing: " + f.names("tmp/and/card/nothing"));
        f.close();
    }
}
