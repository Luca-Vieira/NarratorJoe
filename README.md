# 🎙️ NarratorJoe v2.3

[![Minecraft](https://img.shields.io/badge/Minecraft-26.4-brightgreen.svg)](https://www.minecraft.net/)
[![Fabric](https://img.shields.io/badge/Fabric%20Loader-%E2%89%A50.20.1-blue.svg)](https://fabricmc.net/)
[![Java](https://img.shields.io/badge/Java-25-orange.svg)](https://adoptium.net/)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Narrador semântico em tempo real com IA (Gemini / Gemma) e voz sincronizada (TTS local ou por API) para Minecraft 26.4 (Fabric Client-Side).**

O **NarratorJoe** observa continuamente o que acontece ao seu redor no Minecraft e narra sua jornada em tempo real — com áudio falado e legendas sincronizadas no HUD — funcionando tanto em **Singleplayer** quanto em **servidores Multiplayer** (mod 100% *client-side*, sem precisar instalar nada no servidor).

---

## ✨ Principais Recursos

- **Coleta Semântica Contínua:** em vez de despejar logs brutos, o mod agrega episódios (mineração, construção, combate, inventário, viagens, estações de crafting/fornalha/trocas com villagers, sono na cama), radar direcional de ameaças (`ahead`, `behind`, `left`, `right` + linha de visão + creeper armando), raycast da mira, armadura equipada, conquistas, chat e detecção automática de base ("casa") e estruturas/POIs.
- **Sincronização à Prova de Pausa e Atrasos:**
  - Comunicação bidirecional via **WebSocket local (`127.0.0.1:8765`)**.
  - **Relógio de jogo ativo (`ActiveClock`):** congela ao apertar `ESC`, pausando o áudio instantaneamente e evitando janelas fantasmas.
  - **Streaming frase-a-frase** (LLM → TTS → Áudio), prefetch preditivo por latência medida (EMA), filas `NORMAL`/`URGENT` com cancelamento e validação anti-obsolescência (TTL).
- **Modos de Ritmo, Silêncios & Chat Interativo:** escolha entre 5 modos (`/narrator mode organic|minimal|dynamic|chatty|events_only`) que combinam silêncios naturais de minutos na rotina, rajadas em momentos agitados e variação entre observações rápidas (6–14 palavras) e crônicas mais longas (45–75 palavras) — além de responder diretamente quando você menciona `"Joe"` ou `"narrador"` no chat!
- **Memória Narrativa em 3 Camadas:** combina últimas 5 falas literais, linha do tempo dos marcos da sessão e arcos em aberto (*open threads*) para manter linearidade na história.
- **TTS Local ou em Nuvem:** suporta **Kokoro-ONNX** (PT-BR natural na CPU), **Piper TTS** (ultra-leve), **Gemini TTS**, **OpenAI TTS**, **ElevenLabs** ou modo somente legendas (`off`).
- **Auto-start Integrado:** o mod inicia o Bridge Python automaticamente em segundo plano ao abrir o Minecraft e encerra o processo de forma limpa ao sair do jogo.
- **Configuração 100% In-Game:** mude tom, legendas, espaçamento, variação de tempo, modelos e API keys direto pelo chat com `/narrator` (sem editar arquivos manualmente).

---

## 📋 Pré-requisitos

1. **Minecraft Java Edition `26.4`** com:
   - [Fabric Loader](https://fabricmc.net/use/installer/) `≥ 0.20.1`
   - [Fabric API para 26.4](https://modrinth.com/mod/fabric-api) na pasta `.minecraft/mods`
2. **Java 25 (JDK 25)** — necessário para compilar e rodar mods no Minecraft 26.4 ([Adoptium Temurin 25](https://adoptium.net/)).
3. **Python 3.11+** ([python.org](https://www.python.org/downloads/)).
4. **Uma chave da Google Gemini API** — você pode gerar uma gratuitamente no [Google AI Studio](https://aistudio.google.com/apikey).

---

## 🚀 Guia Passo a Passo para Executar

### Passo 1 — Clonar o repositório

```bash
git clone https://github.com/Luca-Vieira/NarratorJoe.git
cd NarratorJoe
```

### Passo 2 — Configurar o Bridge Python (`bridge/`)

No Windows (PowerShell):

```powershell
cd bridge
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Recomendado: instala o Bridge + suporte ao TTS local Kokoro-ONNX (PT-BR natural)
pip install -e ".[kokoro]"

# Alternativas:
# pip install -e ".[piper]"     # TTS local ultra-leve (Piper)
# pip install -e .              # Sem TTS local (usando Gemini/OpenAI/ElevenLabs TTS ou só legendas)
```

No Linux / macOS:

```bash
cd bridge
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[kokoro]"
```

### Passo 3 — Baixar os modelos de TTS Local *(pule se for usar TTS por API ou só legendas)*

Para usar o **Kokoro-ONNX** localmente (PT-BR nativo, ~115 MB no total, roda bem até em CPU sem pesar no FPS), baixe os dois arquivos oficiais da release [`model-files-v1.0`](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) para dentro de `bridge/models/`:

**Windows (PowerShell, dentro da pasta `bridge/`):**

```powershell
New-Item -ItemType Directory -Force -Path models | Out-Null
Invoke-WebRequest -Uri "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx" -OutFile "models\kokoro-v1.0.int8.onnx"
Invoke-WebRequest -Uri "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin" -OutFile "models\voices-v1.0.bin"
```

**Linux / macOS (dentro da pasta `bridge/`):**

```bash
mkdir -p models
curl -L -o models/kokoro-v1.0.int8.onnx "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx"
curl -L -o models/voices-v1.0.bin "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
```

*(Se preferir **Piper TTS**, coloque um modelo `.onnx` + `.onnx.json` como `pt_BR-faber-medium.onnx` em `bridge/models/` e ative com `/narrator tts piper`.)*

### Passo 4 — Compilar e instalar o Mod Fabric (`mod/`)

Certifique-se de que `JAVA_HOME` aponta para o **JDK 25** e rode na raiz do projeto:

**Windows (PowerShell):**

```powershell
cd mod
.\gradlew.bat build
```

**Linux / macOS:**

```bash
cd mod
./gradlew build
```

Copie o arquivo compilado **`mod/build/libs/narratorjoe-2.3.0.jar`** *(não use o `-sources.jar`)* para a sua pasta `.minecraft/mods` (junto com o Fabric API para 26.4).

### Passo 5 — Abrir o Minecraft e configurar pelo chat

1. Abra o **Minecraft 26.4 (Fabric)** e entre em qualquer mundo (Singleplayer ou Multiplayer).
2. O mod tenta iniciar o Bridge automaticamente em segundo plano.
   - Se o repositório estiver em outro diretório que não `~/Desktop/NarratorJoe/bridge` (ou `~/NarratorJoe/bridge`), aponte o caminho uma única vez no chat:
     ```text
     /narrator bridge path C:\caminho\completo\para\NarratorJoe\bridge
     /narrator bridge start
     ```
3. Configure sua chave da Gemini API e teste:
   ```text
   /narrator apikey SUA_CHAVE_GEMINI
   /narrator test
   ```

> 🔒 **Segurança:** todos os comandos `/narrator` são **100% client-side**. Sua API key nunca é enviada para servidores multiplayer, nunca aparece no chat público e nunca é gravada em logs — ela trafega apenas localmente para `127.0.0.1` e fica salva em `bridge/secrets.json` (ignorado no Git).

---

## 🎮 Comandos In-Game (`/narrator`)

Todas as opções abaixo são aplicadas em tempo real e salvas automaticamente:

| Comando | Descrição |
| :--- | :--- |
| `/narrator status` | Mostra conexão WebSocket, ciclo do jogo, modelo, latência EMA (LLM/TTS) e tempo até a próxima fala. |
| `/narrator test` | Dispara uma narração imediata com a cena atual para testar IA + voz + legendas. |
| `/narrator pause` / `resume` | Pausa ou retoma a narração manualmente. |
| `/narrator tone <preset\|custom ...>` | Muda o estilo do narrador: `chronicle`, `ironic`, `epic`, `documentary`, `tense`, `chill` ou `custom <descrição livre>`. |
| `/narrator mode <modo>` | Seleciona o modo de ritmo e silêncio: `organic` (padrão), `minimal` (silêncios de 2–5 min), `dynamic` (silêncios + rajadas intensas), `chatty` (falante) ou `events_only` (só eventos marcantes). |
| `/narrator length <perfil>` | Controla a variação de tamanho das falas: `auto`, `short`, `medium`, `long` ou `varied`. |
| `/narrator silence <on\|off>` | Liga ou desliga o silêncio inteligente quando não há novidades relevantes. |
| `/narrator subtitles <on\|off>` | Liga ou desliga as legendas sincronizadas no HUD. |
| `/narrator spacing <segundos>` | Define o espaçamento base (em tempo de jogo ativo) entre o fim de uma fala e a próxima. |
| `/narrator variance <segundos>` | Define a variação aleatória (`±N`s) no espaçamento para um ritmo mais natural. |
| `/narrator apikey <chave\|status\|clear>` | Salva, consulta (mascarada) ou remove sua Gemini API key no Bridge local. |
| `/narrator model <modelo>` | Troca o modelo de texto em tempo real (ex.: `gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemma-4-31b-it`, `gemma-3-27b-it`). |
| `/narrator tts <motor>` | Escolhe o motor de voz: `kokoro`, `piper` (locais), `gemini`, `openai`, `elevenlabs` (APIs) ou `off` (só legendas). |
| `/narrator ttskey <provedor> <chave\|status\|clear>` | Salva a API key do TTS de nuvem (`gemini`, `openai`, `elevenlabs`). O `gemini` reaproveita `/narrator apikey` automaticamente se não definir outra. |
| `/narrator ttsmodel <modelo\|default>` | Troca o modelo de TTS em nuvem (ex.: `gemini-2.5-flash-preview-tts`, `gpt-4o-mini-tts`, `eleven_flash_v2_5`). |
| `/narrator voice <voz>` | Escolhe a voz (Kokoro PT-BR: `pm_alex`, `pf_dora`, `pm_santa`; Gemini: `Charon`, `Kore`, `Puck`, `Fenrir`; OpenAI: `onyx`, `ash`, `coral`; ElevenLabs: `adam`, `rachel` ou `voice_id`). |
| `/narrator volume <0-100>` | Ajusta o volume da narração. |
| `/narrator bridge <status\|start\|stop\|restart\|autostart\|path>` | Gerencia o processo do Bridge direto do jogo. |

---

## 🧠 Dicas de Modelos & Cota Gratuita

- **`gemini-3.5-flash-lite` (Padrão):** rápido, ótimo português e cota gratuita generosa (~500 req/dia, 15 RPM no AI Studio).
- **`gemma-4-31b-it` / `gemma-3-27b-it`:** usam a mesma Gemini API key com cota gratuita bem maior (até 14.400 req/dia / 30 RPM no AI Studio).
- **Quer testar TTS sem baixar modelos locais?** Rode `/narrator tts gemini` (usa a mesma chave Gemini que você já configurou!) ou `/narrator tts off` para usar apenas legendas no HUD.

---

## 🛠️ Solução de Problemas (Troubleshooting)

- **Bridge aparece como `DESCONECTADO` no `/narrator status`:**
  - Rode `/narrator bridge status` para ver se a pasta `bridge/` foi localizada.
  - Se não encontrou, configure com `/narrator bridge path <caminho_da_pasta_bridge>` e depois `/narrator bridge start`.
  - Para depurar manualmente em um terminal, rode `.\.venv\Scripts\python.exe -m narrator_bridge` dentro de `bridge/` (o mod detecta a porta `8765` aberta e conecta automaticamente).
- **Erro `429 RESOURCE_EXHAUSTED`:**
  - A cota diária do modelo selecionado acabou no plano gratuito. Troque para `/narrator model gemini-3.5-flash-lite` ou `/narrator model gemma-4-31b-it`.
- **Erro de versão do Java ao compilar (`Unsupported class file major version`):**
  - Minecraft 26.4 exige **Java 25**. Verifique `java -version` e confirme que `JAVA_HOME` aponta para o JDK 25.
- **Onde ver os logs:**
  - Logs do Bridge: `bridge/bridge.log` e `.minecraft/logs/narratorjoe-bridge.log`.
  - Logs do Mod: `.minecraft/logs/latest.log`.

---

## 🧪 Testes Automatizados (Desenvolvimento)

```powershell
cd bridge
.\.venv\Scripts\pip.exe install -e ".[dev]"
.\.venv\Scripts\pytest.exe -v
```

---

## 📂 Estrutura do Repositório

```text
NarratorJoe/
├── mod/                                    # Mod Fabric Client-Side (Java 25 / Minecraft 26.4)
│   └── src/main/java/com/narratorjoe/
│       ├── NarratorJoeClient.java          # Entrypoint, eventos de ciclo de vida e chat/advancements
│       ├── config/ModConfig.java           # Configuração client-side persistida
│       ├── sync/                           # ActiveClock, BridgeClient WS, BridgeProcessManager
│       ├── collector/                      # RollingWindow contínuo + SemanticCollector + Radar/POIs
│       ├── command/NarratorCommands.java   # Comandos client-side /narrator
│       └── hud/SubtitleHudOverlay.java     # Legendas no HUD (HudElementRegistry + GuiGraphicsExtractor)
└── bridge/                                 # Serviço Python Assíncrono
    ├── narrator_bridge/
    │   ├── server.py                       # Servidor WebSocket local (127.0.0.1:8765)
    │   ├── sync_engine.py                  # EMA, lookahead, spacing+jitter, TTL, pause/resume ESC
    │   ├── memory.py                       # Memória narrativa em 3 camadas (falas, timeline, arcos)
    │   ├── schemas.py                      # Modelos Pydantic v2 do protocolo e JSON semântico
    │   ├── prompt.py                       # Presets de tom PT-BR + compensação temporal
    │   ├── llm/                            # Gemini & Gemma Streaming (`google-genai`) + Mock
    │   ├── tts/                            # Kokoro-ONNX, Piper, Gemini TTS, OpenAI TTS, ElevenLabs, Noop
    │   └── audio/player.py                 # Player PCM streaming com pause/fade/resume/abort
    └── tests/                              # Testes unitários e assíncronos (pytest)
```
