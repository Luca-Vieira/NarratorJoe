package com.narratorjoe.sync;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.WebSocket;
import java.time.Duration;
import java.util.Map;
import java.util.concurrent.CompletionStage;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Consumer;
import java.util.function.Supplier;
import java.util.stream.Collectors;

/**
 * Asynchronous, auto-reconnecting local WebSocket client built on Java 25's standard
 * {@link java.net.http.WebSocket}. Runs completely off Minecraft's render/tick threads.
 */
public final class BridgeClient {
    private static final Logger LOG = LoggerFactory.getLogger("NarratorJoe-WS");
    private static final Gson GSON = new GsonBuilder().disableHtmlEscaping().create();

    private static final long ENDPOINT_POLL_MS = 250L;

    private final Supplier<String> endpoint;
    private final Consumer<JsonObject> onMessage;
    private final Runnable onConnected;
    private final HttpClient httpClient;
    private final ScheduledExecutorService scheduler;

    private final AtomicReference<WebSocket> socketRef = new AtomicReference<>();
    private final AtomicBoolean connecting = new AtomicBoolean(false);
    private final AtomicBoolean closed = new AtomicBoolean(false);
    private final AtomicInteger reconnectAttempt = new AtomicInteger(0);

    // Latest telemetry reported by the Bridge for `/narrator status`
    private volatile String bridgeState = "DISCONNECTED";
    private volatile double emaLlmMs = 0.0;
    private volatile double emaTtsMs = 0.0;
    private volatile double nextTriggerInS = -1.0;
    private volatile boolean apiKeyConfigured = false;
    private volatile String apiKeyMask = "(nenhuma)";
    private volatile boolean ttsKeyConfigured = false;
    private volatile String ttsKeyMask = "(nenhuma)";
    private volatile String activeTtsEngine = "kokoro";
    private volatile String activeTtsModel = "";
    private volatile String activeModel = "gemini-3.5-flash-lite";
    private volatile String bridgeVersion = "";
    private volatile boolean llmReady = false;
    private volatile String ttsProblem = "";
    private volatile Map<String, String> keyMasks = Map.of();
    private volatile Map<String, Boolean> voicesInstalled = Map.of();
    private volatile DownloadStatus download = DownloadStatus.NONE;

    /** Progress of a local voice model download running in the bridge. */
    public record DownloadStatus(boolean active, String engine, int percent) {
        static final DownloadStatus NONE = new DownloadStatus(false, "", 0);
    }

