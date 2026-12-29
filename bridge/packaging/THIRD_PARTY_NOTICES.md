# Avisos de terceiros — NarratorJoe Bridge

O código do NarratorJoe é MIT. O executável do Bridge, porém, empacota componentes de terceiros
com licenças próprias. Entre eles há componentes **GPL-3.0**; por isso o executável, *como um todo*,
é distribuído nos termos da **GPL-3.0-or-later**. O código-fonte correspondente está em
<https://github.com/Luca-Vieira/NarratorJoe> e nos projetos listados abaixo.

| Componente | Licença | Origem |
| :--- | :--- | :--- |
| espeak-ng (via `espeakng-loader` e `piper-tts`) | GPL-3.0-or-later | <https://github.com/espeak-ng/espeak-ng> |
| `phonemizer` | GPL-3.0 | <https://github.com/bootphon/phonemizer> |
| `piper-tts` | GPL-3.0-or-later | <https://github.com/OHF-Voice/piper1-gpl> |
| `kokoro-onnx` | MIT | <https://github.com/thewh1teagle/kokoro-onnx> |
| ONNX Runtime | MIT | <https://github.com/microsoft/onnxruntime> |
| `google-genai` | Apache-2.0 | <https://github.com/googleapis/python-genai> |
| NumPy, websockets, SoundFile | BSD-3-Clause | PyPI |
| libsndfile (via SoundFile) | LGPL-2.1 | <https://github.com/libsndfile/libsndfile> |
| PortAudio / `sounddevice` | MIT | <https://github.com/spatialaudio/python-sounddevice> |
| Pydantic, Loguru | MIT | PyPI |
| `requests` | Apache-2.0 | PyPI |
| Python | PSF-2.0 | <https://www.python.org> |

Os modelos de voz não fazem parte do executável; são baixados pelo jogador:
Kokoro-82M (Apache-2.0) e a voz `pt_BR-faber-medium` do Piper (ver o MODEL_CARD em
<https://huggingface.co/rhasspy/piper-voices>).
