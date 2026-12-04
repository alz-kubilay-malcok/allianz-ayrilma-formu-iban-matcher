import json
import re

from openai import AsyncOpenAI

from core.config import API_BASE_URL, API_KEY, MODEL_NAME
from core.logging import log

_client = None


def get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(base_url=API_BASE_URL, api_key=API_KEY or "not-set")
    return _client


def extract_json_from_text(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
    except Exception:
        pass
    return {"error": "json_parsing_failed", "raw": (text or "")[:500]}


async def send_ai_req_async(system_prompt, user_prompt, content, schema, model_name=None):
    try:
        response = await get_client().chat.completions.create(
            model=model_name or MODEL_NAME,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=2048,
            temperature=0,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "schema1",
                    "schema": schema,
                    "strict": True,
                },
            },
        )
        raw_content = response.choices[0].message.content
        log("info", None, "VLM raw output: %s", raw_content)
        return extract_json_from_text(raw_content)
    except Exception as exc:
        return {"error": "api_call_failed", "reason": str(exc)}
