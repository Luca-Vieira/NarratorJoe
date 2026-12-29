package com.narratorjoe.command;

import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.arguments.ArgumentType;
import com.mojang.brigadier.arguments.DoubleArgumentType;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import com.mojang.brigadier.arguments.StringArgumentType;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.builder.RequiredArgumentBuilder;
import com.narratorjoe.NarratorJoeClient;
import com.narratorjoe.config.ModConfig;
import com.narratorjoe.config.Personality;
import com.narratorjoe.sync.BridgeBundle;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandRegistrationCallback;
import net.fabricmc.fabric.api.client.command.v2.FabricClientCommandSource;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;

import java.nio.file.InvalidPathException;
import java.nio.file.Path;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;

/**
 * Client-side `/narrator` command suite.
 * Runs 100% locally on the client (works in Singleplayer & Multiplayer without OP,
 * and `/narrator apikey` NEVER leaves the local machine).
 */
public final class NarratorCommands {
    private static final List<String> TTS_ENGINES = ModConfig.TTS_ENGINES;
    private static final List<String> CLOUD_TTS_PROVIDERS = ModConfig.CLOUD_TTS_ENGINES;
    private static final List<String> GEMINI_MODELS = ModConfig.GEMINI_MODELS;
    private static final List<String> TTS_MODELS = List.of(
        "default", "gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts",
        "gpt-4o-mini-tts", "tts-1", "tts-1-hd",
        "eleven_flash_v2_5", "eleven_multilingual_v2"
    );
    private static final List<String> VOICE_SUGGESTIONS =
        ModConfig.VOICES.values().stream().flatMap(List::stream).distinct().toList();

    private NarratorCommands() {}

    private static LiteralArgumentBuilder<FabricClientCommandSource> literal(String name) {
        return LiteralArgumentBuilder.literal(name);
    }

    private static <T> RequiredArgumentBuilder<FabricClientCommandSource, T> argument(String name, ArgumentType<T> type) {
        return RequiredArgumentBuilder.argument(name, type);
    }

    public static void register(NarratorJoeClient client) {
        ClientCommandRegistrationCallback.EVENT.register((dispatcher, registryAccess) ->
            registerCommands(dispatcher, client)
        );
    }

