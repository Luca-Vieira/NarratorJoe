from __future__ import annotations

import json

from .config import RuntimeConfig
from .memory import NarrativeMemory
from .schemas import SnapshotPayload

TONE_PRESETS: dict[str, str] = {
    "chronicle": (
        "Você é um narrador literário envolvente, estilo crônica de aventura (como Bastion). "
        "Fale com ritmo fluido, imagens vivas e senso de drama sutil, sem exagerar em adjetivos vazios."
    ),
    "ironic": (
        "Você é um narrador observador, afiado e levemente irônico (estilo The Stanley Parable). "
        "Comente as decisões questionáveis e os sustos do jogador com humor seco e timing impecável."
    ),
    "epic": (
        "Você é o bardo de uma saga épica grandiosa. Trate cada batalha, caverna escura e minério "
        "raro como um capítulo lendário, mas sempre curto e impactante."
    ),
    "documentary": (
        "Você narra como um documentário de natureza (estilo David Attenborough), observando o "
        "jogador como uma criatura fascinante em seu habitat pixelado, com calma e curiosidade."
    ),
    "tense": (
        "Você é um narrador de suspense e sobrevivência. Foco em perigo iminente, sombrio, "
        "respiração presa e frases curtas de alto impacto."
    ),
    "chill": (
        "Você é um companheiro tranquilo e bem-humorado assistindo à jogatina do sofá. "
        "Conversa leve, natural, acolhedora e descontraída."
    ),
}


def _short(identifier: str) -> str:
    return identifier.split(":", 1)[-1].replace("_", " ")


