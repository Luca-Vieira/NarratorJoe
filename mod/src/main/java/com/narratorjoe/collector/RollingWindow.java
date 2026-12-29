package com.narratorjoe.collector;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Continuous dynamic accumulator that records gameplay episodes and salience-scored moments
 * from the end of the previous snapshot right up until the exact millisecond the next
 * snapshot is cut. Never static; advances strictly on {@code game_active_ms}.
 */
public final class RollingWindow {
    public record KeyMoment(int salience, long activeMs, String event, String detail) {}
    public record ChatSnippet(String sender, String text, long activeMs) {}

    private long startActiveMs = 0L;
    private float startHealth = -1f;
    private int startFood = -1;
    private double distanceTraveled = 0.0;

    private final Map<String, Integer> blocksBroken = new HashMap<>();
    private final Map<String, Integer> blocksPlaced = new HashMap<>();
    private final Map<String, Integer> itemsGained = new HashMap<>();
    private final Map<String, Integer> itemsLost = new HashMap<>();
    private final Map<String, Integer> attackedEntities = new HashMap<>();
    private final Map<String, Integer> nearbyDeaths = new HashMap<>();
    private final Map<String, Integer> stationsUsed = new HashMap<>();
    private final List<String> advancements = new ArrayList<>();
    private final List<ChatSnippet> chatMessages = new ArrayList<>();

    private float totalDamageTaken = 0f;
    private float totalHealed = 0f;
    private boolean closeCall = false;
    private boolean playerDied = false;
    private boolean sleptInBed = false;
    private boolean tradedWithVillager = false;
    private String deathDetail = "";
    private String lastBiomeChange = null;
    private String lastDimensionChange = null;

    private final Map<String, KeyMoment> momentsByKey = new LinkedHashMap<>();

    public synchronized void reset(long nowActiveMs, float currentHealth, int currentFood) {
        this.startActiveMs = nowActiveMs;
        this.startHealth = currentHealth;
        this.startFood = currentFood;
        this.distanceTraveled = 0.0;
        this.blocksBroken.clear();
        this.blocksPlaced.clear();
        this.itemsGained.clear();
        this.itemsLost.clear();
        this.attackedEntities.clear();
        this.nearbyDeaths.clear();
        this.stationsUsed.clear();
        this.advancements.clear();
        this.chatMessages.clear();
        this.totalDamageTaken = 0f;
        this.totalHealed = 0f;
        this.closeCall = false;
        this.playerDied = false;
        this.sleptInBed = false;
        this.tradedWithVillager = false;
        this.deathDetail = "";
        this.lastBiomeChange = null;
        this.lastDimensionChange = null;
        this.momentsByKey.clear();
    }

    public synchronized void recordDistance(double blocks) {
        if (blocks > 0.0 && blocks < 50.0) {
            distanceTraveled += blocks;
        }
    }

    public synchronized void recordBlockBroken(String blockId, long nowActiveMs) {
        blocksBroken.merge(blockId, 1, Integer::sum);
        if (isRareOre(blockId)) {
            int total = blocksBroken.get(blockId);
            recordMoment("rare_ore_" + blockId, 78, nowActiveMs, "rare_ore_mined", total + "x " + shortId(blockId));
        }
    }

    public synchronized void recordBlockPlaced(String blockId) {
        blocksPlaced.merge(blockId, 1, Integer::sum);
    }

    public synchronized void recordItemDelta(String itemId, int delta, long nowActiveMs) {
        if (delta > 0) {
            itemsGained.merge(itemId, delta, Integer::sum);
            if (isValuableItem(itemId)) {
                recordMoment("valuable_gain_" + itemId, 72, nowActiveMs, "valuable_item_gained",
                    itemsGained.get(itemId) + "x " + shortId(itemId));
            }
        } else if (delta < 0) {
            itemsLost.merge(itemId, -delta, Integer::sum);
        }
    }

