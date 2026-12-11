"""Thin clients for the free LLM providers. Standard library only (urllib), so nothing extra to install."""
from __future__ import annotations
import json
import re
import time
import urllib.error
import urllib.request

from . import config


class LLMError(Exception):
    pass


def extract_json(text: str):
    """Pull the first JSON object/array out of a model reply (handles ```json fences and chatter)."""
    if text is None:
        raise LLMError("empty reply")
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        i, j = t.find(open_c), t.rfind(close_c)
        if i != -1 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError("reply was not valid JSON: " + t[:120].replace("\n", " "))


def _post(url: str, payload: dict, headers: dict | None = None, retries: int = 3) -> dict:
    data = json.dumps(payload).encode()
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    delay = 6
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="ignore")[:300]
            if e.code in (429, 503) and attempt < retries - 1:   # free-tier rate limit: wait and retry
                time.sleep(delay)
                delay *= 2
                continue
            raise LLMError(f"HTTP {e.code}: {body}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise LLMError(f"cannot reach {url.split('/')[2]}: {e}")
    raise LLMError("too many retries")


class LLMClient:
    def __init__(self, provider: str, model: str | None = None, api_key: str | None = None):
        self.provider = provider
        self.api_key = api_key
        self.model = model or {"ollama": config.OLLAMA_MODEL, "gemini": config.GEMINI_MODEL, "groq": config.GROQ_MODEL}[provider]
        if provider == "gemini":
            self.api_key = api_key or config.GEMINI_API_KEY
        if provider == "groq":
            self.api_key = api_key or config.GROQ_API_KEY
        if provider in ("gemini", "groq") and not self.api_key:
            raise LLMError(f"{provider} needs an API key (set {provider.upper()}_API_KEY or paste it in the sidebar)")
        self.calls = 0

    def complete(self, prompt: str, system: str = "") -> str:
        self.calls += 1
        if self.provider == "ollama":
            msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
            out = _post(f"{config.OLLAMA_URL}/api/chat", {"model": self.model, "messages": msgs, "stream": False,
                                                           "format": "json", "options": {"temperature": 0.1}})
            return out["message"]["content"]
        if self.provider == "gemini":
            payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}}
            if system:
                payload["systemInstruction"] = {"parts": [{"text": system}]}
            out = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent", payload,
                        {"x-goog-api-key": self.api_key})
            try:
                return out["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError):
                raise LLMError("Gemini returned no text: " + json.dumps(out)[:200])
        if self.provider == "groq":
            msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
            out = _post("https://api.groq.com/openai/v1/chat/completions",
                        {"model": self.model, "messages": msgs, "temperature": 0.1, "response_format": {"type": "json_object"}},
                        {"Authorization": f"Bearer {self.api_key}"})
            return out["choices"][0]["message"]["content"]
        raise LLMError(f"unknown provider {self.provider}")

    def complete_json(self, prompt: str, system: str = ""):
        """Call the model and parse JSON; retry once with a stricter reminder if parsing fails."""
        raw = self.complete(prompt, system)
        try:
            return extract_json(raw), raw
        except LLMError:
            raw = self.complete(prompt + "\n\nIMPORTANT: reply with valid JSON only, no explanation.", system)
            return extract_json(raw), raw
