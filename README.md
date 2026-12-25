# 🎙️ NarratorJoe v2

> **Narrador semântico em tempo real com IA (Gemini) e TTS local sincronizado para Minecraft 26.4 (Fabric Client-Side).**

O **NarratorJoe v2** foi reconstruído do zero para resolver os dois maiores desafios da v1:
1. **Coleta inteligente e contínua** — em vez de despejar eventos crus sequenciais, o mod organiza episódios agregados, radar direcional de ameaças (`ahead`, `behind`, `left`, `right`), raycast do olhar e momentos pontuados por importância (*salience*), atualizando continuamente até o exato milissegundo da próxima fala.
2. **Sincronização à prova de pausa e atrasos** — comunicação bidirecional via **WebSocket local (`127.0.0.1:8765`)**, relógio de jogo ativo separado do relógio real (`ActiveClock` congela no `ESC`), streaming frase-a-frase (Gemini → TTS local → Áudio), prefetch preditivo baseado em latência EMA, cancelamento por `job_id` e guarda anti-obsolescência (TTL).

---

## 📋 Pré-requisitos

- **Minecraft Java Edition 26.4** + **Fabric Loader ≥ 0.20.1** + **Fabric API (26.4)**
- **Java 25** (para compilar e rodar o mod no Minecraft 26.4)
- **Python 3.11+** (para o Bridge local + TTS)
- Uma chave da **Google Gemini API** (configurável direto dentro do jogo com `/narrator apikey`)

---

## 🚀 Como Começar

### 1. Compilar o Mod Fabric (`mod/`)

```powershell
cd mod
.\gradlew.bat build
```

O `.jar` gerado ficará em `mod/build/libs/narratorjoe-2.1.0.jar`. Copie-o para sua pasta `.minecraft/mods` junto com o Fabric API para 26.4.

### 2. Iniciar o Jogo (O Mod Liga o Bridge Sozinho!)

O mod já vem com **auto-start ativado (`autoStartBridge = true`)**: ao abrir o Minecraft 26.4, ele detecta se o Bridge está offline, inicia automaticamente o `.venv\Scripts\pythonw.exe -m narrator_bridge` em segundo plano (sem janela preta de terminal) e encerra o processo de forma limpa quando você fecha o jogo.

Se preferir rodar manualmente em um terminal (por exemplo, para ver logs ao vivo), o mod detecta a porta `8765` já aberta e apenas se conecta sem duplicar o processo:

```powershell
cd bridge
.\.venv\Scripts\python.exe -m narrator_bridge
```

#### Modelos de TTS Local (Pasta `bridge/models/`)

- **Kokoro-82M ONNX (Padrão, PT-BR nativo):** baixe `kokoro-v1.0.int8.onnx` (ou `kokoro-v1.0.onnx`) e `voices-v1.0.bin` e coloque em `bridge/models/`. Vozes PT-BR: `pm_alex`, `pf_dora`, `pm_santa`.
- **Piper TTS (Ultra-leve):** coloque o modelo `.onnx` + `.onnx.json` (ex.: `pt_BR-faber-medium.onnx`) em `bridge/models/` e use `/narrator tts piper`.
- **Sem áudio (só legendas no HUD):** use `/narrator tts off`.

### 3. Configurar Direto Dentro do Jogo (Sem Editar Arquivos!)

Abra o Minecraft 26.4, entre em um mundo (Singleplayer ou Multiplayer) e configure tudo pelo chat usando os comandos **100% client-side**:

```text
/narrator apikey SUA_CHAVE_GEMINI
/narrator tone ironic
/narrator subtitles on
/narrator spacing 18
/narrator variance 6
/narrator test
```

> 🔒 **Segurança:** `/narrator apikey` é processado 100% no cliente — **nunca** é enviado para servidores multiplayer, nunca aparece no chat público e nunca é gravado em logs. A chave segue apenas para `127.0.0.1` e fica salva localmente em `bridge/secrets.json` (ignorado no `.gitignore`).

---

## 🎮 Lista de Comandos `/narrator`

