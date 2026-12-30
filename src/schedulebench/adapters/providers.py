"""
Concrete adapters. Each one wraps a provider's API behind the same
generate() call so run.py never branches on model type.

All of them use plain HTTP via `requests` rather than each vendor's SDK.
Reason: one dependency instead of three, no SDK version conflicts inside
the container, and the request shapes are stable enough that this is
less maintenance than keeping three SDKs pinned.
"""

import json
import time

import requests

from schedulebench.adapters.base import ModelAdapter

TIMEOUT = 900          # seconds per request; long reasoning responses
RETRIES = 8            # transport failures only, never on content
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}


def post(url, headers, payload):
    """POST with retries on transport errors and transient HTTP statuses.
    A response that arrives is never retried, whatever it contains: the
    sample is zero-shot. Returns (json, number_of_attempts)."""
    for attempt in range(1, RETRIES + 1):
        try:
            resp = requests.post(url, headers=headers, json=payload,
                                 timeout=TIMEOUT)
        except (requests.ConnectionError, requests.Timeout):
            if attempt == RETRIES:
                raise
        else:
            if resp.status_code not in RETRY_STATUS or attempt == RETRIES:
                resp.raise_for_status()
                return resp.json(), attempt
            # rate limits: wait as long as the server asks, if it says
            wait = resp.headers.get("Retry-After", "")
            if wait.isdigit():
                time.sleep(min(300, int(wait)))
                continue
        time.sleep(min(120, 5 * 2 ** (attempt - 1)))
    raise RuntimeError("unreachable")


def post_stream(url, headers, payload):
    """Chat-completions POST with server-sent events: the response arrives
    in chunks, so a long-thinking model never leaves the connection silent
    long enough for a gateway to time it out (HF router returned 504 for
    Kimi K3 without streaming). Same retry policy as post(). Returns
    (text, finish_reason, usage, served_model, attempts)."""
    for attempt in range(1, RETRIES + 1):
        try:
            with requests.post(url, headers=headers, json=payload, stream=True,
                               timeout=(30, TIMEOUT)) as resp:
                if resp.status_code in RETRY_STATUS and attempt < RETRIES:
                    wait = resp.headers.get("Retry-After", "")
                    time.sleep(min(300, int(wait)) if wait.isdigit()
                               else min(120, 5 * 2 ** (attempt - 1)))
                    continue
                resp.raise_for_status()
                parts, finish, usage, model = [], None, None, None
                for raw in resp.iter_lines(decode_unicode=True):
                    if not raw or not raw.startswith("data:"):
                        continue
                    data = raw[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    model = chunk.get("model") or model
                    usage = chunk.get("usage") or usage
                    for choice in chunk.get("choices") or []:
                        parts.append((choice.get("delta") or {}).get("content") or "")
                        finish = choice.get("finish_reason") or finish
                return "".join(parts), finish, usage, model, attempt
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError):
            if attempt == RETRIES:
                raise
            time.sleep(min(120, 5 * 2 ** (attempt - 1)))
    raise RuntimeError("unreachable")


def post_stream_anthropic(url, headers, payload):
    """Messages API with server-sent events, for responses too long to wait
    for in one non-streaming request (Opus at 128k output tokens). Same
    retry policy as post(). Returns (data, attempts), where data has the
    shape of a non-streaming response: content (text blocks), stop_reason,
    stop_details, model, usage."""
    for attempt in range(1, RETRIES + 1):
        try:
            with requests.post(url, headers=headers, json=payload, stream=True,
                               timeout=(30, TIMEOUT)) as resp:
                if resp.status_code in RETRY_STATUS and attempt < RETRIES:
                    wait = resp.headers.get("Retry-After", "")
                    time.sleep(min(300, int(wait)) if wait.isdigit()
                               else min(120, 5 * 2 ** (attempt - 1)))
                    continue
                resp.raise_for_status()
                text, usage, model, stop, details = [], {}, None, None, None
                for raw in resp.iter_lines(decode_unicode=True):
                    if not raw or not raw.startswith("data:"):
                        continue
                    ev = json.loads(raw[5:].strip())
                    kind = ev.get("type")
                    if kind == "message_start":
                        msg = ev.get("message") or {}
                        model = msg.get("model")
                        usage.update(msg.get("usage") or {})
                    elif kind == "content_block_delta":
                        delta = ev.get("delta") or {}
                        if delta.get("type") == "text_delta":
                            text.append(delta.get("text", ""))
                    elif kind == "message_delta":
                        delta = ev.get("delta") or {}
                        stop = delta.get("stop_reason") or stop
                        details = delta.get("stop_details") or details
                        usage.update(ev.get("usage") or {})
                    elif kind == "error":
                        raise RuntimeError(f"stream error: {ev.get('error')}")
                return {"content": [{"type": "text", "text": "".join(text)}],
                        "stop_reason": stop, "stop_details": details,
                        "model": model, "usage": usage}, attempt
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError):
            if attempt == RETRIES:
                raise
            time.sleep(min(120, 5 * 2 ** (attempt - 1)))
    raise RuntimeError("unreachable")


