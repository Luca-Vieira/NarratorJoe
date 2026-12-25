from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class GameLifecycleState(str, Enum):
    IN_MENU = "IN_MENU"
    LOADING = "LOADING"
    ACTIVE = "ACTIVE"
    PAUSED_ESC = "PAUSED_ESC"
    PAUSED_USER = "PAUSED_USER"


class SyncMeta(BaseModel):
    seq: int = 0
    captured_active_ms: int = 0
    captured_wall_ms: int = 0
    window_duration_ms: int = 0
    trigger: str = "lookahead_ready"
    priority: Literal["NORMAL", "URGENT"] = "NORMAL"
    max_ttl_ms: int = 12000


class HomeContext(BaseModel):
    has_home: bool = False
    near_home: bool = False
    distance_blocks: int = -1
    relation: str = "unknown"


class SceneContext(BaseModel):
    activity: str = "exploring"
    tension: float = Field(default=0.1, ge=0.0, le=1.0)
    environment: str = "surface_day"
    biome: str = "minecraft:plains"
    dimension: str = "minecraft:overworld"
    time_of_day: str = "day"
    weather: str = "clear"
    light_level: int = 15
    can_see_sky: bool = True
    y_level: int = 64
    home: HomeContext = Field(default_factory=HomeContext)
    nearby_pois: list[str] = Field(default_factory=list)


class VitalDelta(BaseModel):
    current: float = 20.0
    max: float = 20.0
    delta: float = 0.0


class FoodDelta(BaseModel):
    current: int = 20
    delta: int = 0


class LookingAt(BaseModel):
    type: str = "none"
    id: str = ""
    distance: float = 0.0


class ArmorSummary(BaseModel):
    points: int = 0
    tier: str = "none"
    equipped_count: int = 0
    enchanted_count: int = 0
    pieces: list[str] = Field(default_factory=list)


class PlayerContext(BaseModel):
    name: str = "Player"
    health: VitalDelta = Field(default_factory=VitalDelta)
    food: FoodDelta = Field(default_factory=FoodDelta)
    armor: ArmorSummary = Field(default_factory=ArmorSummary)
    on_fire: bool = False
    underwater: bool = False
    sleeping: bool = False
    air_pct: int = 100
    main_hand: str = "minecraft:air"
    off_hand: str = "minecraft:air"
    movement: str = "walking"
    stationary_s: float = 0.0
    looking_at: LookingAt = Field(default_factory=LookingAt)
    status_effects: list[str] = Field(default_factory=list)


class ThreatInfo(BaseModel):
    id: str
    distance: float
    bearing: str = "ahead"
    line_of_sight: bool = False
    state: str = "nearby"


class NotableEntity(BaseModel):
    id: str
    name: str = ""
    distance: float = 0.0
    bearing: str = "ahead"


class RadarContext(BaseModel):
    threats: list[ThreatInfo] = Field(default_factory=list)
    notable: list[NotableEntity] = Field(default_factory=list)
    ambient: dict[str, int] = Field(default_factory=dict)


class OtherPlayerInfo(BaseModel):
    name: str
    distance: float = 0.0
    bearing: str = "ahead"
    main_hand: str = "minecraft:air"


class KeyMoment(BaseModel):
    salience: int = 50
    age_ms: int = 0
    event: str
    detail: str = ""


class SnapshotPayload(BaseModel):
    """Structured Semantic JSON v2 produced by the Fabric mod."""

    schema_version: int = 2
    sync: SyncMeta = Field(default_factory=SyncMeta)
    scene: SceneContext = Field(default_factory=SceneContext)
    player: PlayerContext = Field(default_factory=PlayerContext)
    radar: RadarContext = Field(default_factory=RadarContext)
    other_players: list[OtherPlayerInfo] = Field(default_factory=list)
    episodes: list[dict[str, Any]] = Field(default_factory=list)
    key_moments: list[KeyMoment] = Field(default_factory=list)


class LivePulsePayload(BaseModel):
    game_active_ms: int = 0
    health: float = 20.0
    food: int = 20
    alive: bool = True
    dimension: str = "minecraft:overworld"
    biome: str = "minecraft:plains"
    threat_count: int = 0
    nearest_threat: str = ""
    nearest_threat_dist: float = -1.0
    tension: float = 0.0
    has_activity: bool = False
    window_age_ms: int = 0


class WireEnvelope(BaseModel):
    protocol_version: int = 2
    type: str
    session_id: str = ""
    game_active_ms: int = 0
    wall_ms: int = 0
    payload: dict[str, Any] = Field(default_factory=dict)
