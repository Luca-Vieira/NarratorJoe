package com.narratorjoe.collector;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.narratorjoe.config.ModConfig;
import com.narratorjoe.sync.ActiveClock;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.monster.Creeper;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.npc.villager.Villager;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.AnvilMenu;
import net.minecraft.world.inventory.BlastFurnaceMenu;
import net.minecraft.world.inventory.BrewingStandMenu;
import net.minecraft.world.inventory.ChestMenu;
import net.minecraft.world.inventory.CraftingMenu;
import net.minecraft.world.inventory.EnchantmentMenu;
import net.minecraft.world.inventory.FurnaceMenu;
import net.minecraft.world.inventory.MerchantMenu;
import net.minecraft.world.inventory.SmokerMenu;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Consumer;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Continuous client-side semantic collector for NarratorJoe v2.1.
 *
 * Collects:
 * - Real-time vitals, armor, movement, raycast target, directional threat radar & other players
 * - Continuous rolling episodes: mining, building, combat, inventory diffs, travel, sleep,
 *   crafting/furnace/enchanting/villager trade stations, advancements & chat messages
 * - Lightweight local POI/structure signature scan + automatic "home/base" detection
 */
public final class SemanticCollector {
    private static final int SCHEMA_VERSION = 2;
    private static final Pattern NARRATOR_MENTION_RE = Pattern.compile("\\b(joe|narrador|narrator)\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern ANGLE_CHAT_RE = Pattern.compile("^<([^>]{1,32})>\\s+(.+)$");
    private static final EquipmentSlot[] ARMOR_SLOTS = {
        EquipmentSlot.HEAD, EquipmentSlot.CHEST, EquipmentSlot.LEGS, EquipmentSlot.FEET
    };

    private final ModConfig config;
    private final ActiveClock clock;
    private final RollingWindow window = new RollingWindow();
    private final AtomicLong seqCounter = new AtomicLong(0);

    // Continuity trackers across ticks
    private boolean initializedForSession = false;
    private float prevHealth = -1f;
    private Vec3 prevPos = null;
    private String prevBiome = null;
    private String prevDimension = null;
    private boolean wasSleeping = false;
    private long stationaryMs = 0L;
    private long lastTickActiveMs = 0L;
    private long lastLivePulseWallMs = 0L;
    private int tickCounter = 0;

    // Station / menu tracking
    private int lastContainerId = -1;
    private String activeStationName = null;

    // Home / base & POI tracking (per dimension)
    private final Map<String, BlockPos> homeByDimension = new HashMap<>();
    private double prevHomeDist = -1.0;
    private Set<String> cachedNearbyPois = new LinkedHashSet<>();

    // Net inventory change per menu visit, attributed to the station that was open
    private static final int MENU_SETTLE_TICKS = 5; // the server returns grid/cursor items after closing
    private String visitedStation = null;
    private int menuSettleTicks = 0;

    // Eating, riding, fishing and day/night trackers
    private static final long CATCH_WINDOW_MS = 2500L; // a caught fish flies to the player
    private ItemStack usingItem = ItemStack.EMPTY;
    private int usingItemTicksLeft = 0;
    private boolean wasPassenger = false;
    private boolean wasFishing = false;
    private long fishingEndedMs = Long.MIN_VALUE / 2;
    private String prevSkyPhase = null;

    // Inventory snapshot for client-side diffing
    private Map<String, Integer> prevInventory = new HashMap<>();
    // Tracked nearby living entity IDs to detect deaths client-side
    private final Map<Integer, String> trackedLiving = new HashMap<>();
    // Urgent cooldowns (in active-game ms) so critical alerts never spam
    private final Map<String, Long> urgentCooldownUntilMs = new HashMap<>();

    public SemanticCollector(ModConfig config, ActiveClock clock) {
        this.config = config;
        this.clock = clock;
    }

    public void resetSession() {
        initializedForSession = false;
        prevHealth = -1f;
        prevPos = null;
        prevBiome = null;
        prevDimension = null;
        wasSleeping = false;
        stationaryMs = 0L;
        lastTickActiveMs = 0L;
        tickCounter = 0;
        lastContainerId = -1;
        activeStationName = null;
        homeByDimension.clear();
        prevHomeDist = -1.0;
        cachedNearbyPois.clear();
        visitedStation = null;
        menuSettleTicks = 0;
        usingItem = ItemStack.EMPTY;
        wasPassenger = false;
        wasFishing = false;
        fishingEndedMs = Long.MIN_VALUE / 2;
        prevSkyPhase = null;
        prevInventory.clear();
        trackedLiving.clear();
        urgentCooldownUntilMs.clear();
        seqCounter.set(0);
        window.reset(0L, 20f, 20);
    }

    public void onPlayerAttackEntity(Entity target) {
        if (target == null) return;
        window.recordAttack(entityId(target), clock.nowActiveMs());
    }

    public void onPlayerUseBlock(Player player, InteractionHand hand) {
        if (player == null) return;
        ItemStack stack = player.getItemInHand(hand);
        if (!stack.isEmpty() && stack.getItem() instanceof BlockItem blockItem) {
            String blockId = BuiltInRegistries.BLOCK.getKey(blockItem.getBlock()).toString();
            window.recordBlockPlaced(blockId);
        }
    }

    public void onBlockBrokenClient(BlockState state) {
        if (state == null || state.isAir()) return;
        String blockId = BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString();
        window.recordBlockBroken(blockId, clock.nowActiveMs());
    }

    /**
     * Captures game system messages (advancements, pet/player death messages) cleanly in any language.
     */
    public void onGameMessage(Component message, boolean overlay, Minecraft mc, Consumer<JsonObject> urgentSink) {
        if (overlay || message == null) return;
        String raw = message.getString();
        if (raw == null || raw.isBlank() || raw.startsWith("[NarratorJoe]")) return;

        long nowActiveMs = clock.nowActiveMs();
        String key = (message.getContents() instanceof TranslatableContents tc) ? tc.getKey() : "";

        if (key.startsWith("chat.type.advancement.")) {
            boolean highTier = key.endsWith(".goal") || key.endsWith(".challenge");
            window.recordAdvancement(raw, highTier, nowActiveMs);
            if (highTier && mc.player != null && mc.level != null) {
                emitUrgentIfReady("advancement", 8000L, mc, nowActiveMs, urgentSink);
            }
        } else if (key.startsWith("death.")) {
            window.recordDeathMessage(raw, nowActiveMs);
        } else {
            // Some multiplayer servers send player chat via GAME system messages as `<Player> text`
            Matcher m = ANGLE_CHAT_RE.matcher(raw.trim());
            if (m.matches()) {
                handleIncomingChat(m.group(1), m.group(2), mc, urgentSink);
            }
        }
    }

    /**
     * Captures player chat messages. If the message addresses Joe/Narrator directly,
     * emits an urgent snapshot so the narrator replies right away.
     */
    public void onChatMessage(String sender, Component message, Minecraft mc, Consumer<JsonObject> urgentSink) {
        if (message == null) return;
        String raw = message.getString();
        if (raw == null || raw.isBlank() || raw.startsWith("[NarratorJoe]")) return;
        handleIncomingChat(sender, raw, mc, urgentSink);
    }

    private void handleIncomingChat(String sender, String rawText, Minecraft mc, Consumer<JsonObject> urgentSink) {
        long nowActiveMs = clock.nowActiveMs();
        boolean addressed = NARRATOR_MENTION_RE.matcher(rawText).find();
        window.recordChatMessage(sender, rawText, addressed, nowActiveMs);
        if (addressed && mc.player != null && mc.level != null) {
            emitUrgentIfReady("chat_mention", 3500L, mc, nowActiveMs, urgentSink);
        }
    }

    /** Private question from `/narrator ask`: reaches the narrator without going through the public chat. */
    public void askNarrator(String text, Minecraft mc, Consumer<JsonObject> urgentSink) {
        if (mc.player == null || mc.level == null) return;
        long nowActiveMs = clock.nowActiveMs();
        window.recordChatMessage(mc.player.getName().getString(), text, true, nowActiveMs);
        emitUrgentIfReady("chat_mention", 0L, mc, nowActiveMs, urgentSink);
    }

    /**
     * Called once per ACTIVE client tick. Continuously updates live trackers,
     * rolling episodes, urgent interrupt triggers, and periodic live pulses.
     */
    public void onActiveTick(
        Minecraft mc,
        Consumer<JsonObject> urgentSnapshotSink,
        Consumer<JsonObject> livePulseSink
    ) {
        LocalPlayer player = mc.player;
        ClientLevel level = mc.level;
        if (player == null || level == null) return;

        long nowActiveMs = clock.nowActiveMs();
        long dtMs = Math.max(0L, nowActiveMs - lastTickActiveMs);
        lastTickActiveMs = nowActiveMs;
        tickCounter++;

        float hp = player.getHealth();
        int food = player.getFoodData().getFoodLevel();
        String biome = currentBiomeId(level, player.blockPosition());
        String dim = level.dimension().identifier().toString();
        Vec3 pos = player.position();

        if (!initializedForSession) {
            initializedForSession = true;
            prevHealth = hp;
            prevPos = pos;
            prevBiome = biome;
            prevDimension = dim;
            wasSleeping = player.isSleeping();
            prevInventory = snapshotInventory(player);
            window.reset(nowActiveMs, hp, food);
            return;
        }

        // 1. Movement & stationary tracking
        double moved = prevPos != null ? pos.distanceTo(prevPos) : 0.0;
        if (moved < 0.08) {
            stationaryMs += dtMs;
        } else {
            stationaryMs = 0L;
            window.recordDistance(moved);
        }
        prevPos = pos;

        // 2. Sleep in bed -> marks home/base location automatically
        boolean sleeping = player.isSleeping();
        if (sleeping && !wasSleeping) {
            window.recordSleep(nowActiveMs);
            homeByDimension.put(dim, player.blockPosition().immutable());
        }
        wasSleeping = sleeping;

        // 3. Container / Crafting / Furnace / Villager trade menu tracking
        trackActiveStation(player, nowActiveMs);

        // 4. Biome / Dimension transitions
        if (prevBiome != null && !prevBiome.equals(biome)) {
            window.recordBiomeChange(prevBiome, biome, nowActiveMs);
            prevBiome = biome;
        }
        if (prevDimension != null && !prevDimension.equals(dim)) {
            window.recordDimensionChange(prevDimension, dim, nowActiveMs);
            prevDimension = dim;
            prevHomeDist = -1.0;
            emitUrgentIfReady("dimension_change", 6000L, mc, nowActiveMs, urgentSnapshotSink);
        }

        // 5. Scan nearby entities (every 4 ticks = 5Hz)
        RadarScan radar = null;
        if (tickCounter % 4 == 0) {
            radar = scanRadar(player, level, nowActiveMs);
            if (radar.ignitedCreeperClose) {
                window.recordMoment("creeper_ignited", 96, nowActiveMs, "creeper_ignited_close",
                    String.format("%.1fm %s", radar.ignitedCreeperDist, radar.ignitedCreeperBearing));
                emitUrgentIfReady("creeper_ignited", 5000L, mc, nowActiveMs, urgentSnapshotSink);
            }
            if (radar.bossNearbyName != null) {
                window.recordMoment("boss_nearby", 92, nowActiveMs, "boss_spotted", radar.bossNearbyName);
                emitUrgentIfReady("boss_spotted", 25000L, mc, nowActiveMs, urgentSnapshotSink);
            }
        }

        // 6. Lightweight POI & Base structure scan (every 20 ticks = 1Hz, stride-2 small cube)
        if (tickCounter % 20 == 0) {
            cachedNearbyPois = scanNearbyPois(level, player.blockPosition(), dim, radar);
            if (cachedNearbyPois.contains("ancient_city_or_deep_dark")) {
                window.recordMoment("poi_deep_dark", 76, nowActiveMs, "structure_discovered", "Deep Dark / Ancient City");
            } else if (cachedNearbyPois.contains("stronghold")) {
                window.recordMoment("poi_stronghold", 86, nowActiveMs, "structure_discovered", "Stronghold / Portal do End");
            } else if (cachedNearbyPois.contains("trial_chamber")) {
                window.recordMoment("poi_trial", 75, nowActiveMs, "structure_discovered", "Trial Chamber");
            } else if (cachedNearbyPois.contains("monster_spawner")) {
                window.recordMoment("poi_spawner", 70, nowActiveMs, "structure_discovered", "Monster Spawner / Dungeon");
            }
        }

        // 7. Health deltas & urgent survival triggers
        boolean threatsNow = radar != null && !radar.threats.isEmpty();
        if (Math.abs(hp - prevHealth) >= 0.5f) {
            window.recordHealthChange(prevHealth, hp, threatsNow, nowActiveMs);
            if (hp <= 0.0f && prevHealth > 0.0f) {
                emitUrgentIfReady("player_death", 4000L, mc, nowActiveMs, urgentSnapshotSink);
            } else if (hp <= 5.0f && prevHealth > 5.0f) {
                emitUrgentIfReady("health_critical", 12000L, mc, nowActiveMs, urgentSnapshotSink);
            }
            prevHealth = hp;
        }

        // 8. Inventory changes and everyday actions
        trackInventory(mc, player, nowActiveMs);
        trackPlayerActions(player, level, nowActiveMs);

        // 9. Periodic lightweight LIVE_PULSE for Bridge staleness/TTL checks
        long nowWall = System.currentTimeMillis();
        if (nowWall - lastLivePulseWallMs >= config.livePulseIntervalMs) {
            lastLivePulseWallMs = nowWall;
            if (radar == null) {
                radar = scanRadar(player, level, nowActiveMs);
            }
            livePulseSink.accept(buildLivePulse(player, level, radar, nowActiveMs));
        }
    }

    /**
     * Atomically cuts the rolling window and returns a complete JSON v2 snapshot
     * up to this exact millisecond, resetting the rolling accumulator for the next cycle.
     */
    public JsonObject cutSnapshot(Minecraft mc, String triggerReason, String priority, long maxTtlMs) {
        LocalPlayer player = mc.player;
        ClientLevel level = mc.level;
        if (player == null || level == null) return null;

        long nowActiveMs = clock.nowActiveMs();
        RadarScan radar = scanRadar(player, level, nowActiveMs);
        String dim = level.dimension().identifier().toString();
        cachedNearbyPois = scanNearbyPois(level, player.blockPosition(), dim, radar);
        long seq = seqCounter.incrementAndGet();

        JsonObject root = new JsonObject();
        root.addProperty("schema_version", SCHEMA_VERSION);

        JsonObject sync = new JsonObject();
        sync.addProperty("seq", seq);
        sync.addProperty("captured_active_ms", nowActiveMs);
        sync.addProperty("captured_wall_ms", System.currentTimeMillis());
        sync.addProperty("window_duration_ms", window.getDurationMs(nowActiveMs));
        sync.addProperty("trigger", triggerReason);
        sync.addProperty("priority", priority);
        sync.addProperty("max_ttl_ms", maxTtlMs);
        root.add("sync", sync);

        root.add("scene", buildSceneJson(player, level, radar));
        root.add("player", buildPlayerJson(mc, player));
        root.add("radar", radar.toJson());
        root.add("other_players", radar.otherPlayersJson());
        root.add("episodes", window.buildEpisodesJson());
        root.add("key_moments", window.buildKeyMomentsJson(nowActiveMs, 5));

        window.reset(nowActiveMs, player.getHealth(), player.getFoodData().getFoodLevel());
        return root;
    }

    /**
     * Diffs the inventory twice per second during play. While a menu is open nothing is diffed: dragging
     * a stack with the cursor would look like losing and then gaining those items. The net change is
     * computed once, shortly after the menu closes.
     */
    private void trackInventory(Minecraft mc, LocalPlayer player, long nowActiveMs) {
        if (mc.gui.screen() instanceof AbstractContainerScreen<?>) {
            visitedStation = activeStationName != null ? activeStationName : "inventory";
            menuSettleTicks = MENU_SETTLE_TICKS;
            return;
        }
        if (menuSettleTicks > 0) {
            menuSettleTicks--;
            return;
        }
        if (visitedStation == null && tickCounter % 10 != 0) return;

        Map<String, Integer> current = snapshotInventory(player);
        List<String> gained = new ArrayList<>();
        List<String> lost = new ArrayList<>();
        diffInventory(prevInventory, current, gained, lost, nowActiveMs);
        prevInventory = current;

        if (visitedStation != null) {
            window.recordStationResult(visitedStation, gained, lost, nowActiveMs);
            visitedStation = null;
        } else if (!gained.isEmpty() && nowActiveMs - fishingEndedMs <= CATCH_WINDOW_MS) {
            window.recordFishCaught(gained.getFirst(), nowActiveMs);
            fishingEndedMs = Long.MIN_VALUE / 2;
        }
    }

    private void trackPlayerActions(LocalPlayer player, ClientLevel level, long nowActiveMs) {
        // Eating/drinking: the use ends by itself only when the item was fully consumed
        if (player.isUsingItem()) {
            usingItem = player.getUseItem().copy();
            usingItemTicksLeft = player.getUseItemRemainingTicks();
        } else if (!usingItem.isEmpty()) {
            if (usingItemTicksLeft <= 1 && usingItem.has(DataComponents.CONSUMABLE)) {
                window.recordConsumed(itemId(usingItem), nowActiveMs);
            }
            usingItem = ItemStack.EMPTY;
        }

        boolean passenger = player.isPassenger();
        if (passenger && !wasPassenger && player.getVehicle() != null) {
            window.recordMounted(entityId(player.getVehicle()), nowActiveMs);
        }
        wasPassenger = passenger;

        boolean fishing = player.fishing != null;
        if (wasFishing && !fishing) fishingEndedMs = nowActiveMs;
        wasFishing = fishing;

        // Dawn and dusk only matter to someone who can see the sky
        if (tickCounter % 20 == 0) {
            String phase = classifyTimeOfDay(level.getOverworldClockTime() % 24000L);
            boolean changed = prevSkyPhase != null && !prevSkyPhase.equals(phase);
            prevSkyPhase = phase;
            if (changed && level.canSeeSky(player.blockPosition()) && level.dimension() == Level.OVERWORLD) {
                switch (phase) {
                    case "dawn" -> window.recordSkyChange("o sol nasceu", nowActiveMs);
                    case "dusk" -> window.recordSkyChange("o sol está se pondo", nowActiveMs);
                    case "night" -> window.recordSkyChange("anoiteceu", nowActiveMs);
                    default -> { }
                }
            }
        }
    }

    private void trackActiveStation(LocalPlayer player, long nowActiveMs) {
        AbstractContainerMenu menu = player.containerMenu;
        if (menu == null || menu == player.inventoryMenu) {
            lastContainerId = -1;
            activeStationName = null;
            return;
        }
        String station = classifyMenu(menu);
        activeStationName = station;
        if (station != null && menu.containerId != lastContainerId) {
            lastContainerId = menu.containerId;
            window.recordStationUsed(station, nowActiveMs);
        }
    }

    private static String classifyMenu(AbstractContainerMenu menu) {
        if (menu instanceof MerchantMenu) return "villager_trade";
        if (menu instanceof CraftingMenu) return "crafting_table";
        if (menu instanceof FurnaceMenu) return "furnace";
        if (menu instanceof BlastFurnaceMenu) return "blast_furnace";
        if (menu instanceof SmokerMenu) return "smoker";
        if (menu instanceof EnchantmentMenu) return "enchanting_table";
        if (menu instanceof AnvilMenu) return "anvil";
        if (menu instanceof BrewingStandMenu) return "brewing_stand";
        if (menu instanceof ChestMenu) return "chest";
        return null;
    }

    private Set<String> scanNearbyPois(ClientLevel level, BlockPos center, String dim, RadarScan radar) {
        Set<String> pois = new LinkedHashSet<>();
        boolean sawBed = false;
        boolean sawUtility = false;
        boolean sawBell = false;

        // Lightweight stride-2 scan (~10x6x10 -> ~675 lookups max, runs once per second)
        for (int dx = -10; dx <= 10; dx += 2) {
            for (int dy = -4; dy <= 4; dy += 2) {
                for (int dz = -10; dz <= 10; dz += 2) {
                    BlockPos p = center.offset(dx, dy, dz);
                    BlockState bs = level.getBlockState(p);
                    if (bs.isAir()) continue;
                    String id = BuiltInRegistries.BLOCK.getKey(bs.getBlock()).getPath();

                    if (id.endsWith("_bed")) {
                        sawBed = true;
                        homeByDimension.putIfAbsent(dim, p.immutable());
                    } else if (id.equals("crafting_table") || id.equals("furnace") || id.equals("blast_furnace")
                        || id.equals("smoker") || id.equals("chest") || id.equals("barrel")) {
                        sawUtility = true;
                    } else if (id.equals("spawner")) {
                        pois.add("monster_spawner");
                    } else if (id.equals("trial_spawner")) {
                        pois.add("trial_chamber");
                    } else if (id.equals("sculk_shrieker") || id.equals("sculk_catalyst")) {
                        pois.add("ancient_city_or_deep_dark");
                    } else if (id.equals("end_portal_frame")) {
                        pois.add("stronghold");
                    } else if (id.equals("nether_bricks")) {
                        pois.add("nether_fortress");
                    } else if (id.equals("gilded_blackstone")) {
                        pois.add("bastion_remnant");
                    } else if (id.contains("prismarine")) {
                        pois.add("ocean_monument");
                    } else if (id.equals("bell")) {
                        sawBell = true;
                    }
                }
            }
        }

        if (sawBed && sawUtility) {
            pois.add("player_base");
        }
        boolean hasVillager = radar != null && radar.notable.stream().anyMatch(n -> n.id.contains("villager"));
        if (sawBell || hasVillager) {
            pois.add("village");
        }
        return pois;
    }

    private void emitUrgentIfReady(
        String key,
        long cooldownMs,
        Minecraft mc,
        long nowActiveMs,
        Consumer<JsonObject> urgentSnapshotSink
    ) {
        long until = urgentCooldownUntilMs.getOrDefault(key, 0L);
        if (cooldownMs > 0 && nowActiveMs < until) return;
        urgentCooldownUntilMs.put(key, nowActiveMs + cooldownMs);
        JsonObject snapshot = cutSnapshot(mc, "urgent_" + key, "URGENT",
            key.equals("chat_mention") ? 15_000L : 4500L); // a late answer still beats ignoring the player
        if (snapshot != null) {
            urgentSnapshotSink.accept(snapshot);
        }
    }

    private JsonObject buildLivePulse(
        LocalPlayer player,
        ClientLevel level,
        RadarScan radar,
        long nowActiveMs
    ) {
        JsonObject pulse = new JsonObject();
        pulse.addProperty("game_active_ms", nowActiveMs);
        pulse.addProperty("health", round1(player.getHealth()));
        pulse.addProperty("food", player.getFoodData().getFoodLevel());
        pulse.addProperty("alive", player.isAlive() && player.getHealth() > 0f);
        pulse.addProperty("dimension", level.dimension().identifier().toString());
        pulse.addProperty("biome", currentBiomeId(level, player.blockPosition()));
        pulse.addProperty("threat_count", radar.threats.size());
        pulse.addProperty("nearest_threat", radar.threats.isEmpty() ? "" : radar.threats.getFirst().id);
        pulse.addProperty("nearest_threat_dist", radar.threats.isEmpty() ? -1.0 : round1(radar.threats.getFirst().distance));
        pulse.addProperty("tension", round2(computeTension(player, level, radar)));
        pulse.addProperty("has_activity", window.hasMeaningfulActivity());
        pulse.addProperty("window_age_ms", window.getDurationMs(nowActiveMs));
        return pulse;
    }

    private JsonObject buildSceneJson(LocalPlayer player, ClientLevel level, RadarScan radar) {
        String dim = level.dimension().identifier().toString();
        BlockPos pos = player.blockPosition();
        String biome = currentBiomeId(level, pos);
        int blockLight = level.getBrightness(LightLayer.BLOCK, pos);
        int skyLight = level.getBrightness(LightLayer.SKY, pos);
        boolean canSeeSky = level.canSeeSky(pos);
        long dayTime = level.getOverworldClockTime() % 24000L;

        String activity = inferActivity(player, radar);
        double tension = computeTension(player, level, radar);
        String environment = inferEnvironment(dim, pos, canSeeSky, blockLight, player.isUnderWater(), level);

        JsonObject scene = new JsonObject();
        scene.addProperty("activity", activity);
        scene.addProperty("tension", round2(tension));
        scene.addProperty("environment", environment);
        scene.addProperty("biome", biome);
        scene.addProperty("dimension", dim);
        scene.addProperty("time_of_day", classifyTimeOfDay(dayTime));
        scene.addProperty("weather", level.isThundering() ? "thunderstorm" : (level.isRaining() ? "rain" : "clear"));
        scene.addProperty("light_level", Math.max(blockLight, canSeeSky ? skyLight : 0));
        scene.addProperty("can_see_sky", canSeeSky);
        scene.addProperty("y_level", pos.getY());
        scene.add("home", buildHomeJson(dim, pos));

        JsonArray pois = new JsonArray();
        for (String poi : cachedNearbyPois) pois.add(poi);
        scene.add("nearby_pois", pois);
        return scene;
    }

    private JsonObject buildHomeJson(String dim, BlockPos playerPos) {
        JsonObject home = new JsonObject();
        BlockPos homePos = homeByDimension.get(dim);
        if (homePos == null) {
            home.addProperty("has_home", false);
            home.addProperty("near_home", false);
            home.addProperty("distance_blocks", -1);
            home.addProperty("relation", "unknown");
            return home;
        }
        double dist = Math.sqrt(homePos.distSqr(playerPos));
        boolean near = dist <= 40.0;
        String relation;
        if (near) {
            relation = "at_home";
        } else if (prevHomeDist >= 0.0 && dist < prevHomeDist - 8.0) {
            relation = "returning_home";
        } else if (prevHomeDist >= 0.0 && dist > prevHomeDist + 8.0) {
            relation = "leaving_home";
        } else {
            relation = "away";
        }
        prevHomeDist = dist;

        home.addProperty("has_home", true);
        home.addProperty("near_home", near);
        home.addProperty("distance_blocks", Math.round(dist));
        home.addProperty("relation", relation);
        return home;
    }

    private JsonObject buildPlayerJson(Minecraft mc, LocalPlayer player) {
        JsonObject p = new JsonObject();
        p.addProperty("name", player.getName().getString());

        JsonObject hp = new JsonObject();
        hp.addProperty("current", round1(player.getHealth()));
        hp.addProperty("max", round1(player.getMaxHealth()));
        hp.addProperty("delta", round1(player.getHealth() - window.getStartHealth(player.getHealth())));
        p.add("health", hp);

        JsonObject food = new JsonObject();
        food.addProperty("current", player.getFoodData().getFoodLevel());
        food.addProperty("delta", player.getFoodData().getFoodLevel() - window.getStartFood(player.getFoodData().getFoodLevel()));
        p.add("food", food);

        p.add("armor", buildArmorJson(player));
        p.addProperty("on_fire", player.isOnFire());
        p.addProperty("underwater", player.isUnderWater());
        p.addProperty("sleeping", player.isSleeping());
        p.addProperty("air_pct", player.getMaxAirSupply() > 0
            ? Math.round((player.getAirSupply() * 100.0) / player.getMaxAirSupply()) : 100);
        p.addProperty("main_hand", itemId(player.getMainHandItem()));
        p.addProperty("off_hand", itemId(player.getOffhandItem()));
        p.addProperty("movement", inferMovement(player));
        p.addProperty("stationary_s", round1(stationaryMs / 1000.0));

        JsonObject lookingAt = new JsonObject();
        HitResult hit = mc.hitResult;
        if (hit instanceof EntityHitResult ehr) {
            lookingAt.addProperty("type", "entity");
            lookingAt.addProperty("id", entityId(ehr.getEntity()));
            lookingAt.addProperty("distance", round1(player.distanceTo(ehr.getEntity())));
        } else if (hit instanceof BlockHitResult bhr && mc.level != null) {
            BlockState bs = mc.level.getBlockState(bhr.getBlockPos());
            lookingAt.addProperty("type", "block");
            lookingAt.addProperty("id", BuiltInRegistries.BLOCK.getKey(bs.getBlock()).toString());
            lookingAt.addProperty("distance", round1(player.position().distanceTo(bhr.getLocation())));
        } else {
            lookingAt.addProperty("type", "none");
        }
        p.add("looking_at", lookingAt);

        JsonArray effects = new JsonArray();
        for (var inst : player.getActiveEffects()) {
            effects.add(inst.getEffect().getRegisteredName());
        }
        p.add("status_effects", effects);
        return p;
    }

    private static JsonObject buildArmorJson(LocalPlayer player) {
        JsonObject armor = new JsonObject();
        armor.addProperty("points", player.getArmorValue());
        int equipped = 0;
        int enchanted = 0;
        Set<String> materials = new LinkedHashSet<>();
        JsonArray pieces = new JsonArray();

        for (EquipmentSlot slot : ARMOR_SLOTS) {
            ItemStack stack = player.getItemBySlot(slot);
            if (!stack.isEmpty()) {
                equipped++;
                if (stack.isEnchanted()) enchanted++;
                String id = itemId(stack);
                pieces.add(id);
                materials.add(extractArmorMaterial(id));
            }
        }
        String tier;
        if (equipped == 0) tier = "none";
        else if (materials.size() == 1) tier = materials.iterator().next();
        else tier = "mixed";

        armor.addProperty("tier", tier);
        armor.addProperty("equipped_count", equipped);
        armor.addProperty("enchanted_count", enchanted);
        armor.add("pieces", pieces);
        return armor;
    }

    private static String extractArmorMaterial(String itemId) {
        String p = itemId.contains(":") ? itemId.substring(itemId.indexOf(':') + 1) : itemId;
        if (p.startsWith("netherite_")) return "netherite";
        if (p.startsWith("diamond_")) return "diamond";
        if (p.startsWith("iron_")) return "iron";
        if (p.startsWith("golden_")) return "gold";
        if (p.startsWith("chainmail_")) return "chainmail";
        if (p.startsWith("leather_")) return "leather";
        if (p.startsWith("copper_")) return "copper";
        if (p.equals("elytra")) return "elytra";
        if (p.equals("turtle_helmet")) return "turtle";
        return "special";
    }

    private RadarScan scanRadar(LocalPlayer player, ClientLevel level, long nowActiveMs) {
        double radius = config.radarRadiusBlocks;
        AABB box = player.getBoundingBox().inflate(radius);
        List<Entity> nearby = level.getEntities(player, box, e -> e != player && e.isAlive());

        RadarScan scan = new RadarScan();
        Set<Integer> currentAliveIds = new HashSet<>();

        for (Entity e : nearby) {
            double dist = player.distanceTo(e);
            if (dist > radius) continue;

            if (e instanceof Player other) {
                scan.otherPlayers.add(new OtherPlayerEntry(
                    other.getName().getString(),
                    dist,
                    relativeBearing(player, other.position()),
                    itemId(other.getMainHandItem())
                ));
                continue;
            }

            if (!(e instanceof LivingEntity living)) continue;
            currentAliveIds.add(living.getId());
            String id = entityId(living);
            trackedLiving.put(living.getId(), id);

            String bearing = relativeBearing(player, living.position());
            boolean los = player.hasLineOfSight(living);

            boolean isHostile = (living instanceof Enemy)
                || living.getType().getCategory() == MobCategory.MONSTER;

            if (isHostile) {
                String state = "nearby";
                if (living instanceof Creeper creeper && (creeper.isIgnited() || creeper.getSwellDir() > 0)) {
                    state = "ignited";
                    if (dist <= 7.0) {
                        scan.ignitedCreeperClose = true;
                        scan.ignitedCreeperDist = dist;
                        scan.ignitedCreeperBearing = bearing;
                    }
                } else if (los && dist < 14.0) {
                    state = "engaging";
                }
                if (id.contains("warden") || id.contains("wither") || id.contains("ender_dragon")) {
                    scan.bossNearbyName = id;
                    state = "boss";
                }
                scan.threats.add(new ThreatEntry(id, dist, bearing, los, state));
            } else if (living.hasCustomName() || living instanceof TamableAnimal || living instanceof Villager) {
                String label = living.hasCustomName() && living.getCustomName() != null
                    ? living.getCustomName().getString() : "";
                scan.notable.add(new NotableEntry(id, label, dist, bearing));
            } else {
                scan.ambient.merge(id, 1, Integer::sum);
            }
        }

        var it = trackedLiving.entrySet().iterator();
        while (it.hasNext()) {
            var entry = it.next();
            int entityNumericId = entry.getKey();
            if (!currentAliveIds.contains(entityNumericId)) {
                Entity maybeDead = level.getEntity(entityNumericId);
                if (maybeDead instanceof LivingEntity deadLiving && !deadLiving.isAlive()) {
                    window.recordNearbyEntityDeath(entry.getValue(), nowActiveMs);
                }
                it.remove();
            }
        }

        scan.threats.sort(Comparator.comparingDouble(t -> t.distance));
        scan.notable.sort(Comparator.comparingDouble(n -> n.distance));
        scan.otherPlayers.sort(Comparator.comparingDouble(o -> o.distance));
        return scan;
    }

    private String inferActivity(LocalPlayer player, RadarScan radar) {
        if (window.isPlayerDied()) return "died";
        if (player.isSleeping()) return "resting";
        if (window.hadCombat() || (!radar.threats.isEmpty() && radar.threats.getFirst().distance < 10.0 && radar.threats.getFirst().lineOfSight)) {
            if (player.isSprinting() && player.getHealth() < 8.0f) return "fleeing";
            return "combat";
        }
        if ("villager_trade".equals(activeStationName)) return "trading";
        if (activeStationName != null || window.hadStationsUsed()) return "crafting_prep";
        int broken = window.totalBlocksBroken();
        int placed = window.totalBlocksPlaced();
        if (broken >= 3 && broken >= placed) return "mining";
        if (placed >= 3) return "building";
        if (window.getDistanceTraveled() >= 18.0) return "exploring";
        if (stationaryMs >= 10_000L) return "idle";
        return "exploring";
    }

    private double computeTension(LocalPlayer player, ClientLevel level, RadarScan radar) {
        double t = 0.05;
        if (player.getHealth() <= 6.0f) t += 0.45;
        else if (player.getHealth() <= 12.0f) t += 0.20;
        if (player.isOnFire()) t += 0.25;
        if (radar.ignitedCreeperClose) t += 0.50;
        if (radar.bossNearbyName != null) t += 0.45;
        for (ThreatEntry threat : radar.threats) {
            if (threat.distance < 6.0 && threat.lineOfSight) t += 0.30;
            else if (threat.distance < 14.0 && threat.lineOfSight) t += 0.14;
            else if (threat.distance < 12.0) t += 0.06;
        }
        if (window.getTotalDamageTaken() > 2.0f) t += 0.20;
        if (!level.canSeeSky(player.blockPosition()) && player.blockPosition().getY() < 30) t += 0.10;
        return Math.max(0.0, Math.min(1.0, t));
    }

    private String inferEnvironment(
        String dim, BlockPos pos, boolean canSeeSky, int blockLight, boolean underwater, ClientLevel level
    ) {
        if (dim.contains("the_nether")) return "nether";
        if (dim.contains("the_end")) return "the_end";
        if (underwater) return "underwater";
        if (!canSeeSky && pos.getY() < 0) return blockLight <= 4 ? "deep_dark_cave" : "deep_cave";
        if (!canSeeSky && pos.getY() < 56) return blockLight <= 4 ? "dark_cave" : "cave";
        if (pos.getY() > 130) return "high_altitude";
        long time = level.getOverworldClockTime() % 24000L;
        if (time >= 13000L && time < 23000L) return "surface_night";
        return "surface_day";
    }

    private String inferMovement(LocalPlayer player) {
        if (player.isSleeping()) return "sleeping";
        if (player.isFallFlying()) return "elytra_flying";
        if (player.isPassenger()) return "mounted";
        if (player.isSwimming()) return "swimming";
        if (player.getDeltaMovement().y < -0.65 && !player.onGround()) return "falling";
        if (player.isSprinting()) return "sprinting";
        if (player.isCrouching()) return "sneaking";
        if (stationaryMs >= 4000L) return "stationary";
        return "walking";
    }

    private static String relativeBearing(LocalPlayer player, Vec3 targetPos) {
        Vec3 look = player.getLookAngle();
        double lx = look.x;
        double lz = look.z;
        double lenL = Math.hypot(lx, lz);
        if (lenL < 1e-4) return "ahead";
        lx /= lenL;
        lz /= lenL;

        double dx = targetPos.x - player.getX();
        double dz = targetPos.z - player.getZ();
        double lenD = Math.hypot(dx, dz);
        if (lenD < 1e-4) return "right_here";
        dx /= lenD;
        dz /= lenD;

        double dot = lx * dx + lz * dz;
        double cross = lx * dz - lz * dx;
        double angleDeg = Math.toDegrees(Math.atan2(cross, dot));

        if (angleDeg >= -30 && angleDeg <= 30) return "ahead";
        if (angleDeg > 30 && angleDeg <= 75) return "ahead_right";
        if (angleDeg > 75 && angleDeg <= 115) return "right";
        if (angleDeg > 115 && angleDeg <= 155) return "behind_right";
        if (angleDeg < -30 && angleDeg >= -75) return "ahead_left";
        if (angleDeg < -75 && angleDeg >= -115) return "left";
        if (angleDeg < -115 && angleDeg >= -155) return "behind_left";
        return "behind";
    }

    private static Map<String, Integer> snapshotInventory(LocalPlayer player) {
        Map<String, Integer> counts = new HashMap<>();
        var inv = player.getInventory();
        for (int i = 0; i < inv.getContainerSize(); i++) {
            ItemStack stack = inv.getItem(i);
            if (!stack.isEmpty()) {
                counts.merge(itemId(stack), stack.getCount(), Integer::sum);
            }
        }
        return counts;
    }

    private void diffInventory(
        Map<String, Integer> prev, Map<String, Integer> curr, List<String> gained, List<String> lost, long nowActiveMs
    ) {
        Set<String> allKeys = new HashSet<>(prev.keySet());
        allKeys.addAll(curr.keySet());
        for (String key : allKeys) {
            int delta = curr.getOrDefault(key, 0) - prev.getOrDefault(key, 0);
            if (delta == 0) continue;
            window.recordItemDelta(key, delta, nowActiveMs);
            String label = Math.abs(delta) + "x " + key.substring(key.indexOf(':') + 1);
            (delta > 0 ? gained : lost).add(label);
        }
    }

    private static String currentBiomeId(ClientLevel level, BlockPos pos) {
        return level.getBiome(pos).unwrapKey()
            .map(k -> k.identifier().toString())
            .orElse("minecraft:unknown");
    }

    private static String entityId(Entity entity) {
        return BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()).toString();
    }

