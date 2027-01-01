package com.denny82044.mpdsrenderergtlo;

import android.media.Image;

import java.io.File;
import java.io.IOException;

/** One render: the emulator runs here and hands each picture to the video encoder. */
final class RenderJob {
    static { System.loadLibrary("mpdscore"); }

    interface Screen { void progress(String text, int percent); }

    private final File folder;
    private final Screen screen;
    private Video video;

    RenderJob(File folder, Screen screen) {
        this.folder = folder;
        this.screen = screen;
    }

    private native String render(String folder, int[] chars, int detail);

    private native void fill(int width, int scale, java.nio.ByteBuffer y, int yRow, int yStep,
                             java.nio.ByteBuffer u, int uRow, int uStep, java.nio.ByteBuffer v, int vRow, int vStep);

    // called from the emulator
    void say(String text, int percent) { screen.progress(text, percent); }

    void frame() {
        video.addFrame((scale, p) -> fill(video.width, scale,
                p[0].getBuffer(), p[0].getRowStride(), p[0].getPixelStride(),
                p[1].getBuffer(), p[1].getRowStride(), p[1].getPixelStride(),
                p[2].getBuffer(), p[2].getRowStride(), p[2].getPixelStride()));
    }

    /**
     * Makes `to`, and returns a line describing the run.
     * quality: 0 original, 1 HD (3D drawn at 3x), 2 Ultra HD (4x, bigger video).
     */
    String run(File to, int[] chars, int quality, boolean wide) throws IOException {
        File picture = new File(folder, "picture.mp4"), wav = new File(folder, "sound.wav"),
                sound = new File(folder, "sound.m4a");
        wav.delete();
        try {
            video = new Video(picture, quality == 2 ? 4 : 3, wide);
            String answer;
            try {
                answer = render(folder.getAbsolutePath(), chars, quality == 0 ? 1 : quality == 1 ? 3 : 4);
                if (answer.startsWith("-")) throw new IOException(answer.substring(1));
                video.finish();
            } finally {
                video.close();
            }
            screen.progress("Adding the sound...", 99);
            Video.encodeSound(wav, sound);
            Video.join(picture, sound, to);
            return answer.substring(1);
        } finally {
            picture.delete();
            wav.delete();
            sound.delete();
        }
    }
}
