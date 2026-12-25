package com.narratorjoe;

import com.google.gson.JsonObject;
import com.narratorjoe.collector.SemanticCollector;
import com.narratorjoe.command.NarratorCommands;
import com.narratorjoe.config.ModConfig;
import com.narratorjoe.hud.SubtitleHudOverlay;
import com.narratorjoe.sync.ActiveClock;
import com.narratorjoe.sync.BridgeClient;
import com.narratorjoe.sync.BridgeProcessManager;
import com.narratorjoe.sync.BridgeProtocol;
import com.narratorjoe.sync.GameLifecycleState;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientLifecycleEvents;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.message.v1.ClientReceiveMessageEvents;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayConnectionEvents;
import net.fabricmc.fabric.api.event.player.AttackBlockCallback;
import net.fabricmc.fabric.api.event.player.AttackEntityCallback;
import net.fabricmc.fabric.api.event.player.UseBlockCallback;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.level.block.state.BlockState;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.UUID;
import java.util.concurrent.CompletableFuture;

/**
 * Main client entrypoint for NarratorJoe v2 (Minecraft 26.4, client-side).
 */
public final class NarratorJoeClient implements ClientModInitializer {
    public static final String MOD_ID = "narratorjoe";
    private static final Logger LOG = LoggerFactory.getLogger("NarratorJoe");

    private ModConfig config;
    private ActiveClock clock;
    private BridgeProcessManager processManager;
    private BridgeClient bridge;
    private SemanticCollector collector;
    private SubtitleHudOverlay hudOverlay;

    private volatile String sessionId = UUID.randomUUID().toString();
    private volatile GameLifecycleState lifecycleState = GameLifecycleState.IN_MENU;
    private volatile boolean userPaused = false;
    private volatile boolean inWorld = false;

    // Client-side mining tracker (tracks last attacked block so we detect when it turns to air)
    private BlockPos miningPos = null;
    private BlockState miningState = null;

    @Override
    public void onInitializeClient() {
        this.config = ModConfig.load();
        this.clock = new ActiveClock();
        this.processManager = new BridgeProcessManager(config);
        this.collector = new SemanticCollector(config, clock);
        this.hudOverlay = new SubtitleHudOverlay(config);
        this.bridge = new BridgeClient(config, this::handleBridgeMessage, this::onBridgeConnected);

        this.hudOverlay.register();
        NarratorCommands.register(this);
        registerEvents();

        if (config.autoStartBridge) {
            CompletableFuture.runAsync(this.processManager::startIfNeeded);
        }
        this.bridge.start();
        LOG.info("NarratorJoe v2 initialized (client-side, bridge={}, autoStart={})",
            config.bridgeUrl, config.autoStartBridge);
    }

    private void registerEvents() {
        ClientPlayConnectionEvents.JOIN.register((handler, sender, client) -> {
            this.sessionId = UUID.randomUUID().toString();
            this.inWorld = true;
            this.clock.reset();
            this.collector.resetSession();
            this.hudOverlay.clear();
            this.miningPos = null;
            this.miningState = null;
            transitionState(GameLifecycleState.LOADING);
            sendHello();
        });

        ClientPlayConnectionEvents.DISCONNECT.register((handler, client) -> {
            this.inWorld = false;
            this.miningPos = null;
            this.miningState = null;
            this.hudOverlay.clear();
            transitionState(GameLifecycleState.IN_MENU);
        });

        ClientLifecycleEvents.CLIENT_STOPPING.register(client -> {
            transitionState(GameLifecycleState.IN_MENU);
            this.bridge.shutdown();
            this.processManager.stop();
        });

        AttackEntityCallback.EVENT.register((player, world, hand, entity, hitResult) -> {
            if (world.isClientSide() && player == Minecraft.getInstance().player) {
                collector.onPlayerAttackEntity(entity);
            }
            return InteractionResult.PASS;
        });

        UseBlockCallback.EVENT.register((player, world, hand, hitResult) -> {
            if (world.isClientSide() && player == Minecraft.getInstance().player) {
                collector.onPlayerUseBlock(player, hand);
            }
            return InteractionResult.PASS;
        });

        AttackBlockCallback.EVENT.register((player, world, hand, pos, direction) -> {
            if (world.isClientSide() && player == Minecraft.getInstance().player) {
                BlockState state = world.getBlockState(pos);
                if (!state.isAir()) {
                    this.miningPos = pos.immutable();
                    this.miningState = state;
                }
            }
            return InteractionResult.PASS;
        });

        ClientReceiveMessageEvents.GAME.register((message, overlay) -> {
            if (lifecycleState == GameLifecycleState.ACTIVE) {
                collector.onGameMessage(
                    message,
                    overlay,
                    Minecraft.getInstance(),
                    urgentPayload -> sendEnvelope(BridgeProtocol.MSG_SNAPSHOT, urgentPayload)
                );
            }
        });

        ClientReceiveMessageEvents.CHAT.register((message, signedMessage, sender, params, receptionTimestamp) -> {
            if (lifecycleState == GameLifecycleState.ACTIVE) {
                String senderName = sender != null ? sender.name() : "";
                collector.onChatMessage(
                    senderName,
                    message,
                    Minecraft.getInstance(),
                    urgentPayload -> sendEnvelope(BridgeProtocol.MSG_SNAPSHOT, urgentPayload)
                );
            }
        });

        ClientTickEvents.END_CLIENT_TICK.register(this::onClientTick);
    }

