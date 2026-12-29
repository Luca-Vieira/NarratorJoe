import random

from narrator_bridge.config import RuntimeConfig
from narrator_bridge.prompt import PromptBuilder
from narrator_bridge.schemas import KeyMoment, SnapshotPayload


def test_prompt_uses_present_tense_for_low_latency_urgent_and_past_for_high_latency():
    builder = PromptBuilder(rng=random.Random(1))
    snap = SnapshotPayload()
    snap.sync.priority = "URGENT"
    snap.sync.trigger = "urgent_creeper_ignited"

    cfg = RuntimeConfig(tone="ironic", language="pt-br")
    sys_fast, _ = builder.build(snap, cfg, expected_delay_s=0.9)
    assert "PRESENTE imediato" in sys_fast
    assert builder.last_beat.style == "quick"

    sys_slow, _ = builder.build(snap, cfg, expected_delay_s=3.4)
    assert "PASSADO RECENTE" in sys_slow


def test_prompt_supports_custom_tone_and_memory():
    builder = PromptBuilder(rng=random.Random(2))
    builder.remember("A picareta ecoou na caverna vazia.")
    cfg = RuntimeConfig(tone="custom", custom_tone="Fale como um pirata sarcástico.")
    sys_prompt, user_prompt = builder.build(SnapshotPayload(), cfg, expected_delay_s=1.2)
    assert "pirata sarcástico" in sys_prompt
    assert "A picareta ecoou na caverna vazia." in user_prompt


def test_dynamic_beat_variation_produces_all_styles_and_never_repeats_extended():
    builder = PromptBuilder(rng=random.Random(42))
    calm = SnapshotPayload()
    calm.scene.tension = 0.1
    cfg = RuntimeConfig()

    styles = []
    for _ in range(40):
        builder.build(calm, cfg, expected_delay_s=1.2)
        styles.append(builder.last_beat.style)

    assert set(styles) == {"quick", "standard", "extended"}
    # Never two extended monologues back-to-back
    for a, b in zip(styles, styles[1:]):
        assert not (a == "extended" and b == "extended")


def test_chat_mention_adds_direct_reply_instruction():
    builder = PromptBuilder(rng=random.Random(3))
    snap = SnapshotPayload()
    snap.sync.priority = "URGENT"
    snap.sync.trigger = "urgent_chat_mention"
    snap.episodes = [{"type": "chat", "messages": [{"sender": "Luca", "text": "E ai Joe, acha que eu entro nessa caverna?"}]}]
    snap.key_moments = [KeyMoment(salience=90, age_ms=100, event="chat_addressed_narrator", detail="Luca: E ai Joe")]

    sys_prompt, _ = builder.build(snap, RuntimeConfig(), expected_delay_s=1.0)
    assert "INTERAÇÃO NO CHAT" in sys_prompt
    assert "usando 'você'" in sys_prompt
    assert builder.last_beat.style in ("quick", "standard")


def test_teacher_guides_the_player_and_other_tones_do_not():
    builder = PromptBuilder(rng=random.Random(3))
    teacher, _ = builder.build(SnapshotPayload(), RuntimeConfig(tone="teacher"), expected_delay_s=1.2)
    ironic, _ = builder.build(SnapshotPayload(), RuntimeConfig(tone="ironic"), expected_delay_s=1.2)

    assert "professor de Minecraft" in teacher
    assert "MODO GUIA" in teacher
    assert "NÃO vê o inventário inteiro" in teacher
    assert "MODO GUIA" not in ironic
