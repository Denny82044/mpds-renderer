package com.denny82044.mpdsrenderergtlo;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;

import java.io.ByteArrayOutputStream;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** A card or folder the user picked with Android's own folder chooser. */
final class TreeStore implements Store {
    private static final String FOLDER = DocumentsContract.Document.MIME_TYPE_DIR;
    private final ContentResolver resolver;
    private final Uri tree;
    private final Map<String, Map<String, String>> listed = new HashMap<>();  // folder -> name -> id

    TreeStore(ContentResolver resolver, Uri tree) {
        this.resolver = resolver;
        this.tree = tree;
    }

    private Map<String, String> children(String folder) throws IOException {
        Map<String, String> found = listed.get(folder);
        if (found != null) return found;
        String id = folder.isEmpty() ? DocumentsContract.getTreeDocumentId(tree) : find(folder);
        found = new LinkedHashMap<>();
        if (id == null) return found;
        Uri uri = DocumentsContract.buildChildDocumentsUriUsingTree(tree, id);
        try (Cursor c = resolver.query(uri, new String[] { DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME }, null, null, null)) {
            while (c != null && c.moveToNext()) found.put(c.getString(1), c.getString(0));
        }
        listed.put(folder, found);
        return found;
    }

    private String find(String path) throws IOException {
        int slash = path.lastIndexOf('/');
        return children(slash < 0 ? "" : path.substring(0, slash)).get(path.substring(slash + 1));
    }

    private Uri uri(String path) throws IOException {
        String id = find(path);
        if (id == null) throw new IOException("Not found on the card: " + path);
        return DocumentsContract.buildDocumentUriUsingTree(tree, id);
    }

    private Uri create(String path, String type) throws IOException {
        int slash = path.lastIndexOf('/');
        String parent = slash < 0 ? "" : path.substring(0, slash), name = path.substring(slash + 1);
        Uri folder = parent.isEmpty()
                ? DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
                : uri(parent);
        Uri made = DocumentsContract.createDocument(resolver, folder, type, name);
        if (made == null) throw new IOException("Could not write to the card. Is it locked or full?");
        listed.remove(parent);
        return made;
    }

    @Override public List<String> names(String folder) throws IOException {
        return new ArrayList<>(children(folder).keySet());
    }

    @Override public byte[] readAll(String path) throws IOException {
        try (InputStream in = resolver.openInputStream(uri(path))) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] piece = new byte[65536];
            for (int n; (n = in.read(piece)) > 0; ) out.write(piece, 0, n);
            return out.toByteArray();
        }
    }

    @Override public byte[] read(String path, long at, int size) throws IOException {
        try (ParcelFileDescriptor file = resolver.openFileDescriptor(uri(path), "r");
             FileInputStream in = new FileInputStream(file.getFileDescriptor())) {
            FileChannel channel = in.getChannel();
            ByteBuffer data = ByteBuffer.allocate(size);
            while (data.hasRemaining() && channel.read(data, at + data.position()) >= 0) { }
            return Arrays.copyOf(data.array(), data.position());
        }
    }

    @Override public void overwrite(String path, long at, byte[] data) throws IOException {
        try (ParcelFileDescriptor file = resolver.openFileDescriptor(uri(path), "rw");
             FileOutputStream out = new FileOutputStream(file.getFileDescriptor())) {
            ByteBuffer buffer = ByteBuffer.wrap(data);
            while (buffer.hasRemaining()) out.getChannel().write(buffer, at + buffer.position());
            file.getFileDescriptor().sync();
        }
    }

    @Override public void put(String path, byte[] data) throws IOException {
        Uri to = find(path) == null ? create(path, "application/octet-stream") : uri(path);
        try (OutputStream out = resolver.openOutputStream(to, "wt")) {
            out.write(data);
        }
        if (!Arrays.equals(readAll(path), data)) throw new IOException(path + " did not save properly.");
    }

    @Override public void mkdir(String path) throws IOException {
        if (find(path) == null) create(path, FOLDER);
    }
}