    private static void registerCommands(
        CommandDispatcher<FabricClientCommandSource> dispatcher,
        NarratorJoeClient client
    ) {
        var root = literal("narrator")
            .executes(ctx -> {
                showHelp(ctx.getSource());
                return 1;
            })
            .then(literal("help").executes(ctx -> {
                showHelp(ctx.getSource());
                return 1;
            }))
            .then(literal("config").executes(ctx -> {
                client.requestConfigScreen();
                return 1;
            }))
            // /narrator say <text>: speaks exactly this text | /narrator ask <text>: private chat with the narrator
            .then(literal("say")
                .then(argument("text", StringArgumentType.greedyString()).executes(ctx -> {
                    if (!requireBridge(ctx.getSource(), client)) return 0;
                    client.sendSay(StringArgumentType.getString(ctx, "text"));
                    return 1;
                })))
            .then(literal("ask")
                .then(argument("text", StringArgumentType.greedyString()).executes(ctx -> {
                    if (!requireBridge(ctx.getSource(), client)) return 0;
                    client.askNarrator(StringArgumentType.getString(ctx, "text"));
                    return 1;
                })))
            .then(literal("memory")
                .then(literal("clear").executes(ctx -> {
                    if (!requireBridge(ctx.getSource(), client)) return 0;
                    client.clearNarrativeMemory();
                    return 1;
                })))
            .then(literal("status").executes(ctx -> {
                showStatus(ctx.getSource(), client);
                return 1;
            }))
            .then(literal("pause").executes(ctx -> {
                client.setUserPaused(true);
                feedback(ctx.getSource(), "Narração pausada. Use /narrator resume para retomar.", ChatFormatting.YELLOW);
                return 1;
            }))
            .then(literal("resume").executes(ctx -> {
                client.setUserPaused(false);
                feedback(ctx.getSource(), "Narração retomada!", ChatFormatting.GREEN);
                return 1;
            }))
            .then(literal("test").executes(ctx -> {
                if (!requireBridge(ctx.getSource(), client)) return 0;
                client.triggerTestNarration();
                feedback(ctx.getSource(), "Teste de narração enviado ao Bridge...", ChatFormatting.AQUA);
                return 1;
            }))
            // /narrator tone <preset> | /narrator tone custom <description>
            .then(literal("tone")
                .then(literal("custom")
                    .then(argument("description", StringArgumentType.greedyString())
                        .executes(ctx -> {
                            String desc = StringArgumentType.getString(ctx, "description").trim();
                            ModConfig cfg = client.getConfig();
                            cfg.tone = "custom";
                            cfg.customTone = desc;
                            cfg.save();
                            client.syncConfigToBridge();
                            feedback(ctx.getSource(), "Tom customizado definido: \"" + desc + "\"", ChatFormatting.GREEN);
                            return 1;
                        })))
                .then(argument("preset", StringArgumentType.greedyString())
                    .suggests((ctx, builder) -> {
                        for (String preset : ModConfig.PRESET_TONES) {
                            builder.suggest(preset);
                        }
                        builder.suggest("custom");
                        Personality.reload().personalities().forEach(p ->
                            builder.suggest(p.id(), Component.literal(p.name())));
                        return builder.buildFuture();
                    })
                    .executes(ctx -> {
                        String typed = StringArgumentType.getString(ctx, "preset").trim();
                        String preset = typed.toLowerCase(Locale.ROOT);
                        if (!ModConfig.PRESET_TONES.contains(preset)) {
                            Personality.Library library = Personality.reload();
                            Personality personality = Personality.find(typed);
                            if (personality != null) {
                                ModConfig cfg = client.getConfig();
                                cfg.tone = personality.tone();
                                cfg.save();
                                client.syncConfigToBridge();
                                feedback(ctx.getSource(), "Personalidade ativa: " + personality.name(), ChatFormatting.GREEN);
                                return 1;
                            }
                            library.errors().forEach(e -> feedback(ctx.getSource(), e, ChatFormatting.GOLD));
                            feedback(ctx.getSource(),
                                "Tom desconhecido. Use: " + String.join(", ", ModConfig.PRESET_TONES) + ", o nome de um arquivo em " + Personality.directory() + " ou '/narrator tone custom <descrição>'.",
                                ChatFormatting.RED);
                            return 0;
                        }
                        ModConfig cfg = client.getConfig();
                        cfg.tone = preset;
                        cfg.save();
                        client.syncConfigToBridge();
                        feedback(ctx.getSource(), "Tom do narrador alterado para: " + preset, ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator mode <organic|minimal|dynamic|chatty|events_only>
            .then(literal("mode")
                .then(argument("mode", StringArgumentType.word())
                    .suggests((ctx, builder) -> {
                        for (String m : ModConfig.PACING_MODES) builder.suggest(m);
                        return builder.buildFuture();
                    })
                    .executes(ctx -> {
                        String mode = StringArgumentType.getString(ctx, "mode").toLowerCase();
                        if (!ModConfig.PACING_MODES.contains(mode)) {
                            feedback(ctx.getSource(),
                                "Modo inválido. Use: " + String.join(", ", ModConfig.PACING_MODES),
                                ChatFormatting.RED);
                            return 0;
                        }
                        ModConfig cfg = client.getConfig();
                        cfg.pacingMode = mode;
                        cfg.save();
                        client.syncConfigToBridge();
                        String desc = switch (mode) {
                            case "organic" -> "natural (pausas silenciosas de 1-3min na calma, mais ativo em ação)";
                            case "minimal" -> "contemplativo (silêncios longos de 2-5min, só fala no que marca)";
                            case "dynamic" -> "contrastes fortes (silêncios seguidos de rajadas + mistura de falas curtas e longas)";
                            case "chatty" -> "falante (segue seu spacing sem silêncios longos)";
                            case "events_only" -> "apenas eventos marcantes (silêncio total na rotina)";
                            default -> mode;
                        };
                        feedback(ctx.getSource(), "Modo de ritmo alterado para " + mode + ": " + desc, ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator length <auto|short|medium|long|varied>
            .then(literal("length")
                .then(argument("variation", StringArgumentType.word())
                    .suggests((ctx, builder) -> {
                        for (String l : ModConfig.LENGTH_VARIATIONS) builder.suggest(l);
                        return builder.buildFuture();
                    })
                    .executes(ctx -> {
                        String val = StringArgumentType.getString(ctx, "variation").toLowerCase();
                        if (!ModConfig.LENGTH_VARIATIONS.contains(val)) {
                            feedback(ctx.getSource(),
                                "Variação inválida. Use: " + String.join(", ", ModConfig.LENGTH_VARIATIONS),
                                ChatFormatting.RED);
                            return 0;
                        }
                        ModConfig cfg = client.getConfig();
                        cfg.lengthVariation = val;
                        cfg.save();
                        client.syncConfigToBridge();
                        feedback(ctx.getSource(), "Variação de tamanho das falas: " + val, ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator silence <on|off>
            .then(literal("silence")
                .then(literal("on").executes(ctx -> {
                    ModConfig cfg = client.getConfig();
                    cfg.smartSilence = true;
                    cfg.save();
                    client.syncConfigToBridge();
                    feedback(ctx.getSource(), "Silêncio inteligente: LIGADO (o narrador fica quieto quando nada relevante acontece).", ChatFormatting.GREEN);
                    return 1;
                }))
                .then(literal("off").executes(ctx -> {
                    ModConfig cfg = client.getConfig();
                    cfg.smartSilence = false;
                    cfg.save();
                    client.syncConfigToBridge();
                    feedback(ctx.getSource(), "Silêncio inteligente: DESLIGADO (narra em todos os ciclos).", ChatFormatting.YELLOW);
                    return 1;
                })))
            // /narrator subtitles <on|off>
            .then(literal("subtitles")
                .then(literal("on").executes(ctx -> {
                    ModConfig cfg = client.getConfig();
                    cfg.subtitlesEnabled = true;
                    cfg.save();
                    client.syncConfigToBridge();
                    feedback(ctx.getSource(), "Legendas no HUD: LIGADAS.", ChatFormatting.GREEN);
                    return 1;
                }))
                .then(literal("off").executes(ctx -> {
                    ModConfig cfg = client.getConfig();
                    cfg.subtitlesEnabled = false;
                    cfg.save();
                    client.clearSubtitle();
                    client.syncConfigToBridge();
                    feedback(ctx.getSource(), "Legendas no HUD: DESLIGADAS.", ChatFormatting.YELLOW);
                    return 1;
                })))
            // /narrator spacing <seconds>
            .then(literal("spacing")
                .then(argument("seconds", DoubleArgumentType.doubleArg(2.0, 300.0))
                    .executes(ctx -> {
                        double seconds = DoubleArgumentType.getDouble(ctx, "seconds");
                        ModConfig cfg = client.getConfig();
                        cfg.spacingSeconds = seconds;
                        cfg.sanitize();
                        cfg.save();
                        client.syncConfigToBridge();
                        feedback(ctx.getSource(),
                            String.format("Espaçamento base: %.1fs (variação ±%.1fs → janela %.1fs–%.1fs).",
                                cfg.spacingSeconds, cfg.varianceSeconds,
                                Math.max(1.0, cfg.spacingSeconds - cfg.varianceSeconds),
                                cfg.spacingSeconds + cfg.varianceSeconds),
                            ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator variance <seconds>
            .then(literal("variance")
                .then(argument("seconds", DoubleArgumentType.doubleArg(0.0, 120.0))
                    .executes(ctx -> {
                        double variance = DoubleArgumentType.getDouble(ctx, "seconds");
                        ModConfig cfg = client.getConfig();
                        cfg.varianceSeconds = variance;
                        cfg.sanitize();
                        cfg.save();
                        client.syncConfigToBridge();
                        feedback(ctx.getSource(),
                            String.format("Variação do espaçamento: ±%.1fs (espaçamento efetivo: %.1fs–%.1fs).",
                                cfg.varianceSeconds,
                                Math.max(1.0, cfg.spacingSeconds - cfg.varianceSeconds),
                                cfg.spacingSeconds + cfg.varianceSeconds),
                            ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator apikey <key> | status | clear  (client-side only; NEVER echoes raw key!)
            .then(literal("apikey")
                .then(literal("status").executes(ctx -> {
                    if (!client.getBridge().isConnected()) {
                        feedback(ctx.getSource(), "Bridge desconectado — não foi possível consultar o status da API key.", ChatFormatting.RED);
                        return 0;
                    }
                    client.requestApiKeyStatus();
                    return 1;
                }))
                .then(literal("clear").executes(ctx -> {
                    if (!client.getBridge().isConnected()) {
                        feedback(ctx.getSource(), "Bridge desconectado — inicie o Bridge antes de limpar a chave.", ChatFormatting.RED);
                        return 0;
                    }
                    client.clearApiKey();
                    feedback(ctx.getSource(), "Solicitação para remover a API key enviada ao Bridge local.", ChatFormatting.YELLOW);
                    return 1;
                }))
                .then(argument("key", StringArgumentType.word())
                    .executes(ctx -> {
                        String rawKey = StringArgumentType.getString(ctx, "key").trim();
                        if (rawKey.length() < 12) {
                            feedback(ctx.getSource(), "Chave muito curta — verifique se colou a Gemini API key completa.", ChatFormatting.RED);
                            return 0;
                        }
                        if (!client.getBridge().isConnected()) {
                            feedback(ctx.getSource(), "Bridge offline. Inicie o Bridge para salvar a API key com segurança.", ChatFormatting.RED);
                            return 0;
                        }
                        client.sendApiKeyToBridge(rawKey);
                        String masked = maskKey(rawKey);
                        feedback(ctx.getSource(),
                            "API key (" + masked + ") enviada localmente ao Bridge (nunca sai da sua máquina).",
                            ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator model <model_name>
            .then(literal("model")
                .then(argument("model", StringArgumentType.word())
                    .suggests((ctx, builder) -> {
                        for (String m : GEMINI_MODELS) builder.suggest(m);
                        return builder.buildFuture();
                    })
                    .executes(ctx -> {
                        String model = StringArgumentType.getString(ctx, "model").trim();
                        ModConfig cfg = client.getConfig();
                        cfg.llmModel = model;
                        cfg.save();
                        client.syncConfigToBridge();
                        feedback(ctx.getSource(), "Modelo Gemini alterado para: " + model, ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator tts <kokoro|piper|gemini|openai|elevenlabs|off>
            .then(literal("tts")
                .then(argument("engine", StringArgumentType.word())
                    .suggests((ctx, builder) -> {
                        for (String e : TTS_ENGINES) builder.suggest(e);
                        return builder.buildFuture();
                    })
                    .executes(ctx -> {
                        String engine = StringArgumentType.getString(ctx, "engine").toLowerCase();
                        if (!TTS_ENGINES.contains(engine)) {
                            feedback(ctx.getSource(), "Motor TTS inválido. Use: " + String.join(", ", TTS_ENGINES) + ".", ChatFormatting.RED);
                            return 0;
                        }
                        ModConfig cfg = client.getConfig();
                        cfg.ttsEngine = engine;
                        cfg.save();
                        client.syncConfigToBridge();
                        String hint = switch (engine) {
                            case "gemini" -> " (reaproveita sua Gemini API key; vozes: Charon, Kore, Puck, Fenrir)";
                            case "openai" -> " (configure a chave com /narrator ttskey openai <chave>; vozes: onyx, ash, echo)";
                            case "elevenlabs" -> " (configure a chave com /narrator ttskey elevenlabs <chave>; vozes: adam, rachel ou voice_id)";
                            default -> "";
                        };
                        feedback(ctx.getSource(), "Motor TTS alterado para: " + engine + hint, ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator ttsmodel <model|default>
            .then(literal("ttsmodel")
                .then(argument("model", StringArgumentType.word())
                    .suggests((ctx, builder) -> {
                        for (String m : TTS_MODELS) builder.suggest(m);
                        return builder.buildFuture();
                    })
                    .executes(ctx -> {
                        String model = StringArgumentType.getString(ctx, "model").trim();
                        ModConfig cfg = client.getConfig();
                        cfg.ttsModel = model.equalsIgnoreCase("default") ? "" : model;
                        cfg.save();
                        client.syncConfigToBridge();
                        feedback(ctx.getSource(),
                            cfg.ttsModel.isEmpty()
                                ? "Modelo TTS restaurado para o padrão do provedor."
                                : "Modelo TTS alterado para: " + cfg.ttsModel,
                            ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator ttskey <gemini|openai|elevenlabs> <key|status|clear>
            .then(literal("ttskey")
                .then(argument("provider", StringArgumentType.word())
                    .suggests((ctx, builder) -> {
                        for (String p : CLOUD_TTS_PROVIDERS) builder.suggest(p);
                        return builder.buildFuture();
                    })
                    .then(literal("status").executes(ctx -> {
                        String prov = StringArgumentType.getString(ctx, "provider").toLowerCase();
                        if (!CLOUD_TTS_PROVIDERS.contains(prov)) {
                            feedback(ctx.getSource(), "Provedor TTS inválido. Use: gemini, openai ou elevenlabs.", ChatFormatting.RED);
                            return 0;
                        }
                        if (!client.getBridge().isConnected()) {
                            feedback(ctx.getSource(), "Bridge desconectado.", ChatFormatting.RED);
                            return 0;
                        }
                        client.requestProviderApiKeyStatus(prov + "_tts");
                        return 1;
                    }))
                    .then(literal("clear").executes(ctx -> {
                        String prov = StringArgumentType.getString(ctx, "provider").toLowerCase();
                        if (!CLOUD_TTS_PROVIDERS.contains(prov)) {
                            feedback(ctx.getSource(), "Provedor TTS inválido. Use: gemini, openai ou elevenlabs.", ChatFormatting.RED);
                            return 0;
                        }
                        if (!client.getBridge().isConnected()) {
                            feedback(ctx.getSource(), "Bridge desconectado.", ChatFormatting.RED);
                            return 0;
                        }
                        client.clearProviderApiKey(prov + "_tts");
                        feedback(ctx.getSource(), "Solicitação para remover a API key de " + prov + " TTS enviada.", ChatFormatting.YELLOW);
                        return 1;
                    }))
                    .then(argument("key", StringArgumentType.word())
                        .executes(ctx -> {
                            String prov = StringArgumentType.getString(ctx, "provider").toLowerCase();
                            String rawKey = StringArgumentType.getString(ctx, "key").trim();
                            if (!CLOUD_TTS_PROVIDERS.contains(prov)) {
                                feedback(ctx.getSource(), "Provedor TTS inválido. Use: gemini, openai ou elevenlabs.", ChatFormatting.RED);
                                return 0;
                            }
                            if (rawKey.length() < 12) {
                                feedback(ctx.getSource(), "Chave muito curta — verifique se colou a API key completa.", ChatFormatting.RED);
                                return 0;
                            }
                            if (!client.getBridge().isConnected()) {
                                feedback(ctx.getSource(), "Bridge offline. Inicie o Bridge para salvar a chave.", ChatFormatting.RED);
                                return 0;
                            }
                            client.sendProviderApiKeyToBridge(prov + "_tts", rawKey);
                            feedback(ctx.getSource(),
                                "API key de " + prov + " TTS (" + maskKey(rawKey) + ") enviada localmente ao Bridge.",
                                ChatFormatting.GREEN);
                            return 1;
                        }))))
            // /narrator voice <voice_id>
            .then(literal("voice")
                .then(argument("voice", StringArgumentType.word())
                    .suggests((ctx, builder) -> {
                        for (String v : VOICE_SUGGESTIONS) {
                            builder.suggest(v);
                        }
                        return builder.buildFuture();
                    })
                    .executes(ctx -> {
                        String voice = StringArgumentType.getString(ctx, "voice").trim();
                        ModConfig cfg = client.getConfig();
                        cfg.ttsVoice = voice;
                        cfg.save();
                        client.syncConfigToBridge();
                        feedback(ctx.getSource(), "Voz TTS alterada para: " + voice, ChatFormatting.GREEN);
                        if (!cfg.effectiveVoice().equals(voice)) {
                            feedback(ctx.getSource(), "A personalidade " + cfg.toneLabel() + " usa a própria voz ("
                                + cfg.effectiveVoice() + "). A sua vale quando você trocar o tom.", ChatFormatting.GOLD);
                        }
                        return 1;
                    })))
            // /narrator volume <0-100>
            .then(literal("volume")
                .then(argument("percent", IntegerArgumentType.integer(0, 100))
                    .executes(ctx -> {
                        int vol = IntegerArgumentType.getInteger(ctx, "percent");
                        ModConfig cfg = client.getConfig();
                        cfg.volumePercent = vol;
                        cfg.save();
                        client.syncConfigToBridge();
                        feedback(ctx.getSource(), "Volume da narração: " + vol + "%", ChatFormatting.GREEN);
                        return 1;
                    })))
            // /narrator bridge start | stop | restart | status | autostart <on|off> | path <dir>
            .then(literal("bridge")
                .then(literal("status").executes(ctx -> {
                    var pm = client.getProcessManager();
                    feedback(ctx.getSource(), String.format("Auto-start: %s | Processo: %s | Bridge incluído no .jar: %s | Dados: %s",
                        client.getConfig().autoStartBridge ? "ON" : "OFF",
                        pm.isManagedProcessAlive() ? "RODANDO (PID " + pm.managedPid() + ")" : "INATIVO",
                        BridgeBundle.isEmbedded() ? "sim" : "não",
                        BridgeBundle.dataDirectory()),
                        ChatFormatting.AQUA);
                    if (!pm.getLastStatus().isEmpty()) feedback(ctx.getSource(), pm.getLastStatus(), ChatFormatting.GRAY);
                    return 1;
                }))
                .then(literal("start").executes(ctx -> {
                    reportWhenDone(ctx.getSource(), client.startBridgeAsync());
                    return 1;
                }))
                .then(literal("stop").executes(ctx -> {
                    reportWhenDone(ctx.getSource(), client.stopBridgeAsync().thenApply(stopped ->
                        stopped ? "Bridge encerrado." : "Nenhum processo do Bridge estava sob controle do mod."));
                    return 1;
                }))
                .then(literal("restart").executes(ctx -> {
                    reportWhenDone(ctx.getSource(), client.restartBridgeAsync());
                    return 1;
                }))
                .then(literal("autostart")
                    .then(literal("on").executes(ctx -> {
                        client.getConfig().autoStartBridge = true;
                        client.getConfig().save();
                        feedback(ctx.getSource(), "Auto-start do Bridge: LIGADO.", ChatFormatting.GREEN);
                        return 1;
                    }))
                    .then(literal("off").executes(ctx -> {
                        client.getConfig().autoStartBridge = false;
                        client.getConfig().save();
                        feedback(ctx.getSource(), "Auto-start do Bridge: DESLIGADO.", ChatFormatting.YELLOW);
                        return 1;
                    })))
                .then(literal("path")
                    .then(argument("directory", StringArgumentType.greedyString())
                        .executes(ctx -> {
                            String dir = StringArgumentType.getString(ctx, "directory").trim().replace("\"", "");
                            client.getConfig().bridgeDirectory = dir;
                            client.getConfig().save();
                            boolean usable;
                            try {
                                usable = client.getProcessManager().isUsableDirectory(Path.of(dir));
                            } catch (InvalidPathException e) {
                                usable = false;
                            }
                            if (usable) {
                                feedback(ctx.getSource(), "Pasta do Bridge salva. Aplique com /narrator bridge restart.", ChatFormatting.GREEN);
                            } else {
                                feedback(ctx.getSource(), "Caminho salvo, mas não há um Bridge em: " + dir, ChatFormatting.RED);
                            }
                            return 1;
                        }))));

        dispatcher.register(root);
    }

    private static boolean requireBridge(FabricClientCommandSource src, NarratorJoeClient client) {
        if (client.getBridge().isConnected()) return true;
        feedback(src, "Bridge desconectado. Veja /narrator config, aba Sistema.", ChatFormatting.RED);
        return false;
    }

    private static void reportWhenDone(FabricClientCommandSource src, CompletableFuture<String> work) {
        work.thenAccept(msg -> Minecraft.getInstance().execute(() -> feedback(src, msg, ChatFormatting.AQUA)));
    }

    private static void showStatus(FabricClientCommandSource src, NarratorJoeClient client) {
        ModConfig cfg = client.getConfig();
        var bridge = client.getBridge();
        String conn = bridge.isConnected() ? "CONECTADO (" + bridge.getBridgeState() + ")" : "DESCONECTADO";
        ChatFormatting connColor = bridge.isConnected() ? ChatFormatting.GREEN : ChatFormatting.RED;

        feedback(src, "=== NarratorJoe v2 Status ===", ChatFormatting.GOLD);
        feedback(src, "Bridge: " + conn + " | Ciclo do Jogo: " + client.getLifecycleState(), connColor);
        feedback(src, String.format("Tom: %s | Modo: %s | Tamanho: %s | Silêncio: %s",
            cfg.toneLabel(),
            cfg.pacingMode, cfg.lengthVariation,
            cfg.smartSilence ? "ON" : "OFF"), ChatFormatting.GRAY);
        feedback(src, String.format("Legendas: %s | Espaçamento: %.1fs (±%.1fs)",
            cfg.subtitlesEnabled ? "ON" : "OFF",
            cfg.spacingSeconds, cfg.varianceSeconds), ChatFormatting.GRAY);
        String ttsKeyInfo = CLOUD_TTS_PROVIDERS.contains(cfg.ttsEngine)
            ? " | TTS key: " + (bridge.isTtsKeyConfigured() ? bridge.getTtsKeyMask() : "NÃO CONFIGURADA")
            : "";
        feedback(src, String.format("LLM: %s (key: %s) | TTS: %s%s (%s, vol %d%%)%s",
            cfg.llmModel,
            bridge.isApiKeyConfigured() ? bridge.getApiKeyMask() : "NÃO CONFIGURADA",
            cfg.ttsEngine,
            cfg.ttsModel.isEmpty() ? "" : "/" + cfg.ttsModel,
            cfg.effectiveVoice(), cfg.volumePercent, ttsKeyInfo), ChatFormatting.GRAY);
        if (bridge.isConnected()) {
            feedback(src, String.format("Latência EMA → LLM: %.0fms | TTS: %.0fms | Próx. fala: %s",
                bridge.getEmaLlmMs(), bridge.getEmaTtsMs(),
                bridge.getNextTriggerInS() >= 0 ? String.format("%.1fs", bridge.getNextTriggerInS()) : "--"),
                ChatFormatting.AQUA);
        }
    }

    private static void showHelp(FabricClientCommandSource src) {
        feedback(src, "=== Comandos /narrator (Client-Side) ===", ChatFormatting.GOLD);
        feedback(src, "/narrator config — abre a tela de configuração (ou aperte J)", ChatFormatting.GREEN);
        feedback(src, "/narrator status | pause | resume | test", ChatFormatting.WHITE);
        feedback(src, "/narrator ask <pergunta> | say <texto> | memory clear", ChatFormatting.WHITE);
        feedback(src, "/narrator tone <chronicle|ironic|epic|documentary|tense|chill|teacher|custom ...|personalidade.json>", ChatFormatting.WHITE);
        feedback(src, "/narrator mode <organic|minimal|dynamic|chatty|events_only> | length <auto|short|medium|long|varied> | silence <on|off>", ChatFormatting.WHITE);
        feedback(src, "/narrator subtitles <on|off>", ChatFormatting.WHITE);
        feedback(src, "/narrator spacing <segundos>  &  /narrator variance <segundos>", ChatFormatting.WHITE);
        feedback(src, "/narrator apikey <sua_chave_gemini> | status | clear", ChatFormatting.WHITE);
        feedback(src, "/narrator model <modelo> | tts <kokoro|piper|gemini|openai|elevenlabs|off> | ttsmodel <modelo|default>", ChatFormatting.WHITE);
        feedback(src, "/narrator ttskey <gemini|openai|elevenlabs> <chave|status|clear> | voice <voz> | volume <0-100>", ChatFormatting.WHITE);
        feedback(src, "/narrator bridge <status|start|stop|restart|autostart on/off|path ...>", ChatFormatting.WHITE);
    }

    public static void feedback(FabricClientCommandSource src, String msg, ChatFormatting color) {
        src.sendFeedback(Component.literal("[NarratorJoe] ").withStyle(ChatFormatting.GOLD)
            .append(Component.literal(msg).withStyle(color)));
    }

    private static String maskKey(String key) {
        if (key.length() <= 8) return "****";
        return key.substring(0, 4) + "..." + key.substring(key.length() - 4);
    }
}
