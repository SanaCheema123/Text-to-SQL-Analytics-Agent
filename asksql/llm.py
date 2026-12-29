"""Free AI services (Groq or Google Gemini) through their OpenAI style endpoints."""
import json
import os
import re
import time

import requests

SERVICES = {
    "groq": dict(title="Groq", key="GROQ_API_KEY", url="https://api.groq.com/openai/v1",
                 models=("llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b",
                         "llama-3.1-8b-instant")),
    "gemini": dict(title="Gemini", key="GEMINI_API_KEY", url="https://generativelanguage.googleapis.com/v1beta/openai",
                   models=("gemini-2.5-flash", "gemini-flash-latest", "gemini-2.5-flash-lite", "gemini-2.0-flash")),
}


class LLMError(RuntimeError):
    pass


def available():
    return [s for s, info in SERVICES.items() if os.environ.get(info["key"])]


class Chat:
    _models = {}

    def __init__(self, service, session=None):
        if service not in SERVICES:
            raise LLMError(f"unknown service {service}")
        self.service, self.info = service, SERVICES[service]
        self.key = os.environ.get(self.info["key"], "")
        if not self.key:
            raise LLMError(f"no {self.info['title']} key is saved")
        self.session = session or requests.Session()

    @property
    def name(self):
        return f"{self.info['title']} {self.model()}"

    def headers(self):
        return {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}

    def model(self):
        cached = Chat._models.get((self.service, self.key))
        if cached:
            return cached
        try:
            reply = self.session.get(f"{self.info['url']}/models", headers=self.headers(), timeout=40)
        except requests.RequestException as error:
            raise LLMError(f"{self.info['title']} could not be reached ({error.__class__.__name__})") from None
        if reply.status_code in (400, 401, 403):
            raise LLMError(f"{self.info['title']} rejected the key")
        if not reply.ok:
            raise LLMError(f"{self.info['title']} answered {reply.status_code}")
        names = {str(m.get("id", "")).removeprefix("models/") for m in reply.json().get("data", [])}
        chosen = next((m for m in self.info["models"] if m in names), None)
        if not chosen:
            raise LLMError(f"no suitable {self.info['title']} model is available for this key")
        Chat._models[(self.service, self.key)] = chosen
        return chosen

    def ask_json(self, messages, attempts=4, temperature=0.1):
        body = {"model": self.model(), "temperature": temperature, "messages": messages,
                "response_format": {"type": "json_object"}}
        for attempt in range(attempts):
            try:
                reply = self.session.post(f"{self.info['url']}/chat/completions", headers=self.headers(), json=body,
                                          timeout=90)
            except requests.RequestException as error:
                if attempt == attempts - 1:
                    raise LLMError(f"{self.info['title']} could not be reached ({error.__class__.__name__})") from None
                time.sleep(2 * (attempt + 1))
                continue
            if reply.status_code in (429, 500, 502, 503) and attempt < attempts - 1:
                time.sleep(4 * (attempt + 1))
                continue
            if reply.status_code == 400 and "response_format" in reply.text and "response_format" in body:
                body.pop("response_format")                   # some models do not support JSON mode
                continue
            if reply.status_code in (401, 403):
                raise LLMError(f"{self.info['title']} rejected the key")
            if not reply.ok:
                raise LLMError(f"{self.info['title']} answered {reply.status_code}: {reply.text[:160]}")
            text = reply.json()["choices"][0]["message"].get("content") or ""
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
            start, end = text.find("{"), text.rfind("}")
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                raise LLMError(f"{self.info['title']} did not answer with JSON") from None
        raise LLMError(f"{self.info['title']} is busy, try again in a minute")


def test_key(service):
    try:
        return True, f"the key works ({Chat(service).name})"
    except LLMError as error:
        return False, str(error)
