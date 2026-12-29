package com.narratorjoe.gui;

import com.mojang.blaze3d.Blaze3D;
import com.narratorjoe.NarratorJoeClient;
import com.narratorjoe.config.ModConfig;
import com.narratorjoe.config.Personality;
import com.narratorjoe.sync.BridgeClient;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.CycleButton;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.components.Tooltip;
import net.minecraft.client.gui.screens.ConfirmLinkScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;
import net.minecraft.util.FormattedCharSequence;

import java.net.URI;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import java.util.function.DoubleConsumer;
import java.util.function.DoubleFunction;
import java.util.function.Supplier;

/**
 * In-game settings for everything a player needs: narrator style, AI key, voice and bridge status.
 * Changes are saved and sent to the bridge when a test runs and when the screen closes.
 */
public final class NarratorConfigScreen extends Screen {
    private static final int COLUMN = 150;
    private static final int GAP = 10;
    private static final int ROW = 24;
    private static final int WIDE = COLUMN * 2 + GAP;
    private static final int CONTENT_TOP = 54;
    private static final long NOTICE_MS = 9000L;

    private static final int WHITE = 0xFFFFFFFF;
    private static final int GRAY = 0xFFA8B0BD;
    private static final int GOLD = 0xFFF5B942;
    private static final int GREEN = 0xFF7BD88F;
    private static final int RED = 0xFFFF7B72;

    private enum Tab { NARRATOR, AI, VOICE, SYSTEM }

    /** Text redrawn every frame, so live bridge data never needs the widgets to be rebuilt. */
    private record Label(int x, int y, int color, Supplier<Component> text) {}

    private final Screen parent;
    private final NarratorJoeClient client;
    private final ModConfig config;
    private final List<Label> labels = new ArrayList<>();
    private final List<Runnable> refreshers = new ArrayList<>();
    private final long openedAtMs = System.currentTimeMillis();
    private Tab tab;
    private Component localNotice = null;
    private long localNoticeAtMs = 0L;

    public NarratorConfigScreen(Screen parent, NarratorJoeClient client) {
        super(Component.translatable("narratorjoe.config.title"));
        this.parent = parent;
        this.client = client;
        this.config = client.getConfig();
        // First-time players land on the one thing that is still missing
        this.tab = client.getBridge().isConnected() && !client.getBridge().isLlmReady() ? Tab.AI : Tab.NARRATOR;
        reloadPersonalities(false);
    }

    // ------------------------------------------------------------------ layout

    @Override
    protected void init() {
        labels.clear();
        refreshers.clear();

        int tabWidth = (WIDE - 3 * 4) / 4;
        for (Tab t : Tab.values()) {
            Button button = Button.builder(tr("tab." + id(t)), b -> switchTab(t))
                .bounds(left() + t.ordinal() * (tabWidth + 4), 24, tabWidth, 20).build();
            button.active = t != tab;
            addRenderableWidget(button);
        }

        switch (tab) {
            case NARRATOR -> initNarrator();
            case AI -> initAi();
            case VOICE -> initVoice();
            case SYSTEM -> initSystem();
        }

        addRenderableWidget(Button.builder(Component.translatable("gui.done"), b -> onClose())
            .bounds(width / 2 - 75, height - 24, COLUMN, 20).build());
        refresh();
    }

    /** No automatic focus: opened from the keyboard, it would pop a tooltip over the other controls. */
    @Override
    protected void setInitialFocus() {
    }

