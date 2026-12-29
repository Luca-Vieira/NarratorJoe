package com.narratorjoe.sync;

import com.narratorjoe.config.ModConfig;
import net.fabricmc.loader.api.FabricLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.InvalidPathException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.stream.Stream;

/**
 * Launches and cleanly stops the local Bridge process.
 *
 * - Uses the executable embedded in the mod jar; a source checkout only when configured or when nothing is embedded.
 * - Never spawns a duplicate if the configured WebSocket port is already accepting connections.
 * - The bridge also watches this process, so even a game crash leaves nothing running behind.
 *
 * start/stop may unpack files or wait on a process: call them off the render thread.
 */
public final class BridgeProcessManager {
    private static final Logger LOG = LoggerFactory.getLogger("NarratorJoe-Proc");

    private final ModConfig config;
    private final Object lifecycleLock = new Object();
    private volatile Process managedProcess = null;
    private volatile boolean stoppedByUser = false;
    private volatile String lastStatus = "";
    private boolean shutdownHookRegistered = false;

    public BridgeProcessManager(ModConfig config) {
        this.config = config;
    }

    /** Where to run the bridge from, and the command line that starts it. */
    private record Launch(Path directory, List<String> command) {}

    public boolean isManagedProcessAlive() {
        Process proc = managedProcess;
        return proc != null && proc.isAlive();
    }

    public long managedPid() {
        Process proc = managedProcess;
        return proc != null && proc.isAlive() ? proc.pid() : -1L;
    }

    /** Human-readable outcome of the last start attempt. */
    public String getLastStatus() { return lastStatus; }
    public boolean isStoppedByUser() { return stoppedByUser; }

    public String startIfNeeded() {
        synchronized (lifecycleLock) {
            stoppedByUser = false;
            if (isManagedProcessAlive()) {
                lastStatus = "Bridge já está em execução (PID " + managedPid() + ").";
            } else if (isBridgePortOpen()) {
                LOG.info("Bridge already listening at {}; not starting another one.", config.bridgeUrl);
                lastStatus = "Já existe um Bridge rodando em " + config.bridgeUrl + ".";
            } else {
                lastStatus = launch();
            }
            return lastStatus;
        }
    }

    public String restart() {
        synchronized (lifecycleLock) {
            terminate();
            return startIfNeeded();
        }
    }

    public boolean stop() {
        synchronized (lifecycleLock) {
            stoppedByUser = true;
            return terminate();
        }
    }