    /** @param endpoint address to connect to, asked on every attempt; null while the bridge is still being started */
    public BridgeClient(Supplier<String> endpoint, Consumer<JsonObject> onMessage, Runnable onConnected) {
        this.endpoint = endpoint;
        this.onMessage = onMessage;
        this.onConnected = onConnected;
        this.httpClient = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(3))
            .build();
        this.scheduler = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "NarratorJoe-WS");
            t.setDaemon(true);
            return t;
        });
    }

    public void start() {
        closed.set(false);
        scheduleConnect(0);
    }

    public void shutdown() {
        closed.set(true);
        WebSocket ws = socketRef.getAndSet(null);
        if (ws != null) {
            try {
                ws.sendClose(WebSocket.NORMAL_CLOSURE, "Client shutdown");
            } catch (Exception ignored) {
            }
        }
        scheduler.shutdownNow();
    }

    public boolean isConnected() {
        return socketRef.get() != null;
    }

    public void send(JsonObject message) {
        WebSocket ws = socketRef.get();
        if (ws == null) {
            return;
        }
        String json = GSON.toJson(message);
        scheduler.execute(() -> {
            WebSocket active = socketRef.get();
            if (active == null) return;
            try {
                active.sendText(json, true).exceptionally(ex -> {
                    handleDisconnect("send failed: " + ex.getMessage());
                    return null;
                });
            } catch (Exception e) {
                handleDisconnect("send exception: " + e.getMessage());
            }
        });
    }

    private void scheduleConnect(long delayMs) {
        if (closed.get()) return;
        scheduler.schedule(this::tryConnect, delayMs, TimeUnit.MILLISECONDS);
    }

    private void tryConnect() {
        if (closed.get() || socketRef.get() != null) return;
        String url = endpoint.get();
        if (url == null) {
            scheduleConnect(ENDPOINT_POLL_MS);
            return;
        }
        if (!connecting.compareAndSet(false, true)) return;
        try {
            httpClient.newWebSocketBuilder()
                .connectTimeout(Duration.ofSeconds(3))
                .buildAsync(URI.create(url), new Listener())
                .whenComplete((ws, err) -> {
                    connecting.set(false);
                    if (err != null || ws == null) {
                        int attempt = reconnectAttempt.incrementAndGet();
                        long backoffMs = Math.min(10_000L, 1000L * (1L << Math.min(attempt - 1, 3)));
                        bridgeState = "DISCONNECTED";
                        if (attempt == 1 || attempt % 10 == 0) {
                            LOG.info("Bridge offline at {} (attempt {}), retrying in {}ms", url, attempt, backoffMs);
                        }
                        scheduleConnect(backoffMs);
                        return;
                    }
                    reconnectAttempt.set(0);
                    socketRef.set(ws);
                    bridgeState = "CONNECTED";
                    LOG.info("Connected to NarratorJoe Bridge at {}", url);
                    try {
                        onConnected.run();
                    } catch (Exception e) {
                        LOG.error("onConnected callback error", e);
                    }
                });
        } catch (Exception e) {
            connecting.set(false);
            LOG.warn("Invalid bridge URL '{}': {}", url, e.getMessage());
            scheduleConnect(5000L);
        }
    }

    private void handleDisconnect(String reason) {
        WebSocket prev = socketRef.getAndSet(null);
        bridgeState = "DISCONNECTED";
        if (prev != null) {
            LOG.info("Disconnected from bridge ({}), scheduling reconnect", reason);
            try {
                prev.abort();
            } catch (Exception ignored) {
            }
            scheduleConnect(1500L);
        }
    }

    public void updateBridgeTelemetry(JsonObject payload) {
        if (payload == null) return;
        if (payload.has("state")) bridgeState = payload.get("state").getAsString();
        if (payload.has("ema_llm_ms")) emaLlmMs = payload.get("ema_llm_ms").getAsDouble();
        if (payload.has("ema_tts_ms")) emaTtsMs = payload.get("ema_tts_ms").getAsDouble();
        if (payload.has("next_trigger_in_s")) nextTriggerInS = payload.get("next_trigger_in_s").getAsDouble();
        if (payload.has("api_key_configured")) apiKeyConfigured = payload.get("api_key_configured").getAsBoolean();
        if (payload.has("api_key_mask")) apiKeyMask = payload.get("api_key_mask").getAsString();
        if (payload.has("tts_key_configured")) ttsKeyConfigured = payload.get("tts_key_configured").getAsBoolean();
        if (payload.has("tts_key_mask")) ttsKeyMask = payload.get("tts_key_mask").getAsString();
        if (payload.has("tts_engine")) activeTtsEngine = payload.get("tts_engine").getAsString();
        if (payload.has("tts_model")) activeTtsModel = payload.get("tts_model").getAsString();
        if (payload.has("llm_model")) activeModel = payload.get("llm_model").getAsString();
        if (payload.has("bridge_version")) bridgeVersion = payload.get("bridge_version").getAsString();
        if (payload.has("llm_ready")) llmReady = payload.get("llm_ready").getAsBoolean();
        if (payload.has("tts_problem")) ttsProblem = payload.get("tts_problem").getAsString();
        if (payload.has("keys")) {
            keyMasks = payload.getAsJsonObject("keys").entrySet().stream()
                .collect(Collectors.toUnmodifiableMap(Map.Entry::getKey, e -> e.getValue().getAsString()));
        }
        if (payload.has("voices_installed")) {
            voicesInstalled = payload.getAsJsonObject("voices_installed").entrySet().stream()
                .collect(Collectors.toUnmodifiableMap(Map.Entry::getKey, e -> e.getValue().getAsBoolean()));
        }
        if (payload.has("download")) {
            JsonObject d = payload.getAsJsonObject("download");
            download = new DownloadStatus(
                d.get("active").getAsBoolean(), d.get("engine").getAsString(), d.get("percent").getAsInt());
        }
    }

    public String getBridgeVersion() { return bridgeVersion; }
    public boolean isLlmReady() { return llmReady; }
    public String getTtsProblem() { return ttsProblem; }
    /** Masked key stored for a provider (e.g. "gemini", "openai_tts"), or an empty string. */
    public String getKeyMask(String provider) { return keyMasks.getOrDefault(provider, ""); }
    public boolean isVoiceInstalled(String engine) { return voicesInstalled.getOrDefault(engine, false); }
    public DownloadStatus getDownload() { return download; }

    public String getBridgeState() { return bridgeState; }
    public double getEmaLlmMs() { return emaLlmMs; }
    public double getEmaTtsMs() { return emaTtsMs; }
    public double getNextTriggerInS() { return nextTriggerInS; }
    public boolean isApiKeyConfigured() { return apiKeyConfigured; }
    public String getApiKeyMask() { return apiKeyMask; }
    public boolean isTtsKeyConfigured() { return ttsKeyConfigured; }
    public String getTtsKeyMask() { return ttsKeyMask; }
    public String getActiveTtsEngine() { return activeTtsEngine; }
    public String getActiveTtsModel() { return activeTtsModel; }
    public String getActiveModel() { return activeModel; }

    private final class Listener implements WebSocket.Listener {
        private final StringBuilder buffer = new StringBuilder();

        @Override
        public void onOpen(WebSocket webSocket) {
            webSocket.request(1);
        }

        @Override
        public CompletionStage<?> onText(WebSocket webSocket, CharSequence data, boolean last) {
            buffer.append(data);
            if (last) {
                String full = buffer.toString();
                buffer.setLength(0);
                try {
                    JsonObject obj = JsonParser.parseString(full).getAsJsonObject();
                    if (BridgeProtocol.MSG_BRIDGE_STATUS.equals(obj.has("type") ? obj.get("type").getAsString() : "")) {
                        if (obj.has("payload") && obj.get("payload").isJsonObject()) {
                            updateBridgeTelemetry(obj.getAsJsonObject("payload"));
                        }
                    }
                    onMessage.accept(obj);
                } catch (Exception e) {
                    LOG.warn("Malformed bridge message: {}", e.getMessage());
                }
            }
            webSocket.request(1);
            return null;
        }

        @Override
        public CompletionStage<?> onClose(WebSocket webSocket, int statusCode, String reason) {
            handleDisconnect("closed " + statusCode + " " + reason);
            return null;
        }

        @Override
        public void onError(WebSocket webSocket, Throwable error) {
            handleDisconnect("error: " + error.getMessage());
        }
    }
}
