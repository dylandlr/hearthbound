package dev.hearthbound.world;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.Arrays;

/** The controller preallocates this bounded receiver file outside the disposable world. */
final class CropWitnessStore implements AutoCloseable {
    private final int stride;
    private static final int RECORDS = 14;
    private final FileChannel file;
    private final FileLock lock;
    private int next;

    private CropWitnessStore(FileChannel file, FileLock lock, int stride) {
        this.stride = stride;
        this.file = file;
        this.lock = lock;
    }

    static CropWitnessStore open(Path path, String world, String run, String context, int stride) throws IOException {
        var file = FileChannel.open(path, StandardOpenOption.READ, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS);
        try {
            var lock = file.tryLock();
            if (lock == null || file.size() != (RECORDS + 1L) * stride)
                throw new IOException("receiver unavailable or capacity mismatch");
            var image = ByteBuffer.allocate((RECORDS + 1) * stride);
            while (image.hasRemaining()) if (file.read(image) <= 0) throw new IOException("short receiver file");
            byte[] header = ("HB-PHYSICAL-1\n" + world + "\n" + run + "\n" + context + "\n").getBytes(StandardCharsets.US_ASCII);
            if (!Arrays.equals(image.array(), Arrays.copyOf(header, image.capacity())))
                throw new IOException("foreign receiver or prior attempt");
            return new CropWitnessStore(file, lock, stride);
        } catch (IOException | RuntimeException e) {
            file.close();
            throw e;
        }
    }

    void capture(int index, byte[] data) throws IOException {
        if (index != next || index >= RECORDS || data.length == 0 || data.length >= stride || !lock.isValid()
                || file.size() != (RECORDS + 1L) * stride) throw new IOException("receiver capacity or sequence mismatch");
        file.position((index + 1L) * stride);
        var record = ByteBuffer.wrap(data);
        while (record.hasRemaining()) if (file.write(record) <= 0) throw new IOException("receiver write stalled");
        file.force(true);
        next++;
    }

    @Override public void close() throws IOException { file.close(); }
}
