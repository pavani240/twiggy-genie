"""Streaming call to any OpenAI-compatible chat API (Gemini by default)."""
import asyncio
import json
import os

import httpx

BASE = os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
# Used when the first model is busy or slow. Set it to "" to turn this off.
FALLBACK = os.getenv("LLM_FALLBACK_MODEL", "gemini-3.8-flash")


class LLMError(Exception):
    pass


async def stream(messages: list, tools: list):
    """Yields ("text", piece) while streaming, then ("end", (message, usage))."""
    key = os.getenv("LLM_API_KEY") or os.getenv("GEMINI_API_KEY", "")
    body = {"messages": messages, "tools": tools, "stream": True,
            "stream_options": {"include_usage": True}}
    text, calls, usage = "", [], {}
    models = [m for m in (MODEL, FALLBACK) if m]
    attempts = models * 2  # first, backup, first, backup
    async with httpx.AsyncClient(timeout=30) as http:
        for attempt, model in enumerate(attempts):
            last = attempt == len(attempts) - 1
            if attempt == len(models):
                await asyncio.sleep(3)  # every model failed once: pause, then retry
            try:
                async with http.stream("POST", f"{BASE}/chat/completions",
                                       json={**body, "model": model},
                                       headers={"Authorization": f"Bearer {key}"}) as r:
                    if r.status_code in (429, 500, 503) and not last:
                        continue  # busy or rate limited
                    if r.status_code != 200:
                        detail = (await r.aread()).decode(errors="replace")[:300]
                        raise LLMError(f"Model API returned {r.status_code}: {detail}")
                    async for line in r.aiter_lines():
                        if not line.startswith("data:") or line.endswith("[DONE]"):
                            continue
                        chunk = json.loads(line[5:])
                        usage = chunk.get("usage") or usage
                        for choice in chunk.get("choices", []):
                            delta = choice.get("delta", {})
                            if delta.get("content"):
                                text += delta["content"]
                                yield "text", delta["content"]
                            for part in delta.get("tool_calls") or []:
                                _merge(calls, part)
                break
            except httpx.TransportError as e:  # timeouts and dropped connections
                # Retrying after part of a reply arrived would repeat it.
                if text or calls or last:
                    raise LLMError(f"Model API unreachable: {type(e).__name__}") from e
    message = {"role": "assistant", "content": text}
    if calls:
        for i, c in enumerate(calls):
            c.pop("index", None)
            c["id"] = c.get("id") or f"call_{i}"
        message["tool_calls"] = calls
    yield "end", (message, usage)


def _merge(calls: list, part: dict):
    """Tool calls arrive in pieces. Some providers omit `index`, so also use `id`."""
    index, call_id = part.get("index"), part.get("id")
    target = None
    for c in calls:
        if (index is not None and c.get("index") == index) or \
           (index is None and (not call_id or c.get("id") == call_id)):
            target = c
    if target is None:
        target = {"index": index, "type": "function",
                  "function": {"name": "", "arguments": ""}}
        calls.append(target)
    if call_id:
        target["id"] = call_id
    if part.get("extra_content"):  # Gemini's thought signature: must be sent back
        target["extra_content"] = part["extra_content"]
    function = part.get("function") or {}
    if function.get("name"):
        target["function"]["name"] = function["name"]
    target["function"]["arguments"] += function.get("arguments") or ""