    public synchronized void recordStationUsed(String stationName, long nowActiveMs) {
        stationsUsed.merge(stationName, 1, Integer::sum);
        if ("enchanting_table".equals(stationName)) {
            recordMoment("station_enchant", 70, nowActiveMs, "enchanting_used", "mesa de encantamentos");
        } else if ("villager_trade".equals(stationName)) {
            recordMoment("station_trade", 62, nowActiveMs, "villager_browsing", "negociando com villager");
        }
    }

    public synchronized void recordVillagerTrade(long nowActiveMs, String detail) {
        tradedWithVillager = true;
        stationsUsed.merge("villager_trade", 1, Integer::sum);
        recordMoment("villager_traded", 74, nowActiveMs, "villager_traded", detail);
    }

    /** Net result of a visit to a container, crafting station or the player's own inventory. */
    public synchronized void recordStationResult(String station, List<String> gained, List<String> lost, long nowActiveMs) {
        String gainedText = String.join(", ", gained.subList(0, Math.min(3, gained.size())));
        String lostText = String.join(", ", lost.subList(0, Math.min(3, lost.size())));
        switch (station) {
            case "villager_trade" -> {
                if (!gained.isEmpty()) recordVillagerTrade(nowActiveMs, "trocou por " + gainedText);
            }
            case "crafting_table", "inventory" -> {
                // Something in, something out: the player crafted (rather than dropped or picked up) items
                if (!gained.isEmpty() && !lost.isEmpty()) {
                    boolean milestone = gained.stream().anyMatch(RollingWindow::isMilestoneCraft);
                    recordMoment("crafted_" + gainedText, milestone ? 70 : 56, nowActiveMs, "item_crafted", gainedText);
                }
            }
            case "furnace", "blast_furnace", "smoker" -> {
                if (!gained.isEmpty()) recordMoment("smelted", 54, nowActiveMs, "item_smelted", gainedText);
            }
            case "anvil" -> {
                if (!gained.isEmpty()) recordMoment("anvil_result", 60, nowActiveMs, "anvil_used", gainedText);
            }
            case "chest" -> {
                if (!gained.isEmpty()) recordMoment("chest_taken", 55, nowActiveMs, "chest_items_taken", gainedText);
                if (!lost.isEmpty()) recordMoment("chest_stored", 45, nowActiveMs, "chest_items_stored", lostText);
            }
            default -> {
                // Enchanting and brewing already produce their own moments
            }
        }
    }

    public synchronized void recordFishCaught(String detail, long nowActiveMs) {
        recordMoment("fish_caught", 64, nowActiveMs, "fish_caught", detail);
    }

    public synchronized void recordConsumed(String itemId, long nowActiveMs) {
        boolean special = itemId.contains("golden_apple") || itemId.contains("potion");
        recordMoment("consumed", special ? 68 : 48, nowActiveMs, "food_or_drink_consumed", shortId(itemId));
    }

    public synchronized void recordMounted(String vehicleId, long nowActiveMs) {
        recordMoment("mounted", 57, nowActiveMs, "started_riding", shortId(vehicleId));
    }

    public synchronized void recordSkyChange(String phase, long nowActiveMs) {
        recordMoment("sky_change", 50, nowActiveMs, "time_changed", phase);
    }

    public synchronized void recordSleep(long nowActiveMs) {
        sleptInBed = true;
        recordMoment("slept_in_bed", 64, nowActiveMs, "slept_in_bed", "descansou na cama");
    }

    public synchronized void recordAdvancement(String text, boolean highTier, long nowActiveMs) {
        String clean = truncate(text, 120);
        if (clean.isEmpty()) return;
        if (advancements.size() < 4) {
            advancements.add(clean);
        }
        recordMoment("adv_" + clean.hashCode(), highTier ? 88 : 82, nowActiveMs, "advancement_unlocked", clean);
    }

    public synchronized void recordDeathMessage(String text, long nowActiveMs) {
        String clean = truncate(text, 120);
        if (clean.isEmpty()) return;
        recordMoment("death_msg_" + clean.hashCode(), 80, nowActiveMs, "game_death_event", clean);
    }