class PromptBuilder:
    """Builds compact, latency-aware prompts with 3-layer narrative continuity."""

    def __init__(self, max_memory: int = 5):
        self.narrative_memory = NarrativeMemory(max_recent_lines=max_memory, max_timeline=18)

    @property
    def memory(self):
        return self.narrative_memory.recent_lines

    def clear_memory(self) -> None:
        self.narrative_memory.clear()

    def observe_snapshot(self, snapshot: SnapshotPayload) -> None:
        self.narrative_memory.observe_snapshot(snapshot)

    def remember(self, narration: str) -> None:
        self.narrative_memory.remember_line(narration)

    def build(
        self,
        snapshot: SnapshotPayload,
        config: RuntimeConfig,
        expected_delay_s: float,
    ) -> tuple[str, str]:
        tone_desc = (
            config.custom_tone.strip()
            if config.tone == "custom" and config.custom_tone.strip()
            else TONE_PRESETS.get(config.tone, TONE_PRESETS["chronicle"])
        )

        is_urgent = snapshot.sync.priority == "URGENT"
        max_sentences = 1 if is_urgent else 2
        target_words = 18 if is_urgent else 34

        if is_urgent and expected_delay_s < 1.8:
            tense_rule = (
                f"Latência muito baixa (~{expected_delay_s:.1f}s): reaja no PRESENTE imediato, "
                "curto e urgente, como quem avisa ao vivo."
            )
        elif expected_delay_s < 2.2:
            tense_rule = (
                f"Latência baixa (~{expected_delay_s:.1f}s): pode narrar no presente contínuo "
                "ou passado bem imediato."
            )
        else:
            tense_rule = (
                f"Latência estimada de ~{expected_delay_s:.1f}s: narre no PASSADO RECENTE / crônica "
                "(ex.: 'Por pouco não...', 'Enquanto avançava...'), evitando avisos instantâneos que "
                "já podem ter acontecido."
            )

        lang_label = "Português do Brasil (PT-BR)" if config.language.lower().startswith("pt") else config.language

        system_prompt = (
            f"{tone_desc}\n\n"
            "REGRAS OBRIGATÓRIAS:\n"
            f"- Idioma: escreva EXCLUSIVAMENTE em {lang_label}.\n"
            f"- Tamanho: no máximo {max_sentences} frase(s) curta(s) (cerca de {target_words} palavras no máximo). "
            "O texto será lido em voz alta por TTS.\n"
            f"- Tempo verbal & sincronia: {tense_rule}\n"
            "- Linearidade: conecte naturalmente a cena atual com a linha do tempo da jornada e os arcos em aberto, "
            "sem repetir o que já foi dito nas últimas falas.\n"
            "- NUNCA use markdown, asteriscos, emojis, aspas de roteiro, listas ou nomes técnicos com 'minecraft:'.\n"
            "- NUNCA cite números brutos de JSON (como 'tension 0.88' ou 'age_ms 300'); traduza em narrativa natural.\n"
            "- Se houver ameaça atrás/ao lado do jogador (bearing), conquista recém-desbloqueada ou retorno para casa, "
            "destaque isso de forma viva.\n"
        )

        compact_context = self._compact_snapshot(snapshot)
        memory_block = self.narrative_memory.render_for_prompt()

        user_prompt = (
            f"{memory_block}\n\n"
            f"CENA ATUAL DO JOGO (JSON estruturado):\n{json.dumps(compact_context, ensure_ascii=False)}\n\n"
            "Gere apenas a fala do narrador agora:"
        )
        return system_prompt, user_prompt

    def _compact_snapshot(self, s: SnapshotPayload) -> dict:
        threats = [
            {
                "mob": _short(t.id),
                "dist_m": t.distance,
                "dir": t.bearing,
                "visivel": t.line_of_sight,
                "estado": t.state,
            }
            for t in s.radar.threats[:4]
        ]

        notable = [
            {
                "tipo": _short(n.id),
                "nome": n.name or None,
                "dist_m": n.distance,
                "dir": n.bearing,
            }
            for n in s.radar.notable[:3]
        ]

        moments = [
            {
                "evento": m.event,
                "detalhe": m.detail,
                "ha_seg": round(m.age_ms / 1000.0, 1),
            }
            for m in s.key_moments[:4]
        ]

        scene_dict: dict = {
            "atividade": s.scene.activity,
            "tensao": s.scene.tension,
            "ambiente": s.scene.environment,
            "bioma": _short(s.scene.biome),
            "dimensao": _short(s.scene.dimension),
            "periodo": s.scene.time_of_day,
            "clima": s.scene.weather,
            "altura_y": s.scene.y_level,
        }
        if s.scene.home.has_home:
            scene_dict["base"] = {
                "perto": s.scene.home.near_home,
                "dist_blocos": s.scene.home.distance_blocks,
                "relacao": s.scene.home.relation,
            }
        if s.scene.nearby_pois:
            scene_dict["pontos_interesse"] = s.scene.nearby_pois

        player_dict: dict = {
            "nome": s.player.name,
            "coracoes": round(s.player.health.current / 2.0, 1),
            "delta_coracoes": round(s.player.health.delta / 2.0, 1),
            "fome": s.player.food.current,
            "mao": _short(s.player.main_hand),
            "movimento": s.player.movement,
        }
        if s.player.armor.equipped_count > 0:
            player_dict["armadura"] = {
                "tipo": s.player.armor.tier,
                "pecas": s.player.armor.equipped_count,
                "encantadas": s.player.armor.enchanted_count,
                "defesa": s.player.armor.points,
            }
        if s.player.on_fire:
            player_dict["em_chamas"] = True
        if s.player.sleeping:
            player_dict["dormindo"] = True
        if s.player.looking_at.type != "none" and s.player.looking_at.id:
            player_dict["olhando_para"] = f"{_short(s.player.looking_at.id)} ({s.player.looking_at.distance}m)"

        data: dict = {
            "motivo": s.sync.trigger,
            "prioridade": s.sync.priority,
            "janela_s": round(s.sync.window_duration_ms / 1000.0, 1),
            "cena": scene_dict,
            "jogador": player_dict,
        }
        if threats:
            data["ameacas"] = threats
        if notable:
            data["notaveis"] = notable
        if s.other_players:
            data["outros_jogadores"] = [
                {"nome": op.name, "dist_m": op.distance, "dir": op.bearing}
                for op in s.other_players[:3]
            ]
        if s.episodes:
            data["episodios"] = s.episodes
        if moments:
            data["momentos_chave"] = moments
        return data
