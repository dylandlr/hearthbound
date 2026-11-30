package dev.hearthbound.experiment;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;

/** Standalone bridge for fixture vectors. All identities and marker observations are test inputs. */
public final class CropFixtureCli {
    private static byte[] read(String path, int limit) throws Exception {
        try (var in = Files.newInputStream(Path.of(path))) {
            byte[] bytes = in.readNBytes(limit + 1);
            if (bytes.length > limit) throw new IllegalArgumentException("oversized test input");
            return bytes;
        }
    }

    public static void main(String[] args) throws Exception {
        var scenario = EventScenarios.fromManifest(read(args[1], EventScenarios.MAX_MANIFEST_BYTES));
        var context = new CropFixtureContext(scenario, UUID.fromString(args[2]),
                new CropFixtureContext.Inputs(args[3], args[4], args[5], args[6], args[7]));
        if ("encode".equals(args[0]) && args.length == 8) {
            System.out.write(context.canonical());
            return;
        }
        if (!"verify".equals(args[0]) || args.length != 17)
            throw new IllegalArgumentException("invalid test arguments");
        var marker = args[11].equals("absent") ? null : new CropFixtureContext.Marker(
                UUID.fromString(args[12]), args[13], args[14], args[11].equals("ready"));
        context.verifyBeforeFirstDispatch(args[8], UUID.fromString(args[9]), args[10], marker,
                read(args[15], 8192), Path.of(args[16]));
    }
}
