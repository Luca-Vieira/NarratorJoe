# 🎙️ NarratorJoe v2.4

[![Minecraft](https://img.shields.io/badge/Minecraft-26.4-brightgreen.svg)](https://www.minecraft.net/)
[![Fabric](https://img.shields.io/badge/Fabric%20Loader-%E2%89%A50.20.1-blue.svg)](https://fabricmc.net/)
[![Java](https://img.shields.io/badge/Java-25-orange.svg)](https://adoptium.net/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Narrador semântico em tempo real com IA (Gemini, Gemma ou qualquer API compatível com OpenAI) e voz sincronizada (TTS local ou por API) para Minecraft 26.4 (Fabric Client-Side).**

O **NarratorJoe** observa continuamente o que acontece ao seu redor no Minecraft e narra sua jornada em tempo real — com áudio falado e legendas sincronizadas no HUD — funcionando tanto em **Singleplayer** quanto em **servidores Multiplayer** (mod 100% *client-side*, sem precisar instalar nada no servidor).

---

## ✨ Principais Recursos

- **Coleta Semântica Contínua:** em vez de despejar logs brutos, o mod agrega episódios (mineração, construção, combate, inventário, viagens, estações de crafting/fornalha/trocas com villagers, sono na cama), radar direcional de ameaças (`ahead`, `behind`, `left`, `right` + linha de visão + creeper armando), raycast da mira, armadura equipada, pesca, comida, montaria, amanhecer/anoitecer, conquistas, chat e detecção automática de base ("casa") e estruturas/POIs.
- **Sincronização à Prova de Pausa e Atrasos:**
  - Comunicação bidirecional via **WebSocket local**, com uma porta livre para cada jogo aberto.
  - **Relógio de jogo ativo (`ActiveClock`):** congela ao apertar `ESC`, pausando o áudio instantaneamente e evitando janelas fantasmas.
  - **Streaming frase-a-frase** (LLM → TTS → Áudio), prefetch preditivo por latência medida (EMA), filas `NORMAL`/`URGENT` com cancelamento e validação anti-obsolescência (TTL).
- **Modos de Ritmo, Silêncios & Chat Interativo:** escolha entre 5 modos (`/narrator mode organic|minimal|dynamic|chatty|events_only`) que combinam silêncios naturais de minutos na rotina, rajadas em momentos agitados e variação entre observações rápidas (6–14 palavras) e crônicas mais longas (45–75 palavras) — além de responder diretamente quando você menciona `"Joe"` ou `"narrador"` no chat!
- **Professor:** o tom **Professor** guia quem está aprendendo, com uma dica prática por fala de acordo com a cena (perigo, fome, noite, próximo passo).
- **Dois jogos ao mesmo tempo:** cada Minecraft aberto tem o próprio Bridge; chaves e vozes são compartilhadas.
- **Personalidades em JSON:** crie e compartilhe narradores com jeito de falar, bordões e voz próprios.
- **Memória Narrativa em 3 Camadas:** combina últimas 5 falas literais, linha do tempo dos marcos e arcos em aberto (*open threads*). A memória é salva por mundo/servidor, então a história continua na próxima sessão.
- **TTS Local ou em Nuvem:** suporta **Kokoro-ONNX** (PT-BR natural na CPU), **Piper TTS** (ultra-leve), **Gemini TTS**, **OpenAI TTS**, **ElevenLabs** ou modo somente legendas (`off`).
- **Sem Python para jogar:** o Bridge vai dentro do `.jar` como executável. O mod extrai, inicia, religa se ele cair e encerra ao sair do jogo.
- **Tela de configuração no jogo:** aperte **J**, use o botão **NarratorJoe** no menu de pausa, `/narrator config` ou o Mod Menu (opcional).

---

## 🚀 Instalação (jogadores, Windows x64)

Você precisa do **Minecraft Java 26.4** com [Fabric Loader](https://fabricmc.net/use/installer/) `≥ 0.20.1` e da [Fabric API para 26.4](https://modrinth.com/mod/fabric-api). **Não precisa instalar Python.**

1. Coloque `narratorjoe-<versão>-windows-x64.jar` e a Fabric API em `.minecraft/mods`.
2. Abra o jogo e aperte **J** dentro de um mundo (ou use o Mod Menu na tela inicial).
3. Aba **IA**: clique em **Obter** para criar uma chave gratuita no Google AI Studio, cole com `Ctrl+V` e clique em **Salvar**.
4. Aba **Voz**: clique em **Baixar voz local (121 MB)**, uma única vez, e depois em **Ouvir voz**. Se preferir não baixar nada, escolha o motor `Gemini` (usa a mesma chave) ou `Sem voz` (só legendas).

> 🔒 **Segurança:** sua API key fica só no seu computador e vai apenas ao serviço que a emitiu. Ela nunca passa pelo servidor do jogo nem é gravada em logs.

Os dados (chaves, vozes, memória e `bridge.log`) ficam em `%LOCALAPPDATA%\NarratorJoe`, fora da pasta do jogo, e são mantidos ao atualizar o mod. No macOS: `~/Library/Application Support/NarratorJoe`. No Linux: `~/.local/share/narratorjoe`.

O executável não tem assinatura digital, então o antivírus pode pedir confirmação na primeira vez.

### Outros provedores de IA e modelos locais

Na aba **IA**, o provedor **Tipo OpenAI** aceita qualquer serviço compatível com essa API:

| Serviço | Endereço da API |
| :--- | :--- |
| OpenAI | *(deixe vazio)* |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Groq | `https://api.groq.com/openai/v1` |
| Ollama (local, sem chave) | `http://127.0.0.1:11434/v1` |
| LM Studio (local, sem chave) | `http://127.0.0.1:1234/v1` |

---

## 🏗️ Gerar o `.jar` a partir do código

Precisa de **Python 3.11+** e **JDK 25** (`JAVA_HOME`) só na máquina que compila.

```powershell
git clone https://github.com/Luca-Vieira/NarratorJoe.git
cd NarratorJoe
powershell -ExecutionPolicy Bypass -File scripts\build-release.ps1
```

O script cria o executável, testa-o em um ambiente sem Python e gera em `mod/build/libs/`:

- `narratorjoe-<versão>-windows-x64.jar`: **o arquivo para jogadores**, com o Bridge dentro.
- `narratorjoe-<versão>.jar`: só o mod, para quem roda o Bridge pelo código-fonte.

O PyInstaller não faz compilação cruzada: para Linux ou macOS, rode em cada sistema (o caminho está previsto no código, mas **ainda não foi testado**):

```bash
cd bridge && python3 -m venv .venv-build && .venv-build/bin/pip install -e ".[bundle]"
.venv-build/bin/python packaging/build_bundle.py
cd ../mod && ./gradlew build
```

### Rodar o Bridge pelo código-fonte (desenvolvimento)

```powershell
cd bridge
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[kokoro,dev]"
.\.venv\Scripts\python.exe -m narrator_bridge
```

O Bridge aberto à mão usa a porta `8765`. Para o mod se conectar a ele, desligue **Iniciar com o jogo** na aba **Sistema** e reabra o Minecraft. Se preferir que o mod inicie o seu código, use `/narrator bridge path <pasta bridge>`. Nos dois casos, chaves e vozes ficam na própria pasta `bridge/`.

---

## 🎭 Personalidades em JSON

Cada arquivo `.json` em `config/narratorjoe/personalities/`, dentro da pasta do jogo, vira uma opção do botão **Tom**. Na primeira vez o mod cria um exemplo, `pirata.json`.

1. Aperte **J** e, na aba **Narrador**, clique em **Abrir personalidades** (se o Tom estiver em "Personalizado", troque-o para ver o botão).
2. Copie `pirata.json`, renomeie a cópia, edite os textos e salve em UTF-8.
3. Clique em **Recarregar** e escolha a personalidade no botão **Tom**, ou use `/narrator tone <nome>`.

```json
{
  "name": "Vovó Redstone",
  "prompt": "Você é uma avó engenheira, carinhosa e orgulhosa, que explica tudo como se fosse receita de bolo.",
  "catchphrases": ["Ai, meu netinho!"],
  "avoid": ["palavrões"],
  "examples": ["Leva um casaquinho, que essa caverna é fria."],
  "voices": { "kokoro": "pf_dora", "gemini": "Kore" },
  "speed": 0.9
}
```

| Campo | O que faz |
| :--- | :--- |
| `prompt` | **Obrigatório.** Quem é o narrador e como ele fala (até 4000 caracteres). |
| `name` | Nome mostrado no jogo (até 40 caracteres). Sem ele, vale o nome do arquivo. |
| `catchphrases` | Bordões, usados de vez em quando. |
| `avoid` | O que ele não deve dizer. |
| `examples` | Falas de exemplo, para imitar o estilo. |
| `voices` | Voz por motor (`kokoro`, `piper`, `gemini`, `openai`, `elevenlabs`). Vale só enquanto a personalidade estiver ativa. |
| `speed` | Velocidade da fala, de `0.6` a `1.8`. |

As listas aceitam até 12 itens de 300 caracteres. Se um arquivo tiver erro, a tela mostra qual é e onde está, e os outros continuam funcionando. Para compartilhar uma personalidade, basta enviar o arquivo: ele não contém chaves nem consegue mudar outras configurações.

---

## 🎮 Comandos In-Game (`/narrator`)

Todas as opções abaixo são aplicadas em tempo real e salvas automaticamente:

| Comando | Descrição |
| :--- | :--- |
| `/narrator config` | Abre a tela de configuração (igual à tecla **J**). |
| `/narrator ask <pergunta>` | Conversa com o narrador sem passar pelo chat público. |
| `/narrator say <texto>` | Faz o narrador falar exatamente o texto, sem usar a IA. |
| `/narrator memory clear` | Apaga o que o narrador lembra deste mundo. |
| `/narrator status` | Mostra conexão WebSocket, ciclo do jogo, modelo, latência EMA (LLM/TTS) e tempo até a próxima fala. |
| `/narrator test` | Dispara uma narração imediata com a cena atual para testar IA + voz + legendas. |
| `/narrator pause` / `resume` | Pausa ou retoma a narração manualmente. |
| `/narrator tone <preset\|custom ...>` | Muda o estilo do narrador: `chronicle`, `ironic`, `epic`, `documentary`, `tense`, `chill`, `teacher` (professor que orienta), `custom <descrição livre>` ou o nome de uma [personalidade em JSON](#-personalidades-em-json). |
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

- **Bridge desligado:**
  - Aba **Sistema** → **Reiniciar Bridge**. O resultado aparece na parte de baixo da tela.
  - `/narrator bridge status` mostra o último erro e a pasta de dados; o detalhe fica em `bridge.log`.
  - Confira se o antivírus não bloqueou `narratorjoe-bridge.exe`.
- **Legendas aparecem, mas sem som:** a voz local ainda não foi baixada, ou o motor de nuvem está sem chave. Veja a aba **Voz**.
- **Erro `429 RESOURCE_EXHAUSTED`:**
  - A cota diária do modelo selecionado acabou no plano gratuito. Troque para `/narrator model gemini-3.5-flash-lite` ou `/narrator model gemma-4-31b-it`.
- **Erro de versão do Java ao compilar (`Unsupported class file major version`):**
  - Minecraft 26.4 exige **Java 25**. Verifique `java -version` e confirme que `JAVA_HOME` aponta para o JDK 25.
- **Onde ver os logs:**
  - Logs do Bridge: `%LOCALAPPDATA%\NarratorJoe\bridge.log` e `.minecraft/logs/narratorjoe-bridge.log`.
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
│       ├── gui/                            # Tela de configuração (tecla J) + integração com Mod Menu
│       ├── sync/                           # ActiveClock, BridgeClient WS, BridgeBundle, BridgeProcessManager
│       ├── collector/                      # RollingWindow contínuo + SemanticCollector + Radar/POIs
│       ├── command/NarratorCommands.java   # Comandos client-side /narrator
│       └── hud/SubtitleHudOverlay.java     # Legendas no HUD (HudElementRegistry + GuiGraphicsExtractor)
├── scripts/build-release.ps1               # Gera o .jar completo para jogadores
└── bridge/                                 # Serviço Python (distribuído como executável)
    ├── packaging/                          # PyInstaller, autoteste e licenças de terceiros
    ├── narrator_bridge/
    │   ├── server.py                       # Servidor WebSocket local (127.0.0.1:8765)
    │   ├── sync_engine.py                  # EMA, lookahead, spacing+jitter, TTL, pause/resume ESC
    │   ├── memory.py                       # Memória narrativa em 3 camadas (falas, timeline, arcos)
    │   ├── schemas.py                      # Modelos Pydantic v2 do protocolo e JSON semântico
    │   ├── prompt.py                       # Presets de tom PT-BR + compensação temporal
    │   ├── models_manager.py               # Download das vozes com retomada e SHA-256
    │   ├── llm/                            # Gemini/Gemma, APIs compatíveis com OpenAI, Mock
    │   ├── tts/                            # Kokoro-ONNX, Piper, Gemini TTS, OpenAI TTS, ElevenLabs, Noop
    │   └── audio/player.py                 # Player PCM streaming com pause/fade/resume/abort
    └── tests/                              # Testes unitários e assíncronos (pytest)
```

---

## 📄 Licença

O código do NarratorJoe é **MIT**. O executável do Bridge inclui componentes GPL (espeak-ng, phonemizer e piper-tts), por isso **o executável, como um todo, é distribuído sob GPL-3.0-or-later**. Detalhes em [THIRD_PARTY_NOTICES.md](bridge/packaging/THIRD_PARTY_NOTICES.md).
