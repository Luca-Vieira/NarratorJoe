from narrator_bridge.llm.gemini_provider import GeminiStreamingProvider, _is_gemma, _needs_v1beta


def test_gemma_model_detection_and_inline_prompt_request():
    assert _is_gemma("gemma-4-31b-it") is True
    assert _is_gemma("gemma-3-12b-it") is True
    assert _is_gemma("gemini-3.5-flash-lite") is False
    assert _needs_v1beta("gemma-4-31b-it") is True

    provider = GeminiStreamingProvider(api_key="test-key", model="gemma-4-31b-it")
    contents, cfg = provider._build_request("Seja irônico.", "Jogador achou diamante.", "gemma-4-31b-it")
    assert "Seja irônico." in contents
    assert "Jogador achou diamante." in contents
    assert cfg.system_instruction is None
    assert cfg.thinking_config is None


def test_gemini_flash_lite_uses_system_instruction_and_minimal_thinking():
    provider = GeminiStreamingProvider(api_key="test-key", model="gemini-3.5-flash-lite")
    contents, cfg = provider._build_request("Seja épico.", "Cena atual.", "gemini-3.5-flash-lite")
    assert contents == "Cena atual."
    assert cfg.system_instruction == "Seja épico."
    assert cfg.thinking_config is not None
