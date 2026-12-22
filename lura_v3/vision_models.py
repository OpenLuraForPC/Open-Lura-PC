"""Хто вміє бачити зображення.

Список моделей, здатних прийняти картинку, — приблизний (постачальники додають нові моделі
часто), тому працюємо за двома ознаками: точна відома назва та сімейство в назві.

Позначка «👁» у налаштуваннях каже: ця модель бачить сама, тож її не треба просити
окремо описувати картинку.
"""
from __future__ import annotations

import re

EYE = "👁"

# Точні префікси/назви — модель точно приймає зображення.
_EXACT = {
    # OpenAI
    "gpt-4o": True, "gpt-4o-mini": True, "gpt-4.1": True, "gpt-4.1-mini": True, "gpt-4.1-nano": True,
    "gpt-4-turbo": True, "gpt-4-vision-preview": True, "gpt-5": True, "gpt-5-mini": True,
    "gpt-5-nano": True, "o1": True, "o3": True, "o3-mini": True, "o4-mini": True,
    "chatgpt-4o-latest": True, "computer-use-preview": True,
    # Anthropic
    "claude-3-opus": True, "claude-3-sonnet": True, "claude-3-haiku": True,
    "claude-3-5-sonnet": True, "claude-3-5-haiku": True, "claude-3-7-sonnet": True,
    "claude-sonnet-4": True, "claude-opus-4": True, "claude-haiku-4": True,
    # Groq / Mistral
    "llama-3.2-11b-vision": True, "llama-3.2-90b-vision": True,
    "pixtral-12b": True, "pixtral-large-latest": True, "mistral-small-3.1-24b": True,
}

# Сімейства в назві — модель приймає зображення (OpenRouter, Groq, локальні списки).
_FAMILY = [
    "gemini", "gpt-4o", "gpt-4.1", "gpt-4-turbo", "gpt-4-vision", "gpt-5", "o3", "o4-mini",
    "claude-3", "claude-4", "claude-sonnet-4", "claude-opus-4", "claude-haiku-4", "claude-3-5", "claude-3-7",
    "vision", "llava", "pixtral", "qwen-vl", "qwen2-vl", "qwen2.5-vl", "qwen3-vl",
    "internvl", "gemma-3", "glm-4v", "glm-4.1v", "minicpm-v", "phi-3.5-vision", "phi-4-multimodal",
    "llama-3.2-vision", "llama-4", "mllama", "moondream", "idefics", "kimi-vl", "ernie-vl",
    "hunyuan-vision", "step-2-vision", "nova-lite", "nova-pro", "deepseek-ocr", "pixtral-large",
]

# Моделі, які НЕ бачать, навіть якщо назва схожа.
_NEVER = [
    "embedding", "text-bison", "code-bison", "aqa", "imagen", "veo", "omni-moderation",
    "whisper", "tts", "dall-e", "stable-diffusion", "sdxl", "flux", "moderation",
    "deepseek-chat", "deepseek-coder", "deepseek-r1", "text-embedding", "rerank",
    "gemma-2", "gemma-1", "llama-3.1", "llama-3.2-11b", "llama-3.2-1b", "llama-3.2-3b",
]


def _norm(model: str) -> str:
    m = str(model or "").strip().lower()
    m = re.sub(r"^(models/|openrouter/|google/|openai/|anthropic/|meta-llama/|qwen/|mistralai/)", "", m)
    m = re.sub(r"[:@].*$", "", m)
    return m


def is_vision_model(model: str, service: str = "") -> bool:
    """Чи може модель прийняти зображення."""
    m = _norm(model)
    if not m:
        return False
    svc = str(service or "").lower()

    # 1) точно не бачать
    if any(bad in m for bad in ("embedding", "moderation", "whisper", "tts", "dall-e", "aqa",
                                "imagen", "veo", "text-bison", "code-bison")):
        return False

    # 2) явна ознака моделі зору («…-vision…», «…-vl…», «…multimodal…»)
    if "vision" in m or "-vl" in m or "vl-" in m or "multimodal" in m:
        return True

    # 3) правила сервісу
    if svc == "google" or m.startswith("gemini"):
        return m.startswith("gemini")
    if svc == "anthropic" or m.startswith("claude"):
        if m.startswith("claude-2") or m.startswith("claude-instant"):
            return False
        return (m.startswith("claude-3") or m.startswith("claude-4")
                or "claude-sonnet-4" in m or "claude-opus-4" in m or "claude-haiku-4" in m)
    if svc == "deepseek":
        return False

    # 4) загальні правила
    if any(bad in m for bad in _NEVER):
        return False
    if m in _EXACT:
        return True
    for fam in _FAMILY:
        if fam in m:
            return True
    return False


def mark(model: str, service: str = "") -> str:
    """Назва моделі з позначкою «👁», якщо вона бачить."""
    m = str(model or "").strip()
    if not m:
        return m
    return m + " " + EYE if is_vision_model(m, service) else m


def unmark(text: str) -> str:
    """Прибирає позначку «👁» із назви (просто на всяк випадок)."""
    return re.sub(r"\s*" + EYE + r"\s*$", "", str(text or "")).strip()
