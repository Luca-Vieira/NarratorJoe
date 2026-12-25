from narrator_bridge.llm.base import SentenceChunker


def test_sentence_chunker_streams_complete_sentences_and_preserves_decimals():
    chunker = SentenceChunker(min_chars=15)
    out = []
    tokens = [
        "O creeper está a 3.5",
        " metros atrás de você! ",
        "Corra para o túnel ",
        "antes que tudo vá pelos ares.",
    ]
    for tok in tokens:
        out.extend(chunker.feed(tok))
    tail = chunker.flush()
    if tail:
        out.append(tail)

    assert out == [
        "O creeper está a 3.5 metros atrás de você!",
        "Corra para o túnel antes que tudo vá pelos ares.",
    ]


def test_sentence_chunker_strips_markdown_artifacts():
    chunker = SentenceChunker(min_chars=10)
    out = chunker.feed("*Atenção!* Um `esqueleto` apareceu. ")
    tail = chunker.flush()
    if tail:
        out.append(tail)
    joined = " ".join(out)
    assert "*" not in joined
    assert "`" not in joined