    private static String itemId(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return "minecraft:air";
        return BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
    }

    private static String classifyTimeOfDay(long t) {
        if (t < 1500) return "dawn";
        if (t < 11500) return "day";
        if (t < 13500) return "dusk";
        if (t < 22500) return "night";
        return "late_night";
    }

    private static double round1(double v) { return Math.round(v * 10.0) / 10.0; }
    private static double round2(double v) { return Math.round(v * 100.0) / 100.0; }

    private record ThreatEntry(String id, double distance, String bearing, boolean lineOfSight, String state) {}
    private record NotableEntry(String id, String name, double distance, String bearing) {}
    private record OtherPlayerEntry(String name, double distance, String bearing, String mainHand) {}

    private static final class RadarScan {
        final List<ThreatEntry> threats = new ArrayList<>();
        final List<NotableEntry> notable = new ArrayList<>();
        final List<OtherPlayerEntry> otherPlayers = new ArrayList<>();
        final Map<String, Integer> ambient = new HashMap<>();
        boolean ignitedCreeperClose = false;
        double ignitedCreeperDist = 0.0;
        String ignitedCreeperBearing = "ahead";
        String bossNearbyName = null;

        JsonObject toJson() {
            JsonObject obj = new JsonObject();

            JsonArray tArr = new JsonArray();
            int tLimit = Math.min(6, threats.size());
            for (int i = 0; i < tLimit; i++) {
                ThreatEntry t = threats.get(i);
                JsonObject o = new JsonObject();
                o.addProperty("id", t.id);
                o.addProperty("distance", round1(t.distance));
                o.addProperty("bearing", t.bearing);
                o.addProperty("line_of_sight", t.lineOfSight);
                o.addProperty("state", t.state);
                tArr.add(o);
            }
            obj.add("threats", tArr);

            JsonArray nArr = new JsonArray();
            int nLimit = Math.min(4, notable.size());
            for (int i = 0; i < nLimit; i++) {
                NotableEntry n = notable.get(i);
                JsonObject o = new JsonObject();
                o.addProperty("id", n.id);
                if (!n.name.isEmpty()) o.addProperty("name", n.name);
                o.addProperty("distance", round1(n.distance));
                o.addProperty("bearing", n.bearing);
                nArr.add(o);
            }
            obj.add("notable", nArr);

            JsonObject amb = new JsonObject();
            ambient.entrySet().stream()
                .sorted(Map.Entry.<String, Integer>comparingByValue().reversed())
                .limit(5)
                .forEach(e -> amb.addProperty(e.getKey(), e.getValue()));
            obj.add("ambient", amb);
            return obj;
        }

        JsonArray otherPlayersJson() {
            JsonArray arr = new JsonArray();
            int limit = Math.min(5, otherPlayers.size());
            for (int i = 0; i < limit; i++) {
                OtherPlayerEntry op = otherPlayers.get(i);
                JsonObject o = new JsonObject();
                o.addProperty("name", op.name);
                o.addProperty("distance", round1(op.distance));
                o.addProperty("bearing", op.bearing);
                o.addProperty("main_hand", op.mainHand);
                arr.add(o);
            }
            return arr;
        }
    }
}
