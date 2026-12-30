package com.denny82044.mpdsrenderergtlo;

import java.io.IOException;
import java.util.List;

/** The files of an SD card, however we reach it. Paths are relative, joined with "/". */
interface Store {
    List<String> names(String folder) throws IOException;   // empty if there is no such folder
    byte[] readAll(String path) throws IOException;
    byte[] read(String path, long at, int size) throws IOException;
    void overwrite(String path, long at, byte[] data) throws IOException;  // never changes the length
    void put(String path, byte[] data) throws IOException;  // writes and checks
    void mkdir(String path) throws IOException;

    static String join(String folder, String name) { return folder.isEmpty() ? name : folder + "/" + name; }
}
