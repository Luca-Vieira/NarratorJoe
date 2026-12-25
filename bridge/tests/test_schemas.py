from narrator_bridge.schemas import LivePulsePayload, SnapshotPayload, WireEnvelope


def test_snapshot_payload_validates_structured_v2_json():
    raw = {
        "schema_version": 2,
        "sync": {
            "seq": 7,
            "captured_active_ms": 42000,
            "captured_wall_ms": 1798197400000,
            "window_duration_ms": 12000,
            "trigger": "urgent_creeper_ignited",
            "priority": "URGENT",
            "max_ttl_ms": 4500,
        },
        "scene": {
            "activity": "combat",
            "tension": 0.9,
            "environment": "deep_dark_cave",
            "biome": "minecraft:dripstone_caves",
            "dimension": "minecraft:overworld",
            "time_of_day": "night",
            "weather": "clear",
            "light_level": 2,
            "can_see_sky": False,
            "y_level": -32,
        },
        "player": {
            "name": "Luca",
            "health": {"current": 6.0, "max": 20.0, "delta": -8.0},
            "food": {"current": 10, "delta": -2},
            "main_hand": "minecraft:iron_pickaxe",
            "off_hand": "minecraft:torch",
            "movement": "sprinting",
            "looking_at": {"type": "entity", "id": "minecraft:creeper", "distance": 3.8},
        },
        "radar": {
            "threats": [
                {
                    "id": "minecraft:creeper",
                    "distance": 3.8,
                    "bearing": "ahead",
                    "line_of_sight": True,
                    "state": "ignited",
                }
            ],
            "notable": [],
            "ambient": {"minecraft:bat": 2},
        },
        "other_players": [
            {"name": "Alex", "distance": 12.4, "bearing": "behind_left", "main_hand": "minecraft:diamond_sword"}
        ],
        "episodes": [{"type": "mining", "total_blocks": 5, "primary": "minecraft:deepslate_diamond_ore"}],
        "key_moments": [
            {"salience": 96, "age_ms": 200, "event": "creeper_ignited_close", "detail": "3.8m ahead"}
        ],
    }

    snap = SnapshotPayload.model_validate(raw)
    assert snap.schema_version == 2
    assert snap.sync.priority == "URGENT"
    assert snap.radar.threats[0].state == "ignited"
    assert snap.other_players[0].name == "Alex"
    assert snap.key_moments[0].salience == 96


def test_wire_envelope_and_live_pulse():
    env = WireEnvelope.model_validate(
        {
            "protocol_version": 2,
            "type": "LIVE_PULSE",
            "session_id": "sess-1",
            "game_active_ms": 15000,
            "wall_ms": 1798197400000,
            "payload": {"game_active_ms": 15000, "health": 18.0, "threat_count": 1, "alive": True},
        }
    )
    pulse = LivePulsePayload.model_validate(env.payload)
    assert env.type == "LIVE_PULSE"
    assert pulse.health == 18.0
    assert pulse.threat_count == 1
