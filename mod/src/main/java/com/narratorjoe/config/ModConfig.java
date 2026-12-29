package com.narratorjoe.config;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import net.fabricmc.loader.api.FabricLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.List;
import java.util.Map;

/**
 * Persistent client-side configuration for NarratorJoe v2.
 * Never stores secrets (API keys are sent directly to the local bridge over 127.0.0.1).
 */
public final class ModConfig {
    private static final Logger LOG = LoggerFactory.getLogger("NarratorJoe-Config");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
    private static final String FILE_NAME = "narratorjoe.json";

    public static final List<String> PRESET_TONES = List.of(
        "chronicle", "ironic", "epic", "documentary", "tense", "chill", "teacher"
    );
    public static final List<String> PACING_MODES = List.of(
        "organic", "minimal", "dynamic", "chatty", "events_only"
    );
    public static final List<String> LENGTH_VARIATIONS = List.of(
        "auto", "short", "medium", "long", "varied"
    );

    public static final List<String> LANGUAGES = List.of("pt-br", "en-us", "es");
    public static final List<String> LLM_PROVIDERS = List.of("gemini", "openai");
    public static final List<String> TTS_ENGINES = List.of("kokoro", "piper", "gemini", "openai", "elevenlabs", "off");
    public static final List<String> CLOUD_TTS_ENGINES = List.of("gemini", "openai", "elevenlabs");
    public static final List<String> GEMINI_MODELS = List.of(
        "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest",
        "gemma-4-31b-it", "gemma-3-27b-it", "gemma-3-12b-it", "gemma-3-4b-it"
    );
    /** Voices offered per engine; ElevenLabs also accepts any voice_id. The first one is the default. */
    public static final Map<String, List<String>> VOICES = Map.of(
        "kokoro", List.of("pm_alex", "pf_dora", "pm_santa", "am_michael", "af_heart", "em_alex", "ef_dora"),
        "piper", List.of("pt_BR-faber-medium"),
        "gemini", List.of("Charon", "Fenrir", "Puck", "Kore", "Aoede"),
        "openai", List.of("onyx", "ash", "echo", "coral", "verse", "alloy"),
        "elevenlabs", List.of("george", "brian", "daniel", "sarah", "lily"),
        "off", List.of()
    );

    public static final String DEFAULT_BRIDGE_URL = "ws://127.0.0.1:8765/ws";

    /** Only for a bridge started outside the game; the ones the mod starts get a port of their own. */
    public String bridgeUrl = DEFAULT_BRIDGE_URL;
    public boolean autoStartBridge = true;
    public String bridgeDirectory = ""; // Empty = auto-detects via gameDir / user.home
    public String tone = "chronicle";
    public String customTone = "";
    public String language = "pt-br";
    public boolean subtitlesEnabled = true;
    public String pacingMode = "organic";
    public String lengthVariation = "auto";
    public boolean smartSilence = true;
    public double spacingSeconds = 15.0;
    public double varianceSeconds = 5.0;
    public double resumePauseMaxSeconds = 15.0;
    public String llmProvider = "gemini";
    public String llmModel = "gemini-3.5-flash-lite";
    public String llmBaseUrl = ""; // Only for the OpenAI-compatible provider; empty = api.openai.com
    public String playerNickname = "";
    public boolean persistentMemory = true;
    public boolean narrationInChat = false;
    public String ttsEngine = "kokoro";
    public String ttsModel = "";
    public String ttsVoice = "pm_alex";
    public double ttsSpeed = 1.05;
    public int volumePercent = 90;
    public String audioSink = "bridge"; // Future: "minecraft_openal"
    public double radarRadiusBlocks = 28.0;
    public int livePulseIntervalMs = 500;

    public static Path configPath() {
        return FabricLoader.getInstance().getConfigDir().resolve(FILE_NAME);
    }

    public static ModConfig load() {
        Path path = configPath();
        if (Files.exists(path)) {
            try {
                String raw = Files.readString(path, StandardCharsets.UTF_8);
                ModConfig loaded = GSON.fromJson(raw, ModConfig.class);
                if (loaded != null) {
                    loaded.sanitize();
                    return loaded;
                }
            } catch (Exception e) {
                LOG.warn("Failed to load {}, falling back to defaults: {}", path, e.getMessage());
            }
        }
        ModConfig defaults = new ModConfig();
        defaults.save();
        return defaults;
    }

