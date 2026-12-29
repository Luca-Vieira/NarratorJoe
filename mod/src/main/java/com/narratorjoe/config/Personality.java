package com.narratorjoe.config;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import net.fabricmc.loader.api.FabricLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.stream.Stream;

/**
 * A narrator personality read from {@code config/narratorjoe/personalities/<id>.json}.
 * Files only carry text and voice choices: they cannot set API keys, addresses or anything else.
 *
 * @param voices voice per TTS engine, used only while this personality is active
 * @param speed  speaking speed, or null to keep the player's own
 */
public record Personality(String id, String name, String prompt, Map<String, String> voices, Double speed) {
    /** Marks a tone that comes from a file, so a file can never shadow a built-in tone. */
    public static final String TONE_PREFIX = "file:";

    private static final Logger LOG = LoggerFactory.getLogger("NarratorJoe-Personality");
    private static final long MAX_FILE_BYTES = 64 * 1024;
    private static final int MAX_NAME = 40;
    private static final int MAX_PROMPT = 4000;
    private static final int MAX_LIST_ITEMS = 12;
    private static final int MAX_LIST_ITEM = 300;

    private static final String EXAMPLE = """
        {
          "name": "Capitão Barba-Cinza",
          "prompt": "Você é um velho capitão pirata, ranzinza mas de bom coração, que trata o jogador como o marujo mais desastrado da tripulação. Compara cavernas a porões de navio, minérios a tesouros e creepers a barris de pólvora.",
          "catchphrases": ["Com mil trovões!", "Marujo de água doce!"],
          "avoid": ["gírias modernas", "palavrões"],
          "examples": [
            "Diamantes! Nem no porto de Tortuga vi brilho igual, marujo.",
            "Esse creeper aí atrás não veio pedir um biscoito."
          ],
          "voices": { "kokoro": "pm_santa", "gemini": "Fenrir", "openai": "onyx", "elevenlabs": "george" },
          "speed": 0.95
        }
        """;

    /** Outcome of reading the folder: what can be used, and why each remaining file cannot. */
    public record Library(List<Personality> personalities, List<String> errors) {}

    private static volatile Library library = new Library(List.of(), List.of());

    public static Library library() { return library; }

    public static Path directory() {
        return FabricLoader.getInstance().getConfigDir().resolve("narratorjoe").resolve("personalities");
    }

    public String tone() { return TONE_PREFIX + id; }

    /** The personality a tone refers to, or null for built-in tones and files that are gone or broken. */
    public static Personality byTone(String tone) {
        return library.personalities().stream().filter(p -> p.tone().equals(tone)).findFirst().orElse(null);
    }

    /** Finds by file name or display name, as typed in a command. */
    public static Personality find(String text) {
        return library.personalities().stream()
            .filter(p -> p.id().equalsIgnoreCase(text) || p.name().equalsIgnoreCase(text))
            .findFirst().orElse(null);
    }

