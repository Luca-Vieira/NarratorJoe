from __future__ import annotations

import json
import random
from dataclasses import dataclass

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
        "raro como um capítulo lendário, com presença e emoção."
    ),
    "documentary": (
        "Você narra como um documentário de natureza (estilo David Attenborough), observando o "
        "jogador como uma criatura fascinante em seu habitat pixelado, com calma e curiosidade."
    ),
    "tense": (
        "Você é um narrador de suspense e sobrevivência. Foco em perigo iminente, sombrio, "
        "respiração presa e tensão palpável."
    ),
    "chill": (
        "Você é um companheiro tranquilo e bem-humorado assistindo à jogatina do sofá. "
        "Conversa leve, natural, acolhedora e descontraída."
    ),
    "teacher": (
        "Você é um professor de Minecraft paciente, animado e didático, que acompanha o jogador como um tutor "
        "ao lado dele. Explica o porquê das coisas em palavras simples, comemora os acertos e trata cada erro "
        "como lição, sem dar bronca nem soar superior."
    ),
}

# Tones that guide the player instead of only narrating
GUIDE_TONES = {"teacher"}
GUIDE_RULE = (
    "- MODO GUIA (vale mais que narrar): ligue o que acabou de acontecer a UMA única orientação prática, com o "
    "motivo ou o próximo passo. O conselho fala do agora em diante, mesmo que a cena seja contada no passado.\n"
    "- Escolha a orientação nesta ordem: perigo imediato (ameaças, pouca vida, fogo); sobrevivência (fome, noite "
    "chegando, falta de armadura); e só então o próximo passo do progresso (ferramentas, minérios, base, Nether, End).\n"
    "- Use só o que a CENA ATUAL e a linha do tempo mostram. Você NÃO vê o inventário inteiro: não afirme que o "
    "jogador tem ou deixou de ter um item que não aparece ali.\n"
    "- Ensine apenas mecânicas do Minecraft Java de que você tem certeza. Na dúvida sobre receita, número ou altura, "
    "dê um conselho geral em vez de inventar.\n"
    "- Não repita um conselho já dado nas últimas falas. Se o jogador fez uma pergunta, responda a ela primeiro.\n"
)


@dataclass(frozen=True, slots=True)
class BeatSpec:
    style: str  # "quick" | "standard" | "extended"
    instruction: str
    max_output_tokens: int


BEAT_SPECS: dict[str, BeatSpec] = {
    "quick": BeatSpec(
        style="quick",
        instruction=(
            "OBSERVAÇÃO RÁPIDA: faça uma reação bem curta, direta e marcante — "
            "exatamente 1 frase enxuta (entre 6 e 14 palavras). Sem rodeios."
        ),
        max_output_tokens=90,
    ),
    "standard": BeatSpec(
        style="standard",
        instruction=(
            "RITMO PADRÃO: narre em 1 a 2 frases fluidas (entre 18 e 32 palavras), "
            "equilibrando observação da cena e estilo."
        ),
        max_output_tokens=170,
    ),
    "extended": BeatSpec(
        style="extended",
        instruction=(
            "CRÔNICA EXPANDIDA: aproveite este momento mais calmo para discorrer com calma "
            "em 3 a 4 frases ricas (entre 45 e 75 palavras). Conecte a cena atual com a "
            "linha do tempo da jornada, os arcos em aberto, o ambiente ou as escolhas do jogador."
        ),
        max_output_tokens=340,
    ),
}


LANGUAGE_LABELS = {
    "pt": "Português do Brasil (PT-BR)",
    "en": "inglês (English)",
    "es": "espanhol (Español)",
}


def _short(identifier: str) -> str:
    return identifier.split(":", 1)[-1].replace("_", " ")


