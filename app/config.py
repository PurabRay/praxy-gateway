"""All configuration in one place, read from environment variables."""
import os

# --- Rate limiting ---
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "20"))          # requests per user per day
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# --- LLM provider (OpenAI-compatible API; Groq by default) ---
LLM_API_URL = os.getenv("LLM_API_URL", "https://api.groq.com/openai/v1/chat/completions")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.1-8b-instant")

# --- Timeouts (seconds) ---
LLM_CONNECT_TIMEOUT = float(os.getenv("LLM_CONNECT_TIMEOUT", "5"))
LLM_READ_TIMEOUT = float(os.getenv("LLM_READ_TIMEOUT", "15"))   # max silence between chunks
REDIS_TIMEOUT = float(os.getenv("REDIS_TIMEOUT", "0.5"))        # keep small: Redis must never block chat

# --- Fallback message when the LLM fails ---
FALLBACK_MESSAGE = os.getenv(
    "FALLBACK_MESSAGE",
    "Sorry, I'm having trouble answering right now. Please try again in a moment.",
)