| Comando | Descrição |
| :--- | :--- |
| `/narrator status` | Mostra conexão WebSocket, ciclo do jogo, latência EMA (LLM/TTS), modelo e próxima fala. |
| `/narrator tone <preset\|custom ...>` | Muda o tom em tempo real (`chronicle`, `ironic`, `epic`, `documentary`, `tense`, `chill` ou `custom <descrição>`). |
| `/narrator subtitles <on\|off>` | Liga ou desliga as legendas sincronizadas no HUD. |
| `/narrator spacing <segundos>` | Espaçamento base (em tempo de jogo ativo) entre o fim de uma fala e a próxima. |
| `/narrator variance <segundos>` | Variação aleatória (`±N`s) no espaçamento para um ritmo natural e não robótico. |
| `/narrator apikey <chave>` | Salva a Gemini API key localmente no Bridge e ativa na hora. |
| `/narrator apikey status\|clear` | Consulta a chave mascarada (`AIza...XXXX`) ou limpa a chave salva. |
| `/narrator model <modelo>` | Troca o modelo Gemini/Gemma (`gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemma-4-31b-it`, `gemma-3-27b-it`...). |
| `/narrator tts <kokoro\|piper\|gemini\|openai\|elevenlabs\|off>` | Escolhe o motor TTS local (`kokoro`, `piper`), por API (`gemini`, `openai`, `elevenlabs`) ou só legendas (`off`). |
| `/narrator ttskey <gemini\|openai\|elevenlabs> <chave\|status\|clear>` | Salva localmente a API key do TTS de nuvem (`gemini` reaproveita automaticamente `/narrator apikey` se não definir uma separada). |
| `/narrator ttsmodel <modelo\|default>` | Troca o modelo do TTS de API (ex.: `gemini-2.5-flash-preview-tts`, `gpt-4o-mini-tts`, `eleven_flash_v2_5`). |
| `/narrator voice <voz>` | Escolhe a voz (Kokoro: `pm_alex`/`pf_dora`; Gemini: `Charon`/`Kore`/`Puck`; OpenAI: `onyx`/`ash`; ElevenLabs: `adam`/`rachel` ou `voice_id`). |
| `/narrator volume <0-100>` | Ajusta o volume da narração. |
| `/narrator pause` / `resume` | Pausa ou retoma a narração manualmente. |
| `/narrator test` | Dispara uma fala de teste imediata com a cena atual. |
| `/narrator bridge <start\|stop\|restart\|status\|autostart\|path>` | Gerencia o processo local do Bridge direto de dentro do Minecraft. |

---

## 🧪 Testes Automatizados (Bridge)

```powershell
cd bridge
pytest -v
```

---

## 📂 Estrutura do Projeto

```text
NarratorJoe/
├── mod/                           # Mod Fabric Client-Side (Java 25 / Minecraft 26.4)
│   └── src/main/java/com/narratorjoe/
│       ├── NarratorJoeClient.java # Ciclo de vida, eventos e coordenação WebSocket
│       ├── config/ModConfig.java  # Config persistida (.minecraft/config/narratorjoe.json)
│       ├── sync/                  # ActiveClock (congela no ESC), BridgeClient WS, protocolo
│       ├── collector/             # RollingWindow contínuo + SemanticCollector + Radar
│       ├── command/               # Comandos client-side /narrator
│       └── hud/                   # Overlay de legendas (HudElementRegistry + GuiGraphicsExtractor)
└── bridge/                        # Serviço Python Assíncrono
    ├── narrator_bridge/
    │   ├── server.py              # Servidor WebSocket local (127.0.0.1:8765)
    │   ├── sync_engine.py         # EMA, lookahead, spacing+jitter, TTL, pause/resume ESC
    │   ├── schemas.py             # Modelos Pydantic v2 do protocolo e JSON semântico
    │   ├── prompt.py              # Presets de tom PT-BR + compensação temporal + memória
    │   ├── llm/                   # Gemini Streaming (`google-genai`) + Mock
    │   ├── tts/                   # Kokoro-ONNX, Piper-TTS e modo Noop (legendas)
    │   └── audio/                 # StreamingAudioPlayer (pause/fade/resume/abort)
    └── tests/                     # Testes unitários e assíncronos (pytest)
```
