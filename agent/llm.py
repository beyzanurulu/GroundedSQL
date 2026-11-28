"""Groq LLM ayarı ve token sayacı.

İki rol var:
- planner: soruyu plana çeviren (GroundedSQL) / SQL'i yazan (baseline) model. GROQ_MODEL.
- writer:  sonucu ya da hata mesajını anlatan model. GROQ_WRITER_MODEL.
Groq'ta token/dakika limiti model başına; anlatımı küçük modele vermek büyük modelin
limitini planlamaya bırakıyor. İki ajan da aynı rollerde aynı modelleri kullanır.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_groq import ChatGroq

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_PLANNER = "openai/gpt-oss-120b"
DEFAULT_WRITER = "openai/gpt-oss-20b"


def model_name(role: str = "planner") -> str:
    if role == "writer":
        return os.environ.get("GROQ_WRITER_MODEL", DEFAULT_WRITER)
    return os.environ.get("GROQ_MODEL", DEFAULT_PLANNER)


def chat(role: str = "planner", temperature: float = 0.0) -> ChatGroq:
    if not os.environ.get("GROQ_API_KEY"):
        raise RuntimeError("GROQ_API_KEY yok: proje kökündeki .env dosyasına ekle.")
    kwargs = {}
    effort = os.environ.get("GROQ_REASONING_EFFORT")  # low / medium / high (gpt-oss); boşsa model varsayılanı
    if effort and role == "planner":
        kwargs["reasoning_effort"] = effort
    return ChatGroq(model=model_name(role), temperature=temperature, max_retries=5, timeout=120, **kwargs)


def add_usage(total: dict, message) -> dict:
    """AIMessage.usage_metadata'yı toplam sayaca ekler."""
    usage = getattr(message, "usage_metadata", None) or {}
    for k in ("input_tokens", "output_tokens", "total_tokens"):
        total[k] = total.get(k, 0) + int(usage.get(k, 0) or 0)
    total["llm_calls"] = total.get("llm_calls", 0) + 1
    return total
