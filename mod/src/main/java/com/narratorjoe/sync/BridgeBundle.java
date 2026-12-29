package com.narratorjoe.sync;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.BufferedInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.stream.Stream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

import static java.nio.file.StandardOpenOption.CREATE;
import static java.nio.file.StandardOpenOption.WRITE;

/**
 * The ready-to-run Bridge shipped inside the mod jar, so players never install Python.
 * It is unpacked once per version into the user's data folder and reused by every game instance.
 */
public final class BridgeBundle {
    private static final Logger LOG = LoggerFactory.getLogger("NarratorJoe-Bundle");
    private static final String RESOURCE_DIR = "/narratorjoe-bridge/";

    private BridgeBundle() {}

    /** Must match platform_id() in bridge/packaging/build_bundle.py. */
    static String platformId() {
        String os = System.getProperty("os.name", "").toLowerCase(Locale.ROOT);
        String arch = System.getProperty("os.arch", "").toLowerCase(Locale.ROOT);
        String system = os.contains("win") ? "windows" : os.contains("mac") ? "macos" : "linux";
        return system + "-" + (arch.contains("aarch64") || arch.contains("arm64") ? "arm64" : "x64");
    }

    static String executableName() {
        return platformId().startsWith("windows") ? "narratorjoe-bridge.exe" : "narratorjoe-bridge";
    }

    /** Per-user folder for the bridge, API keys, voice models and logs. Kept out of .minecraft so
     *  sharing a modpack or an instance folder never shares the player's API keys. */
    public static Path dataDirectory() {
        String override = System.getProperty("narratorjoe.dataDir", "");
        if (!override.isBlank()) return Path.of(override);

        Path home = Path.of(System.getProperty("user.home", "."));
        String platform = platformId();
        if (platform.startsWith("windows")) {
            String local = System.getenv("LOCALAPPDATA");
            return (local != null && !local.isBlank() ? Path.of(local) : home.resolve("AppData").resolve("Local"))
                .resolve("NarratorJoe");
        }
        if (platform.startsWith("macos")) {
            return home.resolve("Library").resolve("Application Support").resolve("NarratorJoe");
        }
        String xdg = System.getenv("XDG_DATA_HOME");
        return (xdg != null && !xdg.isBlank() ? Path.of(xdg) : home.resolve(".local").resolve("share"))
            .resolve("narratorjoe");
    }

    public static boolean isEmbedded() {
        return BridgeBundle.class.getResource(RESOURCE_DIR + platformId() + ".id") != null;
    }

    /** Unpacks the embedded bridge if this version is not installed yet and returns its folder. */
    static Path install() throws IOException {
        String id;
        try (InputStream in = open(platformId() + ".id")) {
            id = new String(in.readAllBytes(), StandardCharsets.US_ASCII).trim();
        }
        Path root = dataDirectory().resolve("bridge");
        Path target = root.resolve(id);
        Files.createDirectories(root);
        // Two games may start together: the second waits here and then finds the work done
        try (FileChannel lockFile = FileChannel.open(root.resolve("install.lock"), CREATE, WRITE);
             FileLock ignored = lockFile.lock()) {
            if (!Files.isRegularFile(target.resolve(executableName()))) unpackInto(root, target);
            removeOtherVersions(root, id);
        }
        return target;
    }

    private static void unpackInto(Path root, Path target) throws IOException {
        LOG.info("Installing the NarratorJoe Bridge into {}", target);
        // Unpack aside and rename at the end: an interrupted install is never mistaken for a good one
        Path staging = Files.createTempDirectory(root, "installing-");
        try {
            unzip(staging);
            if (!platformId().startsWith("windows")) {
                staging.resolve(executableName()).toFile().setExecutable(true);
            }
            deleteTree(target);
            Files.move(staging, target);
        } finally {
            deleteTree(staging);
        }
    }

    private static void unzip(Path destination) throws IOException {
        try (ZipInputStream zip = new ZipInputStream(new BufferedInputStream(open(platformId() + ".zip")))) {
            for (ZipEntry entry; (entry = zip.getNextEntry()) != null; ) {
                Path file = destination.resolve(entry.getName()).normalize();
                if (!file.startsWith(destination)) throw new IOException("Unsafe path in bundle: " + entry.getName());
                if (entry.isDirectory()) continue;
                Files.createDirectories(file.getParent());
                Files.copy(zip, file);
            }
        }
    }

    private static InputStream open(String name) throws IOException {
        InputStream in = BridgeBundle.class.getResourceAsStream(RESOURCE_DIR + name);
        if (in == null) throw new IOException("Missing bundled resource " + name);
        return in;
    }

    private static void removeOtherVersions(Path root, String currentId) {
        try (Stream<Path> children = Files.list(root)) {
            children
                .filter(p -> p.getFileName().toString().matches("[0-9a-f]{16}"))
                .filter(p -> !p.getFileName().toString().equals(currentId))
                .forEach(BridgeBundle::retire);
        } catch (IOException e) {
            LOG.debug("Could not clean old bridge versions: {}", e.getMessage());
        }
    }

    /** Deletes an old version unless a game still runs it: Windows refuses to rename a folder in use, so it stays whole. */
    private static void retire(Path version) {
        Path retired = version.resolveSibling("old-" + version.getFileName());
        try {
            deleteTree(retired);
            Files.move(version, retired);
        } catch (IOException e) {
            LOG.debug("Keeping bridge {}: still in use", version.getFileName());
            return;
        }
        deleteTree(retired);
    }

    private static void deleteTree(Path dir) {
        if (!Files.exists(dir)) return;
        try (Stream<Path> walk = Files.walk(dir)) {
            List<Path> deepestFirst = walk.sorted(Comparator.reverseOrder()).toList();
            for (Path p : deepestFirst) Files.deleteIfExists(p);
        } catch (IOException e) {
            LOG.debug("Could not delete {}: {}", dir, e.getMessage()); // e.g. still in use by another instance
        }
    }
}