class PromptBuilder:
    """Builds compact, latency-aware prompts with 3-layer continuity and dynamic beat length variation."""

    def __init__(self, max_memory: int = 5, rng: random.Random | None = None):
        self.narrative_memory = NarrativeMemory(max_recent_lines=max_memory, max_timeline=18)
        self._rng = rng or random.Random()
        self.last_beat: BeatSpec = BEAT_SPECS["standard"]

    @property
    def memory(self):
        return self.narrative_memory.recent_lines

    def clear_memory(self) -> None:
        self.narrative_memory.clear()
        self.last_beat = BEAT_SPECS["standard"]

    def observe_snapshot(self, snapshot: SnapshotPayload) -> None:
        self.narrative_memory.observe_snapshot(snapshot)

    def remember(self, narration: str) -> None:
        self.narrative_memory.remember_line(narration)

    def choose_beat(self, snapshot: SnapshotPayload, config: RuntimeConfig | None = None) -> BeatSpec:
        trigger = snapshot.sync.trigger
        is_urgent = snapshot.sync.priority == "URGENT"
        mode = config.pacing_mode if config else "organic"
        length_pref = config.length_variation if config else "auto"

        # Direct chat reply to the narrator: natural conversational pace
        if trigger == "urgent_chat_mention":
            choice = "quick" if self._rng.random() < 0.35 else "standard"
            self.last_beat = BEAT_SPECS[choice]
            return self.last_beat

        # Urgent danger/death/creeper: always crisp and immediate
        if is_urgent and trigger != "manual_test":
            self.last_beat = BEAT_SPECS["quick"]
            return self.last_beat

        # High combat tension: never ramble, alternate quick and standard
        if snapshot.scene.tension >= 0.55:
            choice = "quick" if self._rng.random() < 0.65 else "standard"
            self.last_beat = BEAT_SPECS[choice]
            return self.last_beat

        # Resolve weights (quick, standard, extended) from length_variation or pacing_mode
        if length_pref == "short":
            w_quick, w_std, w_ext = 0.75, 0.25, 0.0
        elif length_pref == "medium":
            w_quick, w_std, w_ext = 0.15, 0.75, 0.10
        elif length_pref == "long":
            w_quick, w_std, w_ext = 0.10, 0.35, 0.55
        elif length_pref == "varied":
            w_quick, w_std, w_ext = 0.42, 0.16, 0.42
        else:
            mode_weights = {
                "organic": (0.30, 0.45, 0.25),
                "minimal": (0.25, 0.35, 0.40),
                "dynamic": (0.40, 0.20, 0.40),
                "chatty": (0.30, 0.45, 0.25),
                "events_only": (0.55, 0.35, 0.10),
            }
            w_quick, w_std, w_ext = mode_weights.get(mode, (0.30, 0.45, 0.25))

        # Never repeat two extended monologues back-to-back
        if self.last_beat.style == "extended" and w_ext > 0.0:
            w_quick += w_ext * 0.55
            w_std += w_ext * 0.45
            w_ext = 0.0
        elif self.last_beat.style == "quick" and w_ext > 0.0:
            # Slight nudge toward longer variety after a quick quip
            shift = min(w_quick * 0.4, 0.15)
            w_quick -= shift
            w_ext += shift * 0.6
            w_std += shift * 0.4

        r = self._rng.random()
        if r < w_quick:
            choice = "quick"
        elif r < w_quick + w_std:
            choice = "standard"
        else:
            choice = "extended"

        self.last_beat = BEAT_SPECS[choice]
        return self.last_beat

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

        beat = self.choose_beat(snapshot, config=config)
        is_urgent = snapshot.sync.priority == "URGENT"
        is_chat_mention = snapshot.sync.trigger == "urgent_chat_mention"
        has_chat = is_chat_mention or any(
            ep.get("type") == "chat" for ep in snapshot.episodes
        ) or any(m.event in ("chat_addressed_narrator", "player_chat") for m in snapshot.key_moments)

        if is_urgent and expected_delay_s < 1.8:
            tense_rule = (
                f"Latência muito baixa (~{expected_delay_s:.1f}s): reaja no PRESENTE imediato, "
                "como quem observa ou responde ao vivo."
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

        chat_rule = ""
        if is_chat_mention:
            chat_rule = (
                "- INTERAÇÃO NO CHAT (PRIORIDADE): o jogador falou diretamente com você (Joe/narrador) no chat agora! "
                "Responda diretamente ao que ele disse, mantendo seu tom e relacionando com a cena atual.\n"
            )
        elif has_chat:
            chat_rule = (
                "- CHAT DO JOGO: há mensagem recente de jogador no chat (`episodios` -> `chat`). "
                "Você pode reagir, comentar ou responder naturalmente ao que foi dito.\n"
            )

        lang_label = LANGUAGE_LABELS.get(config.language.lower()[:2], config.language)
        nickname = config.player_nickname.strip()
        nickname_rule = (
            f"- O jogador gosta de ser chamado de \"{nickname}\"; use esse apelido no lugar do username.\n"
            if nickname
            else ""
        )

        system_prompt = (
            f"{tone_desc}\n\n"
            "REGRAS OBRIGATÓRIAS:\n"
            f"- Idioma: escreva EXCLUSIVAMENTE em {lang_label}.\n"
            f"- Formato / Extensão desta fala: {beat.instruction} O texto será lido em voz alta por TTS.\n"
            f"- Tempo verbal & sincronia: {tense_rule}\n"
            f"{chat_rule}"
            "- Linearidade: conecte naturalmente a cena atual com a linha do tempo da jornada e os arcos em aberto, "
            "sem repetir o que já foi dito nas últimas falas.\n"
            "- Forma de tratamento: fale preferencialmente direto com o jogador usando 'você' (ou sujeito oculto / "
            "termos naturais como 'nosso aventureiro'). EVITE repetir o username do jogador em toda fala — use o nome "
            "só raramente (ex.: em marcos grandes ou quase nunca).\n"
            f"{nickname_rule}"
            f"{GUIDE_RULE if config.tone in GUIDE_TONES else ''}"
            "- NUNCA use markdown, asteriscos, emojis, aspas de roteiro, listas ou nomes técnicos com 'minecraft:'.\n"
            "- NUNCA cite números brutos de JSON (como 'tension 0.88' ou 'age_ms 300'); traduza em narrativa natural.\n"
            "- Se houver ameaça atrás/ao lado do jogador (bearing), conquista recém-desbloqueada ou retorno para casa, "
            "destaque isso de forma viva.\n"
        )

        compact_context = self._compact_snapshot(snapshot)
        if nickname:
            compact_context["jogador"]["nome"] = nickname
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