    public synchronized void recordChatMessage(String sender, String text, boolean addressedNarrator, long nowActiveMs) {
        String clean = truncate(text, 140);
        if (clean.isEmpty()) return;
        String cleanSender = sender == null ? "" : truncate(sender, 32);
        if (chatMessages.size() >= 3) {
            chatMessages.removeFirst();
        }
        chatMessages.add(new ChatSnippet(cleanSender, clean, nowActiveMs));
        String detail = cleanSender.isEmpty() ? clean : (cleanSender + ": " + clean);
        if (addressedNarrator) {
            recordMoment("chat_narrator", 90, nowActiveMs, "chat_addressed_narrator", detail);
        } else {
            recordMoment("chat_msg", 66, nowActiveMs, "player_chat", detail);
        }
    }

    public synchronized void recordAttack(String entityId, long nowActiveMs) {
        attackedEntities.merge(entityId, 1, Integer::sum);
        recordMoment("combat_engaged", 60, nowActiveMs, "combat_engaged", "atacando " + shortId(entityId));
    }

    public synchronized void recordNearbyEntityDeath(String entityId, long nowActiveMs) {
        nearbyDeaths.merge(entityId, 1, Integer::sum);
        int salience = isBoss(entityId) ? 98 : 65;
        recordMoment("kill_" + entityId, salience, nowActiveMs, "mob_defeated",
            nearbyDeaths.get(entityId) + "x " + shortId(entityId));
    }

    public synchronized void recordHealthChange(float prevHp, float newHp, boolean threatsNearby, long nowActiveMs) {
        float delta = newHp - prevHp;
        if (delta < -0.5f) {
            totalDamageTaken += -delta;
            if (newHp <= 0.0f) {
                playerDied = true;
                deathDetail = threatsNearby ? "morto em combate" : "morto por acidente ambiental";
                recordMoment("player_death", 100, nowActiveMs, "player_death", deathDetail);
            } else if (newHp <= 5.0f) {
                closeCall = true;
                recordMoment("health_critical", 90, nowActiveMs, "health_critical",
                    String.format("%.1f corações restantes", newHp / 2.0f));
            } else if (-delta >= 5.0f) {
                recordMoment("heavy_hit", 74, nowActiveMs, "heavy_damage_taken",
                    String.format("-%.1f corações de uma vez", -delta / 2.0f));
            }
        } else if (delta > 1.0f) {
            totalHealed += delta;
        }
    }

    public synchronized void recordBiomeChange(String fromBiome, String toBiome, long nowActiveMs) {
        lastBiomeChange = shortId(fromBiome) + " -> " + shortId(toBiome);
        recordMoment("biome_change", 52, nowActiveMs, "biome_entered", shortId(toBiome));
    }

    public synchronized void recordDimensionChange(String fromDim, String toDim, long nowActiveMs) {
        lastDimensionChange = shortId(fromDim) + " -> " + shortId(toDim);
        recordMoment("dimension_change", 88, nowActiveMs, "dimension_changed", lastDimensionChange);
    }

    public synchronized void recordMoment(String dedupKey, int salience, long nowActiveMs, String event, String detail) {
        KeyMoment existing = momentsByKey.get(dedupKey);
        if (existing == null || salience >= existing.salience()) {
            momentsByKey.put(dedupKey, new KeyMoment(salience, nowActiveMs, event, detail));
        }
    }

    public synchronized boolean hasMeaningfulActivity() {
        return !blocksBroken.isEmpty()
            || !blocksPlaced.isEmpty()
            || !attackedEntities.isEmpty()
            || !nearbyDeaths.isEmpty()
            || !stationsUsed.isEmpty()
            || !advancements.isEmpty()
            || !chatMessages.isEmpty()
            || sleptInBed
            || tradedWithVillager
            || totalDamageTaken > 0.5f
            || playerDied
            || distanceTraveled > 12.0
            || !momentsByKey.isEmpty();
    }

    public synchronized float getStartHealth(float fallback) {
        return startHealth >= 0f ? startHealth : fallback;
    }