    private void initNarrator() {
        cycle(left(), row(0), "tone", tones(), config.tone, "tone", v -> {
            config.tone = v;
            rebuildWidgets();
        });
        cycle(right(), row(0), "mode", ModConfig.PACING_MODES, config.pacingMode, "mode", v -> config.pacingMode = v);

        if (config.tone.equals("custom")) {
            edit(left(), row(1), WIDE, "custom_tone", config.customTone, 400, v -> config.customTone = v);
        } else {
            localButton(left(), row(1), "personalities_folder", () -> Blaze3D.openPath(Personality.directory()));
            localButton(right(), row(1), "personalities_reload", () -> {
                reloadPersonalities(true);
                applyAndSync();
                rebuildWidgets();
            });
        }

        cycle(left(), row(2), "length", ModConfig.LENGTH_VARIATIONS, config.lengthVariation, "length",
            v -> config.lengthVariation = v);
        toggle(right(), row(2), "silence", config.smartSilence, v -> config.smartSilence = v);

        slider(left(), row(3), "spacing", config.spacingSeconds, 5, 120, 1, "%.0fs", v -> config.spacingSeconds = v);
        slider(right(), row(3), "variance", config.varianceSeconds, 0, 60, 1, "±%.0fs", v -> config.varianceSeconds = v);

        label(left(), row(4), GRAY, () -> tr("nickname"));
        edit(right(), row(4), COLUMN, "nickname", config.playerNickname, 32, v -> config.playerNickname = v);

        toggle(left(), row(5), "memory", config.persistentMemory, v -> config.persistentMemory = v);
        button(right(), row(5), COLUMN, "memory_clear", client::clearNarrativeMemory);
    }

    private void initAi() {
        boolean gemini = config.llmProvider.equals("gemini");
        cycle(left(), row(0), "provider", ModConfig.LLM_PROVIDERS, config.llmProvider, "provider", v -> {
            config.llmProvider = v;
            config.llmModel = v.equals("gemini") ? ModConfig.GEMINI_MODELS.getFirst() : "";
            applyAndSync();
            rebuildWidgets();
        });
        if (gemini) {
            cycle(right(), row(0), "model", withCurrent(ModConfig.GEMINI_MODELS, config.llmModel), config.llmModel, null,
                v -> config.llmModel = v);
        } else {
            edit(right(), row(0), COLUMN, "model_name", config.llmModel, 100, v -> config.llmModel = v.trim());
            label(left(), row(1), GRAY, () -> tr("base_url"));
            edit(right(), row(1), COLUMN, "base_url", config.llmBaseUrl, 200, v -> config.llmBaseUrl = v.trim());
        }

        int keyRow = gemini ? 1 : 2;
        keyRows(keyRow, config.llmProvider, gemini
            ? "https://aistudio.google.com/apikey" : "https://platform.openai.com/api-keys");
        button(left(), row(keyRow + 2), WIDE, "test_narration", () -> {
            applyAndSync();
            client.triggerTestNarration();
            showLocalNotice(tr("testing"));
        });
    }

    private void initVoice() {
        cycle(left(), row(0), "engine", ModConfig.TTS_ENGINES, config.ttsEngine, "engine", v -> {
            config.ttsEngine = v;
            config.ttsModel = "";
            List<String> voices = ModConfig.VOICES.get(v);
            if (!voices.isEmpty()) config.ttsVoice = voices.getFirst();
            applyAndSync();
            rebuildWidgets();
        });
        cycle(right(), row(0), "language", withCurrent(ModConfig.LANGUAGES, config.language), config.language, "language",
            v -> config.language = v);

        String engine = config.ttsEngine;
        if (!engine.equals("off")) {
            Personality personality = Personality.byTone(config.tone);
            if (personality != null && personality.voices().containsKey(engine)) {
                setByPersonality(left(), row(1), "voice", config.effectiveVoice(), personality);
            } else if (engine.equals("elevenlabs")) {
                // Any voice_id from the player's account works, so this one is free text
                edit(left(), row(1), COLUMN, "voice_id", config.ttsVoice, 64, v -> config.ttsVoice = v.trim());
            } else {
                cycle(left(), row(1), "voice", withCurrent(ModConfig.VOICES.get(engine), config.ttsVoice),
                    config.ttsVoice, null, v -> config.ttsVoice = v);
            }
            if (personality != null && personality.speed() != null) {
                setByPersonality(right(), row(1), "speed",
                    String.format(Locale.ROOT, "%.2fx", config.effectiveSpeed()), personality);
            } else {
                slider(right(), row(1), "speed", config.ttsSpeed, 0.6, 1.8, 0.05, "%.2fx", v -> config.ttsSpeed = v);
            }
            slider(left(), row(2), "volume", config.volumePercent, 0, 100, 1, "%.0f%%",
                v -> config.volumePercent = (int) Math.round(v));
            button(right(), row(2), COLUMN, "test_voice", () -> {
                applyAndSync();
                client.sendSay(tr("test_voice.sentence").getString());
            });
        }

        if (ModConfig.CLOUD_TTS_ENGINES.contains(engine)) {
            keyRows(3, engine + "_tts", switch (engine) {
                case "openai" -> "https://platform.openai.com/api-keys";
                case "elevenlabs" -> "https://elevenlabs.io/app/settings/api-keys";
                default -> "https://aistudio.google.com/apikey";
            });
        } else if (!engine.equals("off")) {
            initVoiceDownload(engine);
        }
    }

