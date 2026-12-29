from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from .schemas import SnapshotPayload


def _short(identifier: str) -> str:
    return identifier.split(":", 1)[-1].replace("_", " ")


@dataclass(slots=True)
class TimelineEntry:
    minute: int
    summary: str
    tag: str
    past_session: bool = False


class NarrativeMemory:
    """
    3-layer continuity memory that gives the narrator real story linearity across a session:
      1. recent_lines: literal last N spoken lines (smooth transitions + anti-repetition)
      2. timeline: chronological session milestones (max 18 beats with active-game timestamp)
      3. open_threads: ongoing narrative arcs opened & resolved automatically as the world changes
    """

    def __init__(self, max_recent_lines: int = 5, max_timeline: int = 18):
        self.recent_lines: deque[str] = deque(maxlen=max_recent_lines)
        self.timeline: deque[TimelineEntry] = deque(maxlen=max_timeline)
        self.open_threads: dict[str, str] = {}
        self._last_timeline_tag: str = ""
        self._thread_ttl: dict[str, int] = {}
        self.resumed: bool = False  # True until the first line after reopening a known world

    def clear(self) -> None:
        self.recent_lines.clear()
        self.timeline.clear()
        self.open_threads.clear()
        self._last_timeline_tag = ""
        self._thread_ttl.clear()
        self.resumed = False

    @staticmethod
    def path_for_world(memory_dir: Path, world_id: str) -> Path:
        # Hashed: world names and server addresses are arbitrary text and may be private
        return memory_dir / f"{hashlib.sha256(world_id.encode('utf-8')).hexdigest()[:20]}.json"

    def save(self, path: Path) -> None:
        data = {
            "recent_lines": list(self.recent_lines),
            "timeline": [{"minute": t.minute, "summary": t.summary, "tag": t.tag} for t in self.timeline],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def load(self, path: Path) -> bool:
        """Restores a previous session of the same world. Returns True if there was anything to restore."""
        if not path.exists():
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            lines = [str(line) for line in data["recent_lines"]]
            beats = [
                TimelineEntry(int(t["minute"]), str(t["summary"]), str(t["tag"]), past_session=True)
                for t in data["timeline"]
            ]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Ignoring unreadable narrative memory {}: {}", path.name, exc)
            return False
        self.clear()
        self.recent_lines.extend(lines)
        self.timeline.extend(beats)
        self.resumed = bool(lines or beats)
        return self.resumed

    def remember_line(self, narration: str) -> None:
        clean = narration.strip()
        if clean:
            self.recent_lines.append(clean)
            self.resumed = False

    def observe_snapshot(self, s: SnapshotPayload) -> None:
        minute = max(0, s.sync.captured_active_ms // 60_000)

        # Decrement temporary thread TTLs
        for key in list(self._thread_ttl.keys()):
            self._thread_ttl[key] -= 1
            if self._thread_ttl[key] <= 0:
                self._thread_ttl.pop(key, None)
                self.open_threads.pop(key, None)

        # 1. Extract notable milestones into the session timeline
        for m in s.key_moments:
            if m.salience < 64:
                continue
            tag = f"{m.event}:{m.detail}"
            if tag == self._last_timeline_tag:
                continue
            label = self._format_milestone(m.event, m.detail, s)
            if label:
                self.timeline.append(TimelineEntry(minute=minute, summary=label, tag=tag))
                self._last_timeline_tag = tag
                break  # At most 1-2 anchor milestones per snapshot to keep timeline crisp

        # 2. Update open narrative threads (arcs that span multiple minutes)
        hp = s.player.health.current
        if hp <= 0.0 or any(m.event == "player_death" for m in s.key_moments):
            self.open_threads["post_death"] = "acabou de morrer recentemente e pode estar tentando recuperar seus itens"
            self._thread_ttl["post_death"] = 3

        if 0.0 < hp <= 8.0 and s.scene.tension >= 0.35:
            self.open_threads["low_hp"] = f"está ferido ({hp/2:.1f} corações) em situação de risco"
        elif hp >= 15.0:
            self.open_threads.pop("low_hp", None)

        if s.scene.environment in ("cave", "dark_cave", "deep_cave", "deep_dark_cave"):
            self.open_threads["underground"] = f"em expedição subterrânea ({_short(s.scene.biome)}, Y={s.scene.y_level})"
        elif s.scene.environment == "nether":
            self.open_threads["underground"] = "explorando o Nether"
        elif s.scene.can_see_sky and s.scene.y_level >= 55:
            self.open_threads.pop("underground", None)

        home = s.scene.home
        if home.has_home:
            if home.near_home:
                self.open_threads.pop("away_at_night", None)
                if home.relation == "at_home" and "underground" not in self.open_threads:
                    self.open_threads["at_home"] = "na segurança da própria base"
                    self._thread_ttl["at_home"] = 2
            else:
                self.open_threads.pop("at_home", None)
                if s.scene.time_of_day in ("night", "late_night"):
                    self.open_threads["away_at_night"] = (
                        f"longe da base ({home.distance_blocks} blocos) durante a noite"
                    )
                else:
                    self.open_threads.pop("away_at_night", None)

        for m in s.key_moments:
            if m.event == "advancement_unlocked":
                self.open_threads["recent_advancement"] = f"acabou de desbloquear a conquista: {m.detail}"
                self._thread_ttl["recent_advancement"] = 2

    def _format_milestone(self, event: str, detail: str, s: SnapshotPayload) -> str:
        match event:
            case "player_death":
                return f"Morreu ({detail}) em {_short(s.scene.biome)}"
            case "advancement_unlocked":
                return f"Conquista: {detail}"
            case "dimension_changed":
                return f"Mudou de dimensão ({detail})"
            case "boss_spotted":
                return f"Avistou chefe: {_short(detail)}"
            case "creeper_ignited_close":
                return f"Susto com creeper ({detail})"
            case "health_critical":
                return f"Ficou por um fio ({detail})"
            case "rare_ore_mined":
                return f"Minerou {detail}"
            case "valuable_item_gained":
                return f"Conseguiu {detail}"
            case "structure_discovered":
                return f"Encontrou estrutura: {detail}"
            case "villager_traded":
                return f"Trocou com villager ({detail})"
            case "slept_in_bed":
                return "Dormiu na cama (base registrada)"
            case "mob_defeated":
                return f"Derrotou {detail}"
            case "item_crafted":
                return f"Fabricou {detail}"
            case "fish_caught":
                return f"Pescou {detail}"
            case "game_death_event":
                return detail
            case _:
                return f"{event.replace('_', ' ')}: {detail}" if detail else ""

    def render_for_prompt(self) -> str:
        sections: list[str] = []

        if self.resumed:
            sections.append(
                "RETORNO: o jogador acabou de voltar a este mundo depois de um tempo fora do jogo. "
                "Receba-o de volta, retomando algo da jornada anterior."
            )

        if self.timeline:
            # Show up to last 10 milestones chronologically
            recent_beats = list(self.timeline)[-10:]
            beats_str = "\n".join(f"- [{'sessão anterior' if b.past_session else f'{b.minute:02d}m'}] {b.summary}" for b in recent_beats)
            sections.append(f"LINHA DO TEMPO DA JORNADA (mantenha continuidade):\n{beats_str}")

        if self.open_threads:
            threads_str = "\n".join(f"- {desc}" for desc in list(self.open_threads.values())[:4])
            sections.append(f"ARCOS EM ABERTO AGORA:\n{threads_str}")

        if self.recent_lines:
            lines_str = "\n".join(f"- {line}" for line in self.recent_lines)
            sections.append(f"ÚLTIMAS FALAS (continue o ritmo sem repetir palavras/ideias):\n{lines_str}")
        else:
            sections.append("ÚLTIMAS FALAS:\n(abertura da sessão — apresente o momento inicial)")

        return "\n\n".join(sections)