    public synchronized int getStartFood(int fallback) {
        return startFood >= 0 ? startFood : fallback;
    }

    public synchronized long getDurationMs(long nowActiveMs) {
        return Math.max(0L, nowActiveMs - startActiveMs);
    }

    public synchronized float getTotalDamageTaken() {
        return totalDamageTaken;
    }

    public synchronized boolean isPlayerDied() {
        return playerDied;
    }

    public synchronized boolean isCloseCall() {
        return closeCall;
    }

    public synchronized boolean hadStationsUsed() {
        return !stationsUsed.isEmpty();
    }

    public synchronized int totalBlocksBroken() {
        return blocksBroken.values().stream().mapToInt(Integer::intValue).sum();
    }

    public synchronized int totalBlocksPlaced() {
        return blocksPlaced.values().stream().mapToInt(Integer::intValue).sum();
    }

    public synchronized boolean hadCombat() {
        return !attackedEntities.isEmpty() || !nearbyDeaths.isEmpty() || totalDamageTaken > 1.5f;
    }

    public synchronized double getDistanceTraveled() {
        return distanceTraveled;
    }

    /**
     * Serializes aggregated semantic episodes (not raw event dumps).
     */
    public synchronized JsonArray buildEpisodesJson() {
        JsonArray arr = new JsonArray();

        if (!advancements.isEmpty()) {
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "advancements");
            JsonArray list = new JsonArray();
            for (String a : advancements) list.add(a);
            ep.add("unlocked", list);
            arr.add(ep);
        }