    private void initVoiceDownload(String engine) {
        Button download = button(left(), row(3), WIDE, "download." + engine, () -> {
            if (client.getBridge().getDownload().active()) client.cancelVoiceDownload();
            else client.startVoiceDownload(engine);
        });
        refreshers.add(() -> {
            BridgeClient bridge = client.getBridge();
            BridgeClient.DownloadStatus status = bridge.getDownload();
            boolean installed = bridge.isVoiceInstalled(engine);
            download.active = bridge.isConnected() && (status.active() || !installed);
            download.setMessage(status.active() ? tr("downloading", status.percent())
                : installed ? tr("voice_installed") : tr("download." + engine));
        });
    }

    private void initSystem() {
        toggle(left(), row(0), "subtitles", config.subtitlesEnabled, v -> {
            config.subtitlesEnabled = v;
            if (!v) client.clearSubtitle();
        });
        toggle(right(), row(0), "in_chat", config.narrationInChat, v -> config.narrationInChat = v);
        toggle(left(), row(1), "autostart", config.autoStartBridge, v -> config.autoStartBridge = v);
        button(right(), row(1), COLUMN, "restart_bridge", () -> {
            showLocalNotice(tr("restarting"));
            client.restartBridgeAsync().thenAccept(result ->
                minecraft.execute(() -> showLocalNotice(Component.literal(result))));
        });

        BridgeClient bridge = client.getBridge();
        label(left(), row(2) + 4, WHITE, () -> tr("status.versions", NarratorJoeClient.modVersion(),
            bridge.getBridgeVersion().isEmpty() ? "-" : bridge.getBridgeVersion()));
        label(left(), row(2) + 18, GRAY, () -> tr("status.latency",
            Math.round(bridge.getEmaLlmMs()), Math.round(bridge.getEmaTtsMs())));
        label(left(), row(2) + 32, GOLD, () -> Component.literal(bridge.isConnected() ? bridge.getTtsProblem() : ""));
    }

    /** A masked key field with its save button, the stored key's mask, and shortcuts to get or remove it. */
    private void keyRows(int firstRow, String provider, String getKeyUrl) {
        EditBox key = edit(left(), row(firstRow), WIDE - 74, "api_key", "", 256, v -> { });
        key.addFormatter((text, offset) -> FormattedCharSequence.forward("•".repeat(text.length()), Style.EMPTY));
        Button save = Button.builder(tr("save_key"), b -> {
            client.sendProviderApiKeyToBridge(provider, key.getValue().trim());
            key.setValue("");
        }).bounds(left() + WIDE - 70, row(firstRow), 70, 20).build();
        addRenderableWidget(save);
        refreshers.add(() -> save.active = client.getBridge().isConnected() && !key.getValue().isBlank());

        label(left(), row(firstRow + 1), GRAY, () -> {
            String mask = storedKeyMask(provider);
            return mask.isEmpty() ? tr("key_missing") : tr("key_saved", mask);
        });
        link(right(), row(firstRow + 1), 73, "get_key", getKeyUrl);
        Button clear = button(right() + 77, row(firstRow + 1), 73, "clear_key", () -> client.clearProviderApiKey(provider));
        refreshers.add(() -> clear.active = !client.getBridge().getKeyMask(provider).isEmpty());
    }

    /** Voice providers reuse the AI key of the same company when they have none of their own. */
    private String storedKeyMask(String provider) {
        String own = client.getBridge().getKeyMask(provider);
        return own.isEmpty() ? client.getBridge().getKeyMask(provider.replace("_tts", "")) : own;
    }

    // ------------------------------------------------------------------ widgets