    private boolean terminate() {
        Process proc = this.managedProcess;
        this.managedProcess = null;
        if (proc == null) return false;
        LOG.info("Stopping managed NarratorJoe Bridge (PID {})...", proc.pid());
        try {
            proc.descendants().forEach(ProcessHandle::destroy);
            proc.destroy();
            if (!proc.waitFor(2, TimeUnit.SECONDS)) {
                proc.descendants().forEach(ProcessHandle::destroyForcibly);
                proc.destroyForcibly();
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            proc.destroyForcibly();
        } catch (Exception e) {
            LOG.warn("Error stopping managed bridge: {}", e.getMessage());
        }
        return true;
    }

    private String launch() {
        try {
            Launch launch = resolveLaunch();
            if (launch == null) {
                String msg = "Este .jar não inclui o Bridge para o seu sistema (" + BridgeBundle.platformId()
                    + "). Baixe a versão completa do mod ou aponte uma pasta com /narrator bridge path <pasta>.";
                LOG.warn(msg);
                return msg;
            }

            // Output before the bridge sets up its own log file (e.g. a missing DLL) lands here
            Path logFile = FabricLoader.getInstance().getGameDir().resolve("logs").resolve("narratorjoe-bridge.log");
            Files.createDirectories(logFile.getParent());
            Process proc = new ProcessBuilder(launch.command())
                .directory(launch.directory().toFile())
                .redirectErrorStream(true)
                .redirectOutput(ProcessBuilder.Redirect.to(logFile.toFile()))
                .start();
            this.managedProcess = proc;
            registerShutdownHookOnce();
            LOG.info("Started NarratorJoe Bridge (PID {}): {}", proc.pid(), launch.command());
            return "Bridge iniciado (PID " + proc.pid() + ").";
        } catch (IOException e) {
            LOG.error("Failed to start the bridge", e);
            return "Falha ao iniciar o Bridge: " + e.getMessage();
        }
    }

    private Launch resolveLaunch() throws IOException {
        // 1. A folder the player configured explicitly always wins (development setups)
        Launch configured = launchFrom(configuredDirectory());
        if (configured != null) return configured;

        // 2. The executable embedded in this jar
        if (BridgeBundle.isEmbedded()) {
            Path dir = BridgeBundle.install();
            List<String> cmd = new ArrayList<>(List.of(
                dir.resolve(BridgeBundle.executableName()).toString(),
                "--data-dir", BridgeBundle.dataDirectory().toString()));
            cmd.addAll(commonArguments());
            return new Launch(dir, cmd);
        }

        // 3. A source checkout or unzipped bridge in a well-known place
        Path gameDir = FabricLoader.getInstance().getGameDir().toAbsolutePath().normalize();
        Path home = Path.of(System.getProperty("user.home", "."));
        for (Path dir : List.of(
            gameDir.resolve("narratorjoe-bridge"),
            gameDir.resolveSibling("bridge"),
            home.resolve("Desktop").resolve("NarratorJoe").resolve("bridge"),
            home.resolve("NarratorJoe").resolve("bridge")
        )) {
            Launch found = launchFrom(dir);
            if (found != null) return found;
        }
        return null;
    }

    private Path configuredDirectory() {
        if (config.bridgeDirectory.isBlank()) return null;
        try {
            return Path.of(config.bridgeDirectory.trim());
        } catch (InvalidPathException e) {
            LOG.warn("Ignoring invalid bridge folder '{}'", config.bridgeDirectory);
            return null;
        }
    }

    /** True when `dir` holds something startable: a packaged bridge or a source checkout. */
    public boolean isUsableDirectory(Path dir) {
        return launchFrom(dir) != null;
    }

    private Launch launchFrom(Path dir) {
        if (dir == null || !Files.isDirectory(dir)) return null;

        List<String> cmd = new ArrayList<>();
        Path exe = dir.resolve(BridgeBundle.executableName());
        if (Files.isRegularFile(exe)) {
            cmd.add(exe.toString());
        } else if (Files.isDirectory(dir.resolve("narrator_bridge"))) {
            Path venv = dir.resolve(".venv");
            String python = Stream.of(
                    venv.resolve("Scripts").resolve("pythonw.exe"), // no console window
                    venv.resolve("Scripts").resolve("python.exe"),
                    venv.resolve("bin").resolve("python"))
                .filter(Files::isRegularFile)
                .map(Path::toString)
                .findFirst()
                .orElse("python");
            cmd.addAll(List.of(python, "-m", "narrator_bridge"));
        } else {
            return null;
        }
        cmd.addAll(commonArguments());
        return new Launch(dir, cmd);
    }

    private List<String> commonArguments() {
        return List.of(
            "--port", String.valueOf(bridgeAddress().getPort()),
            "--parent-pid", String.valueOf(ProcessHandle.current().pid()));
    }

    private InetSocketAddress bridgeAddress() {
        String host = null;
        int port = -1;
        try {
            URI uri = URI.create(config.bridgeUrl);
            host = uri.getHost();
            port = uri.getPort();
        } catch (IllegalArgumentException ignored) {
            // Malformed URL in the config file: use the defaults
        }
        return new InetSocketAddress(host != null ? host : "127.0.0.1", port > 0 ? port : 8765);
    }

    private boolean isBridgePortOpen() {
        try (Socket socket = new Socket()) {
            socket.connect(bridgeAddress(), 250);
            return true;
        } catch (IOException ignored) {
            return false;
        }
    }

    private void registerShutdownHookOnce() {
        if (shutdownHookRegistered) return;
        shutdownHookRegistered = true;
        Runtime.getRuntime().addShutdownHook(new Thread(this::stop, "NarratorJoe-Bridge-Shutdown"));
    }
}
