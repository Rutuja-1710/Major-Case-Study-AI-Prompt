"""Central configuration. Everything can be overridden with environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("TASK_DB", ROOT / "data" / "tasks.db"))
INBOX_DIR = ROOT / "inbox"
LOG_DIR = ROOT / "logs"
RESULTS_DIR = ROOT / "results"

CATEGORIES = [
    "Development", "Design", "Testing/QA", "Documentation",
    "Meeting/Communication", "Finance/Admin", "Research/Planning", "General",
]
PRIORITIES = ["High", "Medium", "Low"]
STATUSES = ["Pending", "In Progress", "Blocked", "Done"]
PROMPT_VERSIONS = ["V1", "V2", "V3"]
ENGINES = ["offline", "ollama", "gemini", "groq"]

# --- LLM provider settings (free options) ---
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")          # or qwen2.5:7b, llama3.1:8b
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")  # copy exact ID from AI Studio if needed
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "120"))

# --- notification channels (all optional) ---
SMTP_HOST = os.getenv("SMTP_HOST", "")          # e.g. smtp.gmail.com
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")          # Gmail app password
NOTIFY_EMAIL_TO = os.getenv("NOTIFY_EMAIL_TO", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