    private int left() { return width / 2 - WIDE / 2; }
    private int right() { return left() + COLUMN + GAP; }
    private static int row(int index) { return CONTENT_TOP + index * ROW; }
    private static String id(Tab t) { return t.name().toLowerCase(Locale.ROOT); }

    private static MutableComponent tr(String key, Object... args) {
        return Component.translatable("narratorjoe.config." + key, args);
    }

    private <T extends AbstractWidget> T add(T widget, String key) {
        widget.setTooltip(Tooltip.create(tr(key + ".tooltip")));
        return addRenderableWidget(widget);
    }

    private void cycle(
        int x, int y, String key, List<String> values, String current, String valuePrefix, Consumer<String> onChange
    ) {
        add(CycleButton.<String>builder(
                v -> valueLabel(valuePrefix, v),
                current)
            .withValues(values)
            .create(x, y, COLUMN, 20, tr(key), (b, v) -> onChange.accept(v)), key);
    }

    private static Component valueLabel(String prefix, String value) {
        if (prefix == null) return Component.literal(value);
        if (value.startsWith(Personality.TONE_PREFIX)) {
            Personality personality = Personality.byTone(value);
            return personality != null ? Component.literal(personality.name())
                : tr("personality_missing", value.substring(Personality.TONE_PREFIX.length()));
        }
        return Component.translatableWithFallback("narratorjoe.value." + prefix + "." + value, value);
    }

    /** Read-only stand-in for a control the active personality decides. */
    private void setByPersonality(int x, int y, String key, String value, Personality personality) {
        Button button = Button.builder(Component.empty().append(tr(key)).append(": " + value), b -> { })
            .bounds(x, y, COLUMN, 20).build();
        button.setTooltip(Tooltip.create(tr("set_by_personality", personality.name())));
        button.active = false;
        addRenderableWidget(button);
    }

    /** A button that works without the bridge. */
    private void localButton(int x, int y, String key, Runnable action) {
        add(Button.builder(tr(key), b -> action.run()).bounds(x, y, COLUMN, 20).build(), key);
    }

    private void toggle(int x, int y, String key, boolean current, Consumer<Boolean> onChange) {
        add(CycleButton.onOffBuilder(current).create(x, y, COLUMN, 20, tr(key), (b, v) -> onChange.accept(v)), key);
    }

    private void slider(
        int x, int y, String key, double current, double min, double max, double step, String format, DoubleConsumer onChange
    ) {
        add(new ValueSlider(x, y, COLUMN, tr(key), current, min, max, step,
            v -> String.format(Locale.ROOT, format, v), onChange), key);
    }

    private EditBox edit(int x, int y, int w, String key, String value, int maxLength, Consumer<String> onChange) {
        EditBox box = new EditBox(font, x, y, w, 20, tr(key));
        box.setMaxLength(maxLength);
        box.setValue(value);
        box.setHint(tr(key + ".hint").withStyle(EditBox.DEFAULT_HINT_STYLE));
        box.setResponder(onChange);
        return add(box, key);
    }

    private Button button(int x, int y, int w, String key, Runnable action) {
        Button button = add(Button.builder(tr(key), b -> action.run()).bounds(x, y, w, 20).build(), key);
        BooleanSupplier connected = client.getBridge()::isConnected;
        if (!key.equals("restart_bridge")) refreshers.add(() -> button.active = connected.getAsBoolean());
        return button;
    }

    private void link(int x, int y, int w, String key, String url) {
        add(Button.builder(tr(key), b -> ConfirmLinkScreen.confirmLinkNow(this, URI.create(url)))
            .bounds(x, y, w, 20).build(), key);
    }

    private void label(int x, int y, int color, Supplier<Component> text) {
        labels.add(new Label(x, y + 6, color, text));
    }

    private List<String> tones() {
        List<String> all = new ArrayList<>(ModConfig.PRESET_TONES);
        Personality.library().personalities().forEach(p -> all.add(p.tone()));
        all.add("custom");
        return withCurrent(all, config.tone);
    }

    private void reloadPersonalities(boolean reportSuccess) {
        Personality.Library library = Personality.reload();
        if (!library.errors().isEmpty()) {
            showLocalNotice(Component.literal(library.errors().getFirst()));
        } else if (reportSuccess) {
            showLocalNotice(tr("personalities_loaded", library.personalities().size()));
        }
    }