    public synchronized void save() {
        sanitize();
        Path path = configPath();
        Path tmp = path.resolveSibling(FILE_NAME + ".tmp");
        try {
            Files.createDirectories(path.getParent());
            Files.writeString(tmp, GSON.toJson(this), StandardCharsets.UTF_8);
            Files.move(tmp, path, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (IOException e) {
            try {
                Files.move(tmp, path, StandardCopyOption.REPLACE_EXISTING);
            } catch (IOException ex) {
                LOG.error("Failed to save config to {}: {}", path, ex.getMessage());
            }
        }
    }

    public void sanitize() {
        if (bridgeUrl == null || bridgeUrl.isBlank()) bridgeUrl = DEFAULT_BRIDGE_URL;
        if (bridgeDirectory == null) bridgeDirectory = "";
        if (tone == null || tone.isBlank()) tone = "chronicle";
        if (customTone == null) customTone = "";
        if (language == null || language.isBlank()) language = "pt-br";
        if (pacingMode == null || !PACING_MODES.contains(pacingMode)) pacingMode = "organic";
        if (lengthVariation == null || !LENGTH_VARIATIONS.contains(lengthVariation)) lengthVariation = "auto";
        if (llmProvider == null || llmProvider.isBlank()) llmProvider = "gemini";
        if (llmModel == null) llmModel = "";
        if (llmModel.isBlank() && llmProvider.equals("gemini")) llmModel = GEMINI_MODELS.getFirst();
        if (llmBaseUrl == null) llmBaseUrl = "";
        if (playerNickname == null) playerNickname = "";
        if (ttsEngine == null || ttsEngine.isBlank()) ttsEngine = "kokoro";
        if (ttsModel == null) ttsModel = "";
        if (ttsVoice == null || ttsVoice.isBlank()) ttsVoice = "pm_alex";
        if (audioSink == null || audioSink.isBlank()) audioSink = "bridge";
        spacingSeconds = clamp(spacingSeconds, 2.0, 300.0);
        varianceSeconds = clamp(varianceSeconds, 0.0, Math.max(0.0, spacingSeconds - 1.0));
        resumePauseMaxSeconds = clamp(resumePauseMaxSeconds, 0.0, 120.0);
        ttsSpeed = clamp(ttsSpeed, 0.6, 1.8);
        volumePercent = Math.max(0, Math.min(100, volumePercent));
        radarRadiusBlocks = clamp(radarRadiusBlocks, 8.0, 64.0);
        livePulseIntervalMs = Math.max(200, Math.min(2000, livePulseIntervalMs));
    }

    /** Voice in use: the active personality may bring its own, without touching the player's choice. */
    public String effectiveVoice() {
        Personality personality = Personality.byTone(tone);
        return personality == null ? ttsVoice : personality.voices().getOrDefault(ttsEngine, ttsVoice);
    }

    public double effectiveSpeed() {
        Personality personality = Personality.byTone(tone);
        return personality == null || personality.speed() == null ? ttsSpeed : personality.speed();
    }

    /** What players see for the current tone: a personality's name instead of its internal id. */
    public String toneLabel() {
        Personality personality = Personality.byTone(tone);
        if (personality != null) return personality.name();
        return tone.startsWith(Personality.TONE_PREFIX)
            ? tone.substring(Personality.TONE_PREFIX.length()) + " (arquivo indisponível)" : tone;
    }

    public JsonObject toBridgeConfigJson() {
        JsonObject obj = new JsonObject();
        // The bridge only knows built-in tones and free text; a missing file falls back to its default tone
        Personality personality = Personality.byTone(tone);
        obj.addProperty("tone", personality != null ? "custom" : tone);
        obj.addProperty("custom_tone", personality != null ? personality.prompt() : customTone);
        obj.addProperty("language", language);
        obj.addProperty("subtitles_enabled", subtitlesEnabled);
        obj.addProperty("pacing_mode", pacingMode);
        obj.addProperty("length_variation", lengthVariation);
        obj.addProperty("smart_silence", smartSilence);
        obj.addProperty("spacing_s", spacingSeconds);
        obj.addProperty("variance_s", varianceSeconds);
        obj.addProperty("resume_pause_max_s", resumePauseMaxSeconds);
        obj.addProperty("llm_provider", llmProvider);
        obj.addProperty("llm_model", llmModel);
        obj.addProperty("llm_base_url", llmBaseUrl);
        obj.addProperty("player_nickname", playerNickname);
        obj.addProperty("persistent_memory", persistentMemory);
        obj.addProperty("tts_engine", ttsEngine);
        obj.addProperty("tts_model", ttsModel);
        obj.addProperty("tts_voice", effectiveVoice());
        obj.addProperty("tts_speed", effectiveSpeed());
        obj.addProperty("volume_percent", volumePercent);
        obj.addProperty("audio_sink", audioSink);
        return obj;
    }

    private static double clamp(double value, double min, double max) {
        if (Double.isNaN(value) || Double.isInfinite(value)) return min;
        return Math.max(min, Math.min(max, value));
    }
}