        if (!blocksBroken.isEmpty()) {
            List<Map.Entry<String, Integer>> top = topEntries(blocksBroken, 4);
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "mining");
            ep.addProperty("total_blocks", totalBlocksBroken());
            ep.addProperty("primary", top.getFirst().getKey());
            JsonObject breakdown = new JsonObject();
            for (var e : top) breakdown.addProperty(e.getKey(), e.getValue());
            ep.add("breakdown", breakdown);
            arr.add(ep);
        }

        if (!blocksPlaced.isEmpty()) {
            List<Map.Entry<String, Integer>> top = topEntries(blocksPlaced, 4);
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "building");
            ep.addProperty("total_blocks", totalBlocksPlaced());
            ep.addProperty("primary", top.getFirst().getKey());
            JsonObject breakdown = new JsonObject();
            for (var e : top) breakdown.addProperty(e.getKey(), e.getValue());
            ep.add("breakdown", breakdown);
            arr.add(ep);
        }

        if (hadCombat() || playerDied) {
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "combat");
            ep.addProperty("damage_taken", round1(totalDamageTaken));
            ep.addProperty("healed", round1(totalHealed));
            ep.addProperty("close_call", closeCall);
            ep.addProperty("player_died", playerDied);
            if (!deathDetail.isEmpty()) ep.addProperty("death_detail", deathDetail);
            if (!attackedEntities.isEmpty()) {
                JsonObject attacked = new JsonObject();
                for (var e : topEntries(attackedEntities, 4)) attacked.addProperty(e.getKey(), e.getValue());
                ep.add("attacked", attacked);
            }
            if (!nearbyDeaths.isEmpty()) {
                JsonObject defeated = new JsonObject();
                for (var e : topEntries(nearbyDeaths, 4)) defeated.addProperty(e.getKey(), e.getValue());
                ep.add("defeated", defeated);
            }
            arr.add(ep);
        }

        if (!stationsUsed.isEmpty() || tradedWithVillager) {
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "stations");
            JsonObject used = new JsonObject();
            for (var e : topEntries(stationsUsed, 5)) used.addProperty(e.getKey(), e.getValue());
            ep.add("used", used);
            if (tradedWithVillager) ep.addProperty("villager_traded", true);
            arr.add(ep);
        }

        if (sleptInBed) {
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "rest");
            ep.addProperty("slept_in_bed", true);
            arr.add(ep);
        }

        if (!itemsGained.isEmpty() || !itemsLost.isEmpty()) {
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "inventory");
            if (!itemsGained.isEmpty()) {
                JsonObject gained = new JsonObject();
                for (var e : topEntries(itemsGained, 5)) gained.addProperty(e.getKey(), e.getValue());
                ep.add("gained", gained);
            }
            if (!itemsLost.isEmpty()) {
                JsonObject lost = new JsonObject();
                for (var e : topEntries(itemsLost, 5)) lost.addProperty(e.getKey(), e.getValue());
                ep.add("used_or_lost", lost);
            }
            arr.add(ep);
        }

        if (distanceTraveled >= 15.0 || lastBiomeChange != null || lastDimensionChange != null) {
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "travel");
            ep.addProperty("distance_blocks", Math.round(distanceTraveled));
            if (lastBiomeChange != null) ep.addProperty("biome_transition", lastBiomeChange);
            if (lastDimensionChange != null) ep.addProperty("dimension_transition", lastDimensionChange);
            arr.add(ep);
        }

        if (!chatMessages.isEmpty()) {
            JsonObject ep = new JsonObject();
            ep.addProperty("type", "chat");
            JsonArray msgs = new JsonArray();
            for (ChatSnippet c : chatMessages) {
                JsonObject o = new JsonObject();
                if (!c.sender().isEmpty()) o.addProperty("sender", c.sender());
                o.addProperty("text", c.text());
                msgs.add(o);
            }
            ep.add("messages", msgs);
            arr.add(ep);
        }

        return arr;
    }

    /**
     * Serializes the top N most salient moments with exact age in active-game milliseconds.
     */
    public synchronized JsonArray buildKeyMomentsJson(long nowActiveMs, int maxItems) {
        List<KeyMoment> sorted = new ArrayList<>(momentsByKey.values());
        sorted.sort(Comparator.comparingInt(KeyMoment::salience).reversed()
            .thenComparingLong(KeyMoment::activeMs).reversed());

        JsonArray arr = new JsonArray();
        int limit = Math.min(maxItems, sorted.size());
        for (int i = 0; i < limit; i++) {
            KeyMoment m = sorted.get(i);
            JsonObject obj = new JsonObject();
            obj.addProperty("salience", m.salience());
            obj.addProperty("age_ms", Math.max(0L, nowActiveMs - m.activeMs()));
            obj.addProperty("event", m.event());
            obj.addProperty("detail", m.detail());
            arr.add(obj);
        }
        return arr;
    }

    private static List<Map.Entry<String, Integer>> topEntries(Map<String, Integer> map, int max) {
        return map.entrySet().stream()
            .sorted(Map.Entry.<String, Integer>comparingByValue().reversed())
            .limit(max)
            .toList();
    }

    private static double round1(double val) {
        return Math.round(val * 10.0) / 10.0;
    }

    private static String shortId(String id) {
        if (id == null) return "unknown";
        int idx = id.indexOf(':');
        return idx >= 0 ? id.substring(idx + 1) : id;
    }

    private static String truncate(String s, int max) {
        if (s == null) return "";
        String clean = s.replaceAll("\\s+", " ").trim();
        return clean.length() <= max ? clean : clean.substring(0, max - 1) + "…";
    }

    private static boolean isRareOre(String id) {
        return id.contains("diamond_ore")
            || id.contains("emerald_ore")
            || id.contains("ancient_debris")
            || id.contains("gold_ore")
            || id.contains("iron_ore");
    }

    private static boolean isValuableItem(String id) {
        return id.contains("diamond")
            || id.contains("emerald")
            || id.contains("netherite")
            || id.contains("ancient_debris")
            || id.contains("totem_of_undying")
            || id.contains("elytra")
            || id.contains("enchanted_golden_apple");
    }

    private static boolean isMilestoneCraft(String item) {
        return item.contains("pickaxe")
            || item.contains("sword")
            || item.contains("chestplate")
            || item.contains("shield")
            || item.contains("enchanting_table")
            || item.contains("beacon")
            || item.contains("ender_eye");
    }

    private static boolean isBoss(String id) {
        return id.contains("ender_dragon") || id.contains("wither") || id.contains("warden");
    }
}
