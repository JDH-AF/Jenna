# -*- coding: utf-8 -*-
"""Облачные нейросети по API-ключу. Ответ приводится к виду сообщения OpenAI."""
import json
import urllib.error
import urllib.request

PROVIDERS = {  # ключ: (название, адрес, модели)
    "anthropic": ("Claude (Anthropic)", "https://api.anthropic.com/v1",
                  ["claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6", "claude-fable-5-2"]),
    "openai": ("OpenAI", "https://api.openai.com/v1", []),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", []),
    "deepseek": ("DeepSeek", "https://api.deepseek.com/v1", []),
    "custom": ("Другой сервер (как OpenAI)", "", []),
}


def post(url, payload, headers):
    request = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        reason = {401: "ключ не подошёл", 402: "на счёте нет денег", 404: "нет такой модели или адреса",
                  429: "слишком много запросов или кончился лимит"}.get(exc.code, "ошибка сервера")
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"Облачная модель: {reason} (HTTP {exc.code}). {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Нет связи с облачной моделью: {exc.reason}") from None


def to_anthropic(messages, tools):
    system, turns = "", []
    for message in messages:
        role = message.get("role")
        if role == "system":
            system = message["content"]
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": message["tool_call_id"], "content": message["content"]}
            if turns and turns[-1]["role"] == "user" and isinstance(turns[-1]["content"], list):
                turns[-1]["content"].append(block)       # все результаты одним сообщением
            else:
                turns.append({"role": "user", "content": [block]})
        else:
            # ответ с инструментами возвращается без изменений, вместе с блоками размышлений
            turns.append({"role": role, "content": message.get("_blocks") or message["content"]})
    schemas = [{"name": t["function"]["name"], "description": t["function"]["description"],
                "input_schema": t["function"]["parameters"]} for t in tools or []]
    return system, turns, schemas


def chat(cloud, key, messages, tools):
    provider, model = cloud["provider"], cloud["model"]
    base = (cloud.get("base") or PROVIDERS[provider][1]).rstrip("/")
    if provider != "anthropic":
        payload = {"model": model, "messages": messages}     # без лишних настроек: у всех они разные
        if tools:
            payload["tools"] = tools
        data = post(base + "/chat/completions", payload, {"Authorization": "Bearer " + key})
        try:
            return data["choices"][0]["message"]
        except (KeyError, IndexError):
            raise RuntimeError("Сервер ответил в непонятном формате.")
    system, turns, schemas = to_anthropic(messages, tools)
    # temperature и thinking не передаются: новые модели Claude их не принимают
    payload = {"model": model, "max_tokens": 8000, "system": system, "messages": turns}
    if schemas:
        payload["tools"] = schemas
    data = post(base + "/messages", payload, {"x-api-key": key, "anthropic-version": "2023-06-01"})
    if data.get("stop_reason") == "refusal":
        return {"role": "assistant", "content": "С этим помочь не могу."}
    blocks = data.get("content", [])
    calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": b["input"]}}
             for b in blocks if b.get("type") == "tool_use"]
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    return {"role": "assistant", "content": text, "tool_calls": calls, "_blocks": blocks}
