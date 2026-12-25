from narrator_bridge.config import RuntimeConfig
from narrator_bridge.prompt import PromptBuilder
from narrator_bridge.schemas import SnapshotPayload


def test_prompt_uses_present_tense_for_low_latency_urgent_and_past_for_high_latency():
    builder = PromptBuilder()
    snap = SnapshotPayload()
    snap.sync.priority = "URGENT"
    snap.sync.trigger = "urgent_creeper_ignited"

    cfg = RuntimeConfig(tone="ironic", language="pt-br")
    sys_fast, _ = builder.build(snap, cfg, expected_delay_s=0.9)
    assert "PRESENTE imediato" in sys_fast

    sys_slow, _ = builder.build(snap, cfg, expected_delay_s=3.4)
    assert "PASSADO RECENTE" in sys_slow


def test_prompt_supports_custom_tone_and_memory():
    builder = PromptBuilder()
    builder.remember("A picareta ecoou na caverna vazia.")
    cfg = RuntimeConfig(tone="custom", custom_tone="Fale como um pirata sarcástico.")
    sys_prompt, user_prompt = builder.build(SnapshotPayload(), cfg, expected_delay_s=1.2)
    assert "pirata sarcástico" in sys_prompt
    assert "A picareta ecoou na caverna vazia." in user_prompt