    private void onClientTick(Minecraft mc) {
        GameLifecycleState nextState = detectLifecycleState(mc);
        if (nextState != this.lifecycleState) {
            transitionState(nextState);
        }

        clock.onLifecycleState(nextState, System.currentTimeMillis());

        if (nextState == GameLifecycleState.ACTIVE && mc.player != null && mc.level != null) {
            // Detect client-side block break completion
            if (miningPos != null && miningState != null) {
                BlockState current = mc.level.getBlockState(miningPos);
                if (current.isAir() || !current.is(miningState.getBlock())) {
                    collector.onBlockBrokenClient(miningState);
                    miningPos = null;
                    miningState = null;
                }
            }

            collector.onActiveTick(
                mc,
                urgentPayload -> sendEnvelope(BridgeProtocol.MSG_SNAPSHOT, urgentPayload),
                pulsePayload -> sendEnvelope(BridgeProtocol.MSG_LIVE_PULSE, pulsePayload)
            );
        }
    }

    private GameLifecycleState detectLifecycleState(Minecraft mc) {
        if (!inWorld || mc.level == null || mc.player == null) {
            return inWorld ? GameLifecycleState.LOADING : GameLifecycleState.IN_MENU;
        }
        if (mc.isPaused()) {
            return GameLifecycleState.PAUSED_ESC;
        }
        if (userPaused) {
            return GameLifecycleState.PAUSED_USER;
        }
        return GameLifecycleState.ACTIVE;
    }

    private void transitionState(GameLifecycleState next) {
        GameLifecycleState prev = this.lifecycleState;
        this.lifecycleState = next;
        if (next == GameLifecycleState.IN_MENU) {
            hudOverlay.clear();
        }
        JsonObject payload = new JsonObject();
        payload.addProperty("state", next.name());
        payload.addProperty("previous_state", prev.name());
        sendEnvelope(BridgeProtocol.MSG_STATE_CHANGE, payload);
    }

    private void onBridgeConnected() {
        sendHello();
    }

    private void sendHello() {
        JsonObject payload = new JsonObject();
        payload.addProperty("mod_version", "2.3.0");
        payload.addProperty("minecraft_version", "26.4");
        payload.addProperty("game_state", lifecycleState.name());
        payload.add("config", config.toBridgeConfigJson());
        sendEnvelope(BridgeProtocol.MSG_HELLO, payload);
    }

    public void syncConfigToBridge() {
        sendEnvelope(BridgeProtocol.MSG_CONFIG_UPDATE, config.toBridgeConfigJson());
    }

    public void sendApiKeyToBridge(String rawKey) {
        sendProviderApiKeyToBridge(config.llmProvider, rawKey);
    }

    public void sendProviderApiKeyToBridge(String provider, String rawKey) {
        JsonObject payload = new JsonObject();
        payload.addProperty("provider", provider);
        payload.addProperty("api_key", rawKey);
        sendEnvelope(BridgeProtocol.MSG_API_KEY_SET, payload);
    }

    public void clearApiKey() {
        clearProviderApiKey(config.llmProvider);
    }