    /** Reads the folder again. The first call ever creates it with an example to copy from. */
    public static synchronized Library reload() {
        List<Personality> found = new ArrayList<>();
        List<String> errors = new ArrayList<>();
        Path dir = directory();
        try {
            if (Files.notExists(dir)) {
                Files.createDirectories(dir);
                Files.writeString(dir.resolve("pirata.json"), EXAMPLE, StandardCharsets.UTF_8);
            }
            List<Path> files;
            try (Stream<Path> children = Files.list(dir)) {
                files = children
                    .filter(p -> p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".json"))
                    .sorted().toList();
            }
            for (Path file : files) {
                try {
                    found.add(read(file));
                } catch (IOException | RuntimeException e) {
                    errors.add(file.getFileName() + ": " + describe(e));
                }
            }
        } catch (IOException e) {
            errors.add("Não foi possível ler " + dir + ": " + e.getMessage());
        }
        errors.forEach(e -> LOG.warn("Personality ignored: {}", e));
        library = new Library(List.copyOf(found), List.copyOf(errors));
        return library;
    }

    private static Personality read(Path file) throws IOException {
        if (Files.size(file) > MAX_FILE_BYTES) throw new IllegalArgumentException("arquivo maior que 64 KB");
        String raw = Files.readString(file, StandardCharsets.UTF_8);
        if (raw.startsWith("\uFEFF")) raw = raw.substring(1); // some Windows editors add a BOM
        if (!(JsonParser.parseString(raw) instanceof JsonObject json)) {
            throw new IllegalArgumentException("o conteúdo precisa estar entre { }");
        }

        String fileName = file.getFileName().toString();
        String id = fileName.substring(0, fileName.length() - ".json".length());
        String name = text(json, "name", MAX_NAME);
        String prompt = text(json, "prompt", MAX_PROMPT);
        if (prompt.isEmpty()) throw new IllegalArgumentException("falta o campo \"prompt\"");

        Double speed = null;
        if (json.has("speed")) {
            JsonElement value = json.get("speed");
            if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isNumber()) {
                throw new IllegalArgumentException("\"speed\" precisa ser um número, como 0.95");
            }
            speed = Math.clamp(value.getAsDouble(), 0.6, 1.8);
        }
        return new Personality(id, name.isEmpty() ? id : name, compose(prompt, json), voices(json), speed);
    }

    /** Turns the optional lists into instructions. They complement the narrator's own rules, never replace them. */
    private static String compose(String prompt, JsonObject json) {
        StringBuilder out = new StringBuilder(prompt);
        List<String> catchphrases = list(json, "catchphrases");
        if (!catchphrases.isEmpty()) {
            out.append("\nBordões (use só de vez em quando, nunca em falas seguidas): ")
                .append(String.join(" | ", catchphrases));
        }
        List<String> avoid = list(json, "avoid");
        if (!avoid.isEmpty()) out.append("\nEvite sempre: ").append(String.join("; ", avoid));
        List<String> examples = list(json, "examples");
        if (!examples.isEmpty()) {
            out.append("\nExemplos do seu jeito de falar (imite o estilo, nunca repita o texto):");
            examples.forEach(e -> out.append("\n- ").append(e));
        }
        return out.toString();
    }

    private static Map<String, String> voices(JsonObject json) {
        if (!json.has("voices")) return Map.of();
        if (!(json.get("voices") instanceof JsonObject byEngine)) {
            throw new IllegalArgumentException("\"voices\" precisa ser como { \"kokoro\": \"pm_santa\" }");
        }
        Map<String, String> voices = new HashMap<>();
        for (String engine : byEngine.keySet()) {
            if (!ModConfig.TTS_ENGINES.contains(engine)) {
                throw new IllegalArgumentException("motor de voz desconhecido em \"voices\": " + engine);
            }
            String voice = text(byEngine, engine, 64);
            if (!voice.isEmpty()) voices.put(engine, voice);
        }
        return Map.copyOf(voices);
    }

    private static String text(JsonObject json, String key, int maxLength) {
        if (!json.has(key)) return "";
        return checked(json.get(key), key, maxLength);
    }

    private static List<String> list(JsonObject json, String key) {
        if (!json.has(key)) return List.of();
        if (!json.get(key).isJsonArray()) {
            throw new IllegalArgumentException("\"" + key + "\" precisa ser uma lista entre [ ]");
        }
        List<String> items = new ArrayList<>();
        for (JsonElement item : json.getAsJsonArray(key)) {
            String value = checked(item, key, MAX_LIST_ITEM);
            if (!value.isEmpty()) items.add(value);
        }
        if (items.size() > MAX_LIST_ITEMS) {
            throw new IllegalArgumentException("\"" + key + "\" aceita até " + MAX_LIST_ITEMS + " itens");
        }
        return items;
    }

    private static String checked(JsonElement value, String key, int maxLength) {
        if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isString()) {
            throw new IllegalArgumentException("\"" + key + "\" precisa ser texto entre aspas");
        }
        String text = value.getAsString().strip();
        if (text.length() > maxLength) {
            throw new IllegalArgumentException("\"" + key + "\" passa de " + maxLength + " caracteres");
        }
        return text;
    }

    private static String describe(Exception e) {
        if (e instanceof CharacterCodingException) return "salve o arquivo com codificação UTF-8";
        if (e instanceof com.google.gson.JsonParseException) {
            // Gson puts the useful part ("... at line 3 column 5 path $.name") on the first line of the cause
            String detail = String.valueOf(e.getCause() != null ? e.getCause().getMessage() : e.getMessage());
            var position = java.util.regex.Pattern.compile("line (\\d+)").matcher(detail);
            return "JSON inválido" + (position.find() ? " perto da linha " + position.group(1) : "")
                + " (confira vírgulas e aspas)";
        }
        return e.getMessage();
    }
}
