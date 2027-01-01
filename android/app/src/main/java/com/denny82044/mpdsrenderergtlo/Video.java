package com.denny82044.mpdsrenderergtlo;

import android.media.Image;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.media.MediaMuxer;

import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;

/** The phone's own video and sound encoders: pictures in one at a time, then the WAV, then join them. */
final class Video {
    private static final double FPS = 59.8261;

    /** Puts the current emulator picture into the encoder's three colour planes. */
    interface Painter { void paint(int scale, Image.Plane[] planes); }

    /** One encoder writing one file. */
    private static final class Track {
        final MediaCodec codec;
        final MediaMuxer muxer;
        private final MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        private int track = -1;

        Track(MediaFormat format, File to) throws IOException {
            codec = MediaCodec.createEncoderByType(format.getString(MediaFormat.KEY_MIME));
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            codec.start();
            muxer = new MediaMuxer(to.getPath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
        }

        int input() {
            for (int tries = 0; tries < 2000; tries++) {
                int i = codec.dequeueInputBuffer(5000);
                if (i >= 0) return i;
                drain(false);
            }
            throw new IllegalStateException("The phone's encoder stopped taking data.");
        }

        void drain(boolean toTheEnd) {
            int idle = 0;
            while (idle < 2000) {
                int i = codec.dequeueOutputBuffer(info, toTheEnd ? 5000 : 0);
                if (i == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    track = muxer.addTrack(codec.getOutputFormat());
                    muxer.start();
                } else if (i >= 0) {
                    ByteBuffer data = codec.getOutputBuffer(i);
                    if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0)
                        muxer.writeSampleData(track, data, info);
                    codec.releaseOutputBuffer(i, false);
                    if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) return;
                } else if (!toTheEnd) {
                    return;
                } else idle++;
            }
            throw new IllegalStateException("The phone's encoder did not finish.");
        }

        void end(long time) {
            int i = input();
            codec.queueInputBuffer(i, 0, 0, time, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
            drain(true);
            muxer.stop();
            close();
        }

        void close() {
            try { codec.release(); } catch (RuntimeException ignored) { }
            try { muxer.release(); } catch (RuntimeException ignored) { }
        }
    }

    private final Track video;
    private final int scale;
    final int width;

    private static int widthFor(int fits, boolean wide) {
        return wide ? (384 * fits * 16 / 9 + 15) / 16 * 16 : 256 * fits;
    }
    private long frames;

    Video(File to, int wanted, boolean wide) throws IOException {
        // older phones' encoders may not manage the size asked for
        int fits = wanted;
        while (fits > 2 && !supports(widthFor(fits, wide), 384 * fits)) fits--;
        scale = fits;
        width = widthFor(fits, wide);
        MediaFormat f = MediaFormat.createVideoFormat("video/avc", width, 384 * scale);
        f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
        f.setInteger(MediaFormat.KEY_BIT_RATE, 4_000_000 * scale);
        f.setInteger(MediaFormat.KEY_FRAME_RATE, 60);
        f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1);
        f.setInteger(MediaFormat.KEY_COLOR_STANDARD, MediaFormat.COLOR_STANDARD_BT601_NTSC);
        f.setInteger(MediaFormat.KEY_COLOR_RANGE, MediaFormat.COLOR_RANGE_LIMITED);
        video = new Track(f, to);
    }

    private static boolean supports(int w, int h) {
        for (MediaCodecInfo c : new android.media.MediaCodecList(android.media.MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
            if (!c.isEncoder()) continue;
            for (String type : c.getSupportedTypes())
                if (type.equalsIgnoreCase("video/avc")
                        && c.getCapabilitiesForType(type).getVideoCapabilities().isSizeSupported(w, h)) return true;
        }
        return false;
    }

    private long videoTime() { return Math.round(frames * 1e6 / FPS); }

    void addFrame(Painter painter) {
        int i = video.input();
        painter.paint(scale, video.codec.getInputImage(i).getPlanes());
        video.codec.queueInputBuffer(i, 0, width * 384 * scale * 3 / 2, videoTime(), 0);
        frames++;
        video.drain(false);
    }

    void finish() { video.end(videoTime()); }

    void close() { video.close(); }

    static void encodeSound(File wav, File to) throws IOException {
        try (RandomAccessFile in = new RandomAccessFile(wav, "r")) {
            // find the samples, and the rate they were recorded at
            int rate = 44100, channels = 2;
            in.seek(12);
            while (true) {
                int name = in.readInt(), size = Integer.reverseBytes(in.readInt());
                long next = in.getFilePointer() + size;
                if (name == 0x666d7420) {          // "fmt "
                    in.readShort();
                    channels = Short.reverseBytes(in.readShort());
                    rate = Integer.reverseBytes(in.readInt());
                } else if (name == 0x64617461) break;  // "data"
                in.seek(next);
            }
            MediaFormat f = MediaFormat.createAudioFormat("audio/mp4a-latm", rate, channels);
            f.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC);
            f.setInteger(MediaFormat.KEY_BIT_RATE, 192_000);
            f.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 16384);
            Track sound = new Track(f, to);
            try {
                byte[] piece = new byte[4096];
                long bytes = 0;
                for (int n; (n = in.read(piece)) > 0; ) {
                    int i = sound.input();
                    ByteBuffer buffer = sound.codec.getInputBuffer(i);
                    buffer.clear();
                    buffer.put(piece, 0, n);
                    sound.codec.queueInputBuffer(i, 0, n, bytes * 1_000_000 / (2L * channels * rate), 0);
                    bytes += n;
                    sound.drain(false);
                }
                sound.end(bytes * 1_000_000 / (2L * channels * rate));
            } finally {
                sound.close();
            }
        }
    }

    /** Puts the picture file and the sound file into one MP4. */
    static void join(File picture, File sound, File to) throws IOException {
        MediaExtractor[] from = { new MediaExtractor(), new MediaExtractor() };
        MediaMuxer muxer = new MediaMuxer(to.getPath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
        try {
            from[0].setDataSource(picture.getPath());
            from[1].setDataSource(sound.getPath());
            int[] track = new int[2];
            for (int k = 0; k < 2; k++) {
                from[k].selectTrack(0);
                track[k] = muxer.addTrack(from[k].getTrackFormat(0));
            }
            muxer.start();
            ByteBuffer data = ByteBuffer.allocate(4 << 20);
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            while (true) {
                long a = from[0].getSampleTime(), b = from[1].getSampleTime();
                if (a < 0 && b < 0) break;
                int k = b < 0 || (a >= 0 && a <= b) ? 0 : 1;
                int size = from[k].readSampleData(data, 0);
                int key = (from[k].getSampleFlags() & MediaExtractor.SAMPLE_FLAG_SYNC) != 0
                        ? MediaCodec.BUFFER_FLAG_KEY_FRAME : 0;
                info.set(0, size, from[k].getSampleTime(), key);
                muxer.writeSampleData(track[k], data, info);
                from[k].advance();
            }
            muxer.stop();
        } finally {
            muxer.release();
            from[0].release();
            from[1].release();
        }
    }
}