    public void clearProviderApiKey(String provider) {
        JsonObject payload = new JsonObject();
        payload.addProperty("provider", provider);
        sendEnvelope(BridgeProtocol.MSG_API_KEY_CLEAR, payload);
    }

    public void requestApiKeyStatus() {
        requestProviderApiKeyStatus(config.llmProvider);
    }

    public void requestProviderApiKeyStatus(String provider) {
        JsonObject payload = new JsonObject();
        payload.addProperty("provider", provider);
        sendEnvelope(BridgeProtocol.MSG_API_KEY_STATUS, payload);
    }

    public void triggerTestNarration() {
        Minecraft mc = Minecraft.getInstance();
        JsonObject payload = new JsonObject();
        if (mc.player != null && mc.level != null) {
            JsonObject snap = collector.cutSnapshot(mc, "manual_test", "URGENT", 10_000L);
            if (snap != null) {
                payload.add("snapshot", snap);
            }
        }
        sendEnvelope(BridgeProtocol.MSG_TEST_NARRATION, payload);
    }

    public void setUserPaused(boolean paused) {
        this.userPaused = paused;
        if (paused) {
            hudOverlay.clear();
        }
        Minecraft mc = Minecraft.getInstance();
        GameLifecycleState next = detectLifecycleState(mc);
        if (next != lifecycleState) {
            transitionState(next);
        }
    }

    public void clearSubtitle() {
        hudOverlay.clear();
    }

    private void sendEnvelope(String type, JsonObject payload) {
        bridge.send(BridgeProtocol.envelope(type, sessionId, clock.nowActiveMs(), payload));
    }

    private void handleBridgeMessage(JsonObject msg) {
        String type = msg.has("type") ? msg.get("type").getAsString() : "";
        JsonObject payload = msg.has("payload") && msg.get("payload").isJsonObject()
            ? msg.getAsJsonObject("payload") : new JsonObject();

        Minecraft mc = Minecraft.getInstance();
        switch (type) {
            case BridgeProtocol.MSG_REQUEST_SNAPSHOT -> {
                String reason = payload.has("reason") ? payload.get("reason").getAsString() : "lookahead_ready";
                long ttl = payload.has("max_ttl_ms") ? payload.get("max_ttl_ms").getAsLong() : 12_000L;
                mc.execute(() -> {
                    if (lifecycleState != GameLifecycleState.ACTIVE) return;
                    JsonObject snap = collector.cutSnapshot(mc, reason, "NORMAL", ttl);
                    if (snap != null) {
                        sendEnvelope(BridgeProtocol.MSG_SNAPSHOT, snap);
                    }
                });
            }
            case BridgeProtocol.MSG_SPEAKING_START -> {
                String text = payload.has("text") ? payload.get("text").getAsString() : "";
                hudOverlay.onSpeakingStart(text);
            }
            case BridgeProtocol.MSG_SPEAKING_CHUNK -> {
                String text = payload.has("text") ? payload.get("text").getAsString() : "";
                boolean append = payload.has("append") && payload.get("append").getAsBoolean();
                hudOverlay.onSpeakingChunk(text, append);
            }
            case BridgeProtocol.MSG_SPEAKING_END -> hudOverlay.onSpeakingEnd();
            case BridgeProtocol.MSG_API_KEY_RESULT, BridgeProtocol.MSG_NOTICE -> {
                String notice = payload.has("message") ? payload.get("message").getAsString() : "";
                boolean ok = !payload.has("ok") || payload.get("ok").getAsBoolean();
                if (!notice.isEmpty()) {
                    mc.execute(() -> showChatNotice(mc, notice, ok ? ChatFormatting.GREEN : ChatFormatting.RED));
                }
            }
            default -> {
                // BRIDGE_STATUS telemetry already handled in BridgeClient
            }
        }
    }

    private static void showChatNotice(Minecraft mc, String message, ChatFormatting color) {
        if (mc.player != null) {
            mc.player.sendSystemMessage(
                Component.literal("[NarratorJoe] ").withStyle(ChatFormatting.GOLD)
                    .append(Component.literal(message).withStyle(color))
            );
        }
    }

    public ModConfig getConfig() { return config; }
    public BridgeClient getBridge() { return bridge; }
    public BridgeProcessManager getProcessManager() { return processManager; }
    public GameLifecycleState getLifecycleState() { return lifecycleState; }
}
