# NarratorJoe

[![Minecraft 26.4](https://img.shields.io/badge/Minecraft-26.4-brightgreen.svg)](https://www.minecraft.net/)
[![Fabric](https://img.shields.io/badge/Mod%20loader-Fabric-blue.svg)](https://fabricmc.net/)
[![Licença MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-green.svg)](#licença)

**Um narrador com IA para o seu Minecraft.** O Joe acompanha o que você faz e comenta em voz alta, em português, com legendas na tela.

![Legenda do narrador durante o jogo](docs/images/legenda.png)

- **Reage ao que acontece de verdade:** combate, mineração, construção, pesca, fome, anoitecer, conquistas, chat e perigos por perto.
- **Você escolhe quem narra:** sete tons prontos, incluindo um **Professor** que orienta quem está aprendendo, ou uma [personalidade sua em JSON](#crie-sua-personalidade).
- **Lembra da sua história:** cada mundo tem uma memória, que continua na próxima sessão.
- **Conversa com você:** pergunte com `/narrator ask como eu acho diamante?`.
- **Voz grátis no seu PC**, vozes online ou só legendas.
- **Funciona sozinho ou em servidores:** o mod roda só no seu jogo, sem instalar nada no servidor.

## Instalação

Você precisa de **Windows 64 bits** e **Minecraft Java 26.4**. Não precisa instalar Python nem Java: o launcher oficial já traz o Java.

1. Instale o [Fabric](https://fabricmc.net/use/installer/) para a versão 26.4.
2. Baixe a [Fabric API](https://modrinth.com/mod/fabric-api) para a 26.4.
3. Baixe o `narratorjoe-…-windows-x64.jar` em [Releases](https://github.com/Luca-Vieira/NarratorJoe/releases). Se ainda não houver versão publicada, [gere o arquivo pelo código](docs/DESENVOLVIMENTO.md#gerar-o-jar-para-jogadores).
4. Aperte `Win + R`, abra `%appdata%\.minecraft` e coloque os dois arquivos na pasta `mods` (crie se não existir).
5. Abra o jogo pelo perfil **Fabric**.

Usa Prism, CurseForge ou Modrinth App? É igual: coloque os dois arquivos na pasta `mods` da instância.

## Primeira configuração

Entre em um mundo e aperte **J**. São dois passos, feitos uma vez só.

**1. Aba IA:** clique em **Obter**, crie uma chave do Google Gemini (há uma cota gratuita), cole com `Ctrl+V` e clique em **Salvar**.

![Aba IA da tela de configuração](docs/images/tela-ia.png)

**2. Aba Voz:** clique em **Baixar voz local (121 MB)** e depois em **Ouvir voz**. Não quer baixar? Mude o **Motor** para **Gemini**, que usa a mesma chave, ou para **Sem voz**, que mostra só as legendas.

![Aba Voz da tela de configuração](docs/images/tela-voz.png)

Pronto. Para conferir, volte à aba **IA** e clique em **Testar narração**.

## Escolha o narrador

Tudo fica na aba **Narrador**:

![Aba Narrador da tela de configuração](docs/images/tela-narrador.png)

| Tom | Como ele fala |
| :--- | :--- |
| **Crônica** | Conta sua aventura como uma história. É o padrão. |
| **Irônico** | Humor seco sobre as suas decisões. |
| **Épico** | Um bardo que trata tudo como lenda. |
| **Documentário** | Observa você como um animal em seu habitat. |
| **Suspense** | Sombrio e tenso. |
| **Tranquilo** | Um amigo assistindo do sofá. |
| **Professor** | Dá uma dica prática por fala, conforme a cena: perigo, fome, noite, próximo passo. |
| **Personalizado** | Você descreve o estilo em uma frase. |

Acha que ele fala demais ou de menos? Mude o **Ritmo** (de **Contemplativo** a **Falante**) e o **Intervalo**.

### Crie sua personalidade

Cada arquivo `.json` da pasta de personalidades vira uma opção no botão **Tom**. O mod já cria um exemplo, `pirata.json`.

1. Na aba **Narrador**, clique em **Abrir personalidades**. O botão some quando o Tom é **Personalizado**; escolha outro tom para vê-lo.
2. Copie `pirata.json`, mude os textos e salve.
3. No jogo, clique em **Recarregar** e escolha a personalidade no botão **Tom**.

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
| `prompt` | **Obrigatório.** Quem é o narrador e como ele fala. Até 4000 caracteres. |
| `name` | Nome mostrado no jogo, com até 40 caracteres. Sem ele, vale o nome do arquivo. |
| `catchphrases` | Bordões, usados de vez em quando. |
| `avoid` | O que ele não deve dizer. |
| `examples` | Falas de exemplo, para imitar o estilo. |
| `voices` | Voz para cada motor. Vale só enquanto a personalidade está ativa. |
| `speed` | Velocidade da fala, de `0.6` a `1.8`. |

As listas aceitam até 12 itens de 300 caracteres. Se um arquivo tiver erro, a tela mostra qual é e o motivo, e os outros continuam funcionando. Para compartilhar, basta enviar o arquivo: ele não contém chaves nem muda outras configurações.

## Comandos

Quase tudo está na tela da tecla **J**. No dia a dia, estes são os mais úteis:

| Comando | O que faz |
| :--- | :--- |
| `/narrator ask <pergunta>` | Pergunta algo ao narrador sem usar o chat público. |
| `/narrator pause` e `/narrator resume` | Pausa e retoma a narração. |
| `/narrator tone <nome>` | Troca o tom ou a personalidade. |
| `/narrator say <texto>` | Faz o narrador falar exatamente esse texto. |
| `/narrator memory clear` | Apaga o que ele lembra deste mundo. |
| `/narrator status` | Mostra se está tudo conectado. |

Ele também responde se você disser "Joe" ou "narrador" no chat, mas aí os outros jogadores veem a mensagem. Para pausar com uma tecla, defina o atalho em **Opções → Controles**.

<details>
<summary>Todos os outros comandos</summary>

| Comando | O que faz |
| :--- | :--- |
| `/narrator config` | Abre a tela de configuração. |
| `/narrator help` | Lista os comandos no jogo. |
| `/narrator test` | Pede uma fala agora, com a cena atual. |
| `/narrator tone custom <descrição>` | Define um tom escrito por você. Os tons prontos são `chronicle`, `ironic`, `epic`, `documentary`, `tense`, `chill` e `teacher`. |
| `/narrator mode <ritmo>` | `organic`, `minimal`, `dynamic`, `chatty` ou `events_only`. |
| `/narrator length <tamanho>` | `auto`, `short`, `medium`, `long` ou `varied`. |
| `/narrator silence <on\|off>` | Silêncio inteligente quando nada interessante acontece. |
| `/narrator subtitles <on\|off>` | Legendas na tela. |
| `/narrator spacing <segundos>` | Tempo entre as falas. |
| `/narrator variance <segundos>` | Variação aleatória desse tempo. |
| `/narrator apikey <chave\|status\|clear>` | Chave do provedor de IA atual. Prefira a tela, onde a chave fica escondida. |
| `/narrator model <modelo>` | Modelo de IA que escreve as falas. |
| `/narrator tts <motor>` | `kokoro`, `piper`, `gemini`, `openai`, `elevenlabs` ou `off`. |
| `/narrator voice <voz>` | Voz do motor atual. |
| `/narrator volume <0-100>` | Volume da narração. |
| `/narrator ttskey <provedor> <chave\|status\|clear>` | Chave da voz online (`gemini`, `openai` ou `elevenlabs`). |
| `/narrator ttsmodel <modelo\|default>` | Modelo da voz online. |
| `/narrator bridge <status\|start\|stop\|restart>` | Controla o Bridge, o programa que fala com a IA e toca a voz. |
| `/narrator bridge autostart <on\|off>` | Inicia o Bridge junto com o jogo. |
| `/narrator bridge path <pasta>` | Usa um Bridge de outra pasta (para desenvolvimento). |

</details>

## Usar outra IA

O Gemini é o caminho mais simples, mas o provedor **Tipo OpenAI**, na aba **IA**, aceita qualquer serviço compatível. Preencha o nome do modelo e o endereço:

| Serviço | Endereço da API |
| :--- | :--- |
| OpenAI | *(deixe vazio)* |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Groq | `https://api.groq.com/openai/v1` |
| Ollama, no seu PC e sem chave | `http://127.0.0.1:11434/v1` |
| LM Studio, no seu PC e sem chave | `http://127.0.0.1:1234/v1` |

## Privacidade

- **O que sai do seu PC:** para criar cada fala, o mod envia ao serviço de IA um resumo da cena. Ele inclui seu nome ou apelido, mensagens recentes do chat e os nomes de jogadores próximos. As vozes online recebem o texto da fala.
- **Para não enviar nada:** use Ollama ou LM Studio com a voz local.
- **Suas chaves** ficam no seu computador e vão só para o serviço que você configurou. Nunca passam pelo servidor do jogo.
- **Seus dados** (chaves, vozes e memória) ficam em `%LOCALAPPDATA%\NarratorJoe`. Eles valem para todas as suas instalações e continuam lá quando você atualiza o mod.

## Problemas comuns

A parte de baixo da tela **J** costuma dizer o que está errado.

| Problema | O que fazer |
| :--- | :--- |
| "Bridge desligado" | Aba **Sistema** → **Reiniciar Bridge**. Se não resolver, veja se o antivírus bloqueou `narratorjoe-bridge.exe`, que não tem assinatura digital. |
| "Este .jar não inclui o Bridge" | Você baixou o arquivo menor. Use o que termina em `windows-x64.jar`. |
| Tem legenda, mas não tem som | Aba **Voz**: baixe a voz local ou salve a chave da voz online. Confira também o volume. |
| Erro `429` ou `RESOURCE_EXHAUSTED` | A cota gratuita acabou. Espere ela renovar ou troque o **Modelo** na aba **IA**. Veja os [limites do Gemini](https://ai.google.dev/gemini-api/docs/rate-limits). |
| Ele lembra de um mundo que apaguei | O novo tem o mesmo nome do antigo. Use **Apagar memória** na aba **Narrador**. |

Vai [relatar um problema](https://github.com/Luca-Vieira/NarratorJoe/issues)? Anexe `%LOCALAPPDATA%\NarratorJoe\bridge.log` e `.minecraft\logs\latest.log`. **Não envie a pasta `NarratorJoe` inteira:** suas chaves ficam nela.

## Para desenvolvedores

Compilação, arquitetura e testes estão em [docs/DESENVOLVIMENTO.md](docs/DESENVOLVIMENTO.md). Linux e macOS estão previstos no código, mas ainda não foram testados.

## Licença

O código é [MIT](LICENSE). O executável do Bridge inclui componentes GPL (espeak-ng, phonemizer e piper-tts), por isso ele, como um todo, é distribuído sob **GPL-3.0-or-later**. Veja os [avisos de terceiros](bridge/packaging/THIRD_PARTY_NOTICES.md).
