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
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

/**
 * Manages launching and cleanly shutting down the local Python Bridge process from the Fabric mod.
 *
 * - Never spawns a duplicate if the configured WebSocket port is already accepting connections.
 * - Uses pythonw.exe on Windows (when available) so no console window flashes on screen.
 * - Cleanly terminates its managed child process tree on Minecraft exit (and via JVM shutdown hook).
 */
public final class BridgeProcessManager {
    private static final Logger LOG = LoggerFactory.getLogger("NarratorJoe-Proc");

    private final ModConfig config;
    private Process managedProcess = null;
    private boolean shutdownHookRegistered = false;

    public BridgeProcessManager(ModConfig config) {
        this.config = config;
    }

    public synchronized boolean isManagedProcessAlive() {
        return managedProcess != null && managedProcess.isAlive();
    }

    public synchronized long managedPid() {
        return isManagedProcessAlive() ? managedProcess.pid() : -1L;
    }

    public synchronized String startIfNeeded() {
        if (isManagedProcessAlive()) {
            return "Bridge já está em execução (PID " + managedProcess.pid() + ").";
        }
        if (isBridgePortOpen()) {
            LOG.info("Bridge already listening at {}; skipping auto-start.", config.bridgeUrl);
            return "Bridge já estava rodando externamente em " + config.bridgeUrl + ".";
        }
        return startInternal();
    }

    public synchronized String restart() {
        stop();
        return startInternal();
    }

    public synchronized boolean stop() {
        Process proc = this.managedProcess;
        this.managedProcess = null;
        if (proc == null) {
            return false;
        }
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

    public Path resolveBridgeDirectory() {
        List<Path> candidates = new ArrayList<>();
        if (config.bridgeDirectory != null && !config.bridgeDirectory.isBlank()) {
            candidates.add(Path.of(config.bridgeDirectory.trim()));
        }
        Path gameDir = FabricLoader.getInstance().getGameDir();
        candidates.add(gameDir.resolve("narratorjoe-bridge"));
        candidates.add(gameDir.resolve("config").resolve("narratorjoe").resolve("bridge"));
        candidates.add(gameDir.toAbsolutePath().normalize().resolve("..").resolve("bridge").normalize());

        String userHome = System.getProperty("user.home", "");
        if (!userHome.isBlank()) {
            candidates.add(Path.of(userHome, "Desktop", "NarratorJoe", "bridge"));
            candidates.add(Path.of(userHome, "NarratorJoe", "bridge"));
        }

        for (Path dir : candidates) {
            if (isValidBridgeDir(dir)) {
                return dir.toAbsolutePath().normalize();
            }
        }
        return null;
    }

    private String startInternal() {
        Path bridgeDir = resolveBridgeDirectory();
        if (bridgeDir == null) {
            String msg = "Pasta 'bridge' não encontrada. Use /narrator bridge path <caminho_da_pasta_bridge>.";
            LOG.warn(msg);
            return msg;
        }

        List<String> cmd = buildCommand(bridgeDir);
        if (cmd.isEmpty()) {
            String msg = "Executável Python/Bridge não encontrado em " + bridgeDir;
            LOG.warn(msg);
            return msg;
        }

        try {
            ProcessBuilder pb = new ProcessBuilder(cmd);
            pb.directory(bridgeDir.toFile());
            pb.redirectErrorStream(true);

            // Redirect fallback console output into .minecraft/logs/narratorjoe-bridge.log
            Path logFile = FabricLoader.getInstance().getGameDir().resolve("logs").resolve("narratorjoe-bridge.log");
            Files.createDirectories(logFile.getParent());
            pb.redirectOutput(ProcessBuilder.Redirect.appendTo(logFile.toFile()));

            Process proc = pb.start();
            this.managedProcess = proc;
            registerShutdownHookOnce();

            LOG.info("Started NarratorJoe Bridge (PID {}) using cmd={} cwd={}", proc.pid(), cmd, bridgeDir);
            return "Bridge iniciado automaticamente (PID " + proc.pid() + ") em " + bridgeDir;
        } catch (IOException e) {
            String msg = "Falha ao iniciar Bridge em " + bridgeDir + ": " + e.getMessage();
            LOG.error(msg, e);
            return msg;
        }
    }

    private List<String> buildCommand(Path bridgeDir) {
        // 1. Standalone packaged executable (future distribution)
        Path standaloneExe = bridgeDir.resolve("narratorjoe-bridge.exe");
        if (Files.isRegularFile(standaloneExe)) {
            return List.of(standaloneExe.toString());
        }

        // 2. Windows venv pythonw.exe (no console window flash!) -> python.exe fallback
        Path winPythonW = bridgeDir.resolve(".venv").resolve("Scripts").resolve("pythonw.exe");
        if (Files.isRegularFile(winPythonW)) {
            return List.of(winPythonW.toString(), "-m", "narrator_bridge");
        }
        Path winPython = bridgeDir.resolve(".venv").resolve("Scripts").resolve("python.exe");
        if (Files.isRegularFile(winPython)) {
            return List.of(winPython.toString(), "-m", "narrator_bridge");
        }

        // 3. Linux/macOS venv python
        Path unixPython = bridgeDir.resolve(".venv").resolve("bin").resolve("python");
        if (Files.isRegularFile(unixPython)) {
            return List.of(unixPython.toString(), "-m", "narrator_bridge");
        }

        // 4. Fallback to system Python on PATH
        return List.of("python", "-m", "narrator_bridge");
    }

    private boolean isValidBridgeDir(Path dir) {
        if (dir == null || !Files.isDirectory(dir)) return false;
        return Files.isDirectory(dir.resolve("narrator_bridge"))
            || Files.isRegularFile(dir.resolve("narratorjoe-bridge.exe"));
    }

    private boolean isBridgePortOpen() {
        try {
            URI uri = URI.create(config.bridgeUrl);
            String host = uri.getHost() != null ? uri.getHost() : "127.0.0.1";
            int port = uri.getPort() > 0 ? uri.getPort() : 8765;
            try (Socket socket = new Socket()) {
                socket.connect(new InetSocketAddress(host, port), 250);
                return true;
            }
        } catch (Exception ignored) {
            return false;
        }
    }

    private void registerShutdownHookOnce() {
        if (shutdownHookRegistered) return;
        shutdownHookRegistered = true;
        Runtime.getRuntime().addShutdownHook(new Thread(this::stop, "NarratorJoe-Bridge-Shutdown"));
    }
}
