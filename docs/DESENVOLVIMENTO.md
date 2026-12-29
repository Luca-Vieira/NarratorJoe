# Desenvolvimento

O NarratorJoe tem duas partes:

- **`mod/`**: mod Fabric *client-side* (Java 25). Observa o jogo, mostra legendas e a tela de configuração, e controla o Bridge.
- **`bridge/`**: serviço local em Python. Conversa com a IA, gera e toca a voz, e guarda a memória. Para os jogadores, vai dentro do `.jar` como executável.

## Gerar o .jar para jogadores

Precisa de **Python 3.11+** e **JDK 25** (com `JAVA_HOME` apontando para ele), só na máquina que compila.

```powershell
git clone https://github.com/Luca-Vieira/NarratorJoe.git
cd NarratorJoe
powershell -ExecutionPolicy Bypass -File scripts\build-release.ps1
```

O script cria o executável, testa-o em um ambiente sem Python e gera em `mod/build/libs/`:

- `narratorjoe-<versão>-windows-x64.jar`: **o arquivo para jogadores**, com o Bridge dentro.
- `narratorjoe-<versão>.jar`: só o mod, para quem roda o Bridge pelo código.

### Linux e macOS

O PyInstaller não faz compilação cruzada, então rode em cada sistema. O caminho está previsto no código, mas **ainda não foi testado**.

```bash
cd bridge && python3 -m venv .venv-build && .venv-build/bin/pip install -e ".[bundle]"
.venv-build/bin/python packaging/build_bundle.py
cd ../mod && ./gradlew build
```

Os dados ficam em `~/.local/share/narratorjoe` (Linux) ou `~/Library/Application Support/NarratorJoe` (macOS).

## Rodar o Bridge pelo código

```powershell
cd bridge
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[kokoro,dev]"
.\.venv\Scripts\python.exe -m narrator_bridge
```

Aberto à mão, o Bridge usa a porta `8765`. Há duas formas de o mod usar o seu código:

- **Você abre o Bridge:** desligue **Iniciar com o jogo** na aba **Sistema** e reabra o Minecraft.
- **O mod abre o Bridge:** use `/narrator bridge path <pasta bridge>` e depois `/narrator bridge restart`.

Nos dois casos, chaves, vozes e memória ficam na própria pasta `bridge/`, que o Git ignora. As variáveis opcionais estão em [`bridge/.env.example`](../bridge/.env.example).

## Testes

```powershell
cd bridge
.\.venv\Scripts\python.exe -m pytest
```

## Como funciona

1. O mod junta os acontecimentos em uma janela contínua: episódios, momentos marcantes, ameaças ao redor e estado do jogador.
2. Na hora de falar, envia um resumo da cena ao Bridge por WebSocket local. Situações urgentes, como um creeper armando, passam na frente.
3. O Bridge monta o prompt com o tom, a memória e a latência esperada, e recebe a resposta da IA frase a frase.
4. Cada frase vira áudio, e a legenda aparece quando o áudio dela começa.

Decisões que vale conhecer antes de mexer:

- **Tempo de jogo, não de relógio:** `ActiveClock` congela no menu de pausa, e o áudio pausa junto.
- **Falas têm validade (TTL):** se a cena já passou, a fala é descartada em vez de sair atrasada.
- **Latência medida:** o pedido à IA sai antes, conforme a média recente, e o tempo verbal do prompt acompanha o atraso.
- **Um Bridge por jogo:** cada Minecraft aberto inicia o seu em uma porta livre. A pasta de dados é compartilhada, por isso as escritas são atômicas e as chaves são relidas antes de salvar.
- **O Bridge observa o processo do jogo** e encerra sozinho se ele fechar ou travar.
- **O WebSocket recusa conexões de navegadores,** para que um site aberto no PC não controle o Bridge.
- **Personalidades são só texto e voz:** o arquivo JSON não consegue definir endereços nem chaves.

## Estrutura

```text
mod/src/main/java/com/narratorjoe/
├── NarratorJoeClient.java    Entrada do mod, eventos, atalhos e supervisão do Bridge
├── collector/                O que acontece no jogo: janela contínua, radar, inventário
├── command/                  Comandos /narrator
├── config/                   Configuração do jogador e personalidades em JSON
├── gui/                      Tela de configuração e integração com o Mod Menu
├── hud/                      Legendas
└── sync/                     Relógio de jogo, WebSocket, extração e processo do Bridge

bridge/
├── narrator_bridge/
│   ├── server.py             WebSocket local
│   ├── sync_engine.py        Quando falar, fila, pausa e descarte
│   ├── prompt.py             Tons, regras e tamanho das falas
│   ├── memory.py             Últimas falas, linha do tempo e arcos em aberto
│   ├── models_manager.py     Download das vozes, com retomada e SHA-256
│   ├── llm/                  Gemini e APIs compatíveis com OpenAI
│   ├── tts/                  Kokoro, Piper, Gemini, OpenAI e ElevenLabs
│   └── audio/                Reprodução com pausa e cancelamento
├── packaging/                Executável (PyInstaller), autoteste e licenças
└── tests/
```
