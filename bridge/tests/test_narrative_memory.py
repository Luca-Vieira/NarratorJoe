from narrator_bridge.config import RuntimeConfig
from narrator_bridge.memory import NarrativeMemory
from narrator_bridge.prompt import PromptBuilder
from narrator_bridge.schemas import ArmorSummary, HomeContext, KeyMoment, SnapshotPayload


def test_narrative_memory_builds_timeline_and_resolves_open_threads():
    mem = NarrativeMemory()

    # Minute 2: underground mining diamonds with low health
    s1 = SnapshotPayload()
    s1.sync.captured_active_ms = 120_000
    s1.scene.environment = "deep_dark_cave"
    s1.scene.biome = "minecraft:dripstone_caves"
    s1.scene.y_level = -36
    s1.scene.can_see_sky = False
    s1.scene.tension = 0.7
    s1.player.health.current = 6.0
    s1.key_moments = [KeyMoment(salience=78, age_ms=500, event="rare_ore_mined", detail="4x diamond_ore")]

    mem.observe_snapshot(s1)
    assert len(mem.timeline) == 1
    assert "4x diamond_ore" in mem.timeline[0].summary
    assert "low_hp" in mem.open_threads
    assert "underground" in mem.open_threads

    # Minute 6: returned home, healed, unlocked advancement
    s2 = SnapshotPayload()
    s2.sync.captured_active_ms = 360_000
    s2.scene.environment = "surface_day"
    s2.scene.can_see_sky = True
    s2.scene.y_level = 68
    s2.scene.home = HomeContext(has_home=True, near_home=True, distance_blocks=4, relation="at_home")
    s2.player.health.current = 20.0
    s2.key_moments = [
        KeyMoment(salience=88, age_ms=200, event="advancement_unlocked", detail="Luca reached [Diamonds!]")
    ]

    mem.observe_snapshot(s2)
    mem.remember_line("De volta à base com os diamantes intactos.")

    assert "low_hp" not in mem.open_threads
    assert "underground" not in mem.open_threads
    assert "at_home" in mem.open_threads
    assert "recent_advancement" in mem.open_threads

    rendered = mem.render_for_prompt()
    assert "LINHA DO TEMPO DA JORNADA" in rendered
    assert "[02m]" in rendered and "[06m]" in rendered
    assert "ARCOS EM ABERTO" in rendered
    assert "De volta à base" in rendered


def test_prompt_includes_armor_home_and_pois():
    builder = PromptBuilder()
    snap = SnapshotPayload()
    snap.player.armor = ArmorSummary(points=15, tier="iron", equipped_count=4, enchanted_count=2)
    snap.scene.home = HomeContext(has_home=True, near_home=False, distance_blocks=140, relation="returning_home")
    snap.scene.nearby_pois = ["village", "player_base"]

    builder.observe_snapshot(snap)
    _, user_prompt = builder.build(snap, RuntimeConfig(), expected_delay_s=1.0)
    assert '"armadura"' in user_prompt
    assert '"returning_home"' in user_prompt
    assert '"village"' in user_prompt