    /** Keeps a value the player typed through a command selectable even if it is not in our list. */
    private static List<String> withCurrent(List<String> values, String current) {
        if (values.contains(current) || current.isBlank()) return values;
        List<String> all = new ArrayList<>(values);
        all.add(current);
        return all;
    }

    // ------------------------------------------------------------------ behaviour

    private void switchTab(Tab next) {
        applyAndSync();
        tab = next;
        rebuildWidgets();
    }

    private void applyAndSync() {
        config.save();
        client.syncConfigToBridge();
    }

    private void showLocalNotice(Component message) {
        localNotice = message;
        localNoticeAtMs = System.currentTimeMillis();
    }

    private void refresh() {
        refreshers.forEach(Runnable::run);
    }

    @Override
    public void tick() {
        super.tick();
        refresh();
    }

    @Override
    public void removed() {
        applyAndSync();
        super.removed();
    }

    @Override
    public void onClose() {
        minecraft.gui.setScreen(parent);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        graphics.centeredText(font, title, width / 2, 9, GOLD);
        for (Label l : labels) {
            int y = l.y();
            for (FormattedCharSequence line : font.split(l.text().get(), WIDE)) {
                graphics.text(font, line, l.x(), y, l.color());
                y += 10;
            }
        }
        extractStatusLine(graphics);
    }

    /** One line above "Done": what is being spoken, the latest message, or the connection state. */
    private void extractStatusLine(GuiGraphicsExtractor graphics) {
        long now = System.currentTimeMillis();
        NarratorJoeClient.Notice notice = client.getLastNotice();
        String subtitle = client.getActiveSubtitle();
        boolean freshNotice = notice != null && notice.atMs() >= Math.max(openedAtMs, localNoticeAtMs)
            && now - notice.atMs() < NOTICE_MS;

        Component text;
        int color;
        // A failure outranks the subtitle: without a voice the text still shows, but nothing is heard
        if (!subtitle.isEmpty() && !(freshNotice && !notice.ok())) {
            text = Component.literal("♪ " + subtitle);
            color = WHITE;
        } else if (freshNotice) {
            text = Component.literal(notice.message());
            color = notice.ok() ? GREEN : RED;
        } else if (localNotice != null && now - localNoticeAtMs < NOTICE_MS) {
            text = localNotice;
            color = GOLD;
        } else if (client.getBridge().isConnected()) {
            text = client.getBridge().isLlmReady() ? tr("status.ready") : tr("status.needs_key");
            color = client.getBridge().isLlmReady() ? GREEN : GOLD;
        } else {
            text = tr(client.getProcessManager().isManagedProcessAlive() ? "status.starting" : "status.offline");
            color = RED;
        }

        List<FormattedCharSequence> lines = font.split(text, Math.min(WIDE + 60, width - 20));
        int visible = Math.min(2, lines.size());
        int y = height - 28 - visible * 10;
        for (int i = 0; i < visible; i++) {
            graphics.centeredText(font, lines.get(i), width / 2, y + i * 10, color);
        }
    }

    // ------------------------------------------------------------------ slider

    private static final class ValueSlider extends net.minecraft.client.gui.components.AbstractSliderButton {
        private final Component name;
        private final double min;
        private final double max;
        private final double step;
        private final DoubleFunction<String> format;
        private final DoubleConsumer onChange;

        ValueSlider(
            int x, int y, int w, Component name, double current, double min, double max, double step,
            DoubleFunction<String> format, DoubleConsumer onChange
        ) {
            super(x, y, w, 20, Component.empty(), Math.clamp((current - min) / (max - min), 0.0, 1.0));
            this.name = name;
            this.min = min;
            this.max = max;
            this.step = step;
            this.format = format;
            this.onChange = onChange;
            updateMessage();
        }

        private double real() {
            return Math.round((min + value * (max - min)) / step) * step;
        }

        @Override
        protected void updateMessage() {
            setMessage(Component.empty().append(name).append(": " + format.apply(real())));
        }

        @Override
        protected void applyValue() {
            onChange.accept(real());
        }
    }
}