class AnthropicAdapter(ModelAdapter):
    provider = "anthropic"
    ENDPOINT = "https://api.anthropic.com/v1/messages"

    def generate(self, prompt, conversation=None):
        messages = list(conversation or [])
        messages.append({"role": "user", "content": prompt})
        payload = {"model": self.model_id, "max_tokens": self.max_tokens,
                   "messages": messages, **self.request}
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        if payload.get("stream"):
            data, tries = post_stream_anthropic(self.ENDPOINT, headers, payload)
        else:
            data, tries = post(self.ENDPOINT, headers, payload)
        # content is a list of blocks; keep the text ones (not thinking)
        text = "".join(b.get("text", "") for b in data.get("content", [])
                       if b.get("type") == "text")
        return text, {"stop_reason": data.get("stop_reason"),
                      "stop_details": data.get("stop_details"),
                      "served_model": data.get("model"),
                      "usage": data.get("usage"), "http_attempts": tries,
                      "request": self.request}


class OpenAIAdapter(ModelAdapter):
    """OpenAI chat completions. Also any OpenAI-compatible endpoint (open
    weight models via Hugging Face Inference Providers, OpenRouter, or a
    vendor's own API): set base_url in models.json."""
    provider = "openai"
    BASE_URL = "https://api.openai.com/v1"
    MAX_TOKENS_FIELD = "max_completion_tokens"
    STREAM = False

    def generate(self, prompt, conversation=None):
        messages = list(conversation or [])
        messages.append({"role": "user", "content": prompt})
        payload = {"model": self.model_id, "messages": messages,
                   self.MAX_TOKENS_FIELD: self.max_tokens, **self.request}
        url = (self.base_url or self.BASE_URL).rstrip("/") + "/chat/completions"
        headers = {"content-type": "application/json"}
        if self.api_key:                # a local server may need none
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.STREAM:
            payload = payload | {"stream": True,
                                 "stream_options": {"include_usage": True}}
            text, finish, usage, model, tries = post_stream(url, headers, payload)
            return text, {"finish_reason": finish, "served_model": model,
                          "usage": usage, "http_attempts": tries,
                          "streamed": True, "request": self.request}
        data, tries = post(url, headers, payload)
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
        return text, {"finish_reason": choice.get("finish_reason"),
                      "served_model": data.get("model"),
                      "usage": data.get("usage"), "http_attempts": tries,
                      "request": self.request}


class OpenAICompatibleAdapter(OpenAIAdapter):
    provider = "openai_compatible"
    MAX_TOKENS_FIELD = "max_tokens"
    STREAM = True

    def generate(self, prompt, conversation=None):
        if not self.base_url:
            raise ValueError("openai_compatible needs base_url in models.json")
        return super().generate(prompt, conversation)


class GeminiAdapter(ModelAdapter):
    provider = "google"

    def generate(self, prompt, conversation=None):
        # Gemini uses "contents" with "parts", and "model" instead of
        # "assistant" for its own turns
        contents = []
        for turn in (conversation or []):
            role = "model" if turn["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": turn["content"]}]})
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        config = {"maxOutputTokens": self.max_tokens,
                  **self.request.get("generationConfig", {})}
        payload = {"contents": contents, "generationConfig": config,
                   **{k: v for k, v in self.request.items()
                      if k != "generationConfig"}}
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{self.model_id}:generateContent")
        data, tries = post(url, {"content-type": "application/json",
                                 "x-goog-api-key": self.api_key}, payload)
        cand = data["candidates"][0]
        text = "".join(p.get("text", "") for p in cand["content"]["parts"]
                       if not p.get("thought"))
        return text, {"finish_reason": cand.get("finishReason"),
                      "served_model": data.get("modelVersion"),
                      "usage": data.get("usageMetadata"),
                      "http_attempts": tries, "request": self.request}


class MockAdapter(ModelAdapter):
    """
    Returns a canned response instead of calling an API. Lets you verify
    the whole container/mount/evaluate/JSON pipeline works before spending
    real API calls. Set model_id to a path inside the container holding a
    saved model response, or leave it as 'mock' for a trivial stub.
    """
    provider = "mock"

    STUB = (
        "```python\n"
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "a = sys.argv[1:]\n"
        "o = {}\n"
        "i = 0\n"
        "while i < len(a):\n"
        "    if a[i] in ('-i', '-e', '-o'):\n"
        "        o[a[i]] = a[i+1]; i += 2\n"
        "    else:\n"
        "        i += 1\n"
        "open(o['-o'], 'w').write('stub\\n')\n"
        "```\n"
    )

    def generate(self, prompt, conversation=None):
        if self.model_id and self.model_id != "mock":
            try:
                with open(self.model_id, encoding="utf-8", errors="replace") as f:
                    return f.read(), {"source": "file", "path": self.model_id}
            except OSError as e:
                return self.STUB, {"source": "stub", "note": str(e)}
        return self.STUB, {"source": "stub"}


ADAPTERS = {
    "anthropic": AnthropicAdapter,
    "openai": OpenAIAdapter,
    "openai_compatible": OpenAICompatibleAdapter,
    "google": GeminiAdapter,
    "mock": MockAdapter,
}


def build_adapter(provider, model_id, api_key, max_tokens=64000,
                  base_url=None, request=None):
    if provider not in ADAPTERS:
        raise ValueError(
            f"unknown provider '{provider}'. known: {sorted(ADAPTERS)}"
        )
    return ADAPTERS[provider](model_id, api_key, max_tokens, base_url,
                              request)
