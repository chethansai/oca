from fastapi import FastAPI
import requests
import json
import uuid

app = FastAPI()

# OCA Proxy endpoint
OCA_PROXY = "http://localhost:8669/v1/responses"


def _convert_content_part(part: dict) -> dict:
    part_type = part.get("type")
    if part_type == "text":
        return {
            "type": "input_text",
            "text": part.get("text", "")
        }
    if part_type == "image_url":
        image = part.get("image_url", {})
        return {
            "type": "input_image",
            "image_url": image.get("url", "")
        }
    return {
        "type": "input_text",
        "text": json.dumps(part, ensure_ascii=False)
    }


def _convert_messages(messages: list) -> list:
    converted = []
    for message in messages:
        role = message.get("role", "user")
        content = message.get("content", "")
        if isinstance(content, list):
            parts = [_convert_content_part(part) for part in content]
        else:
            parts = [{"type": "input_text", "text": str(content)}]
        converted.append({
            "role": role,
            "content": parts
        })
    return converted


@app.post("/v1/chat/completions")
async def chat_completions(body: dict):

    model = body.get("model", "oca/gpt-4.1")

    messages = body.get("messages", [])

    payload = {
        "model": model,
        "input": _convert_messages(messages)
    }

    # send request to OCA proxy
    r = requests.post(OCA_PROXY, json=payload, stream=True)

    text = ""

    # parse SSE streaming response
    for line in r.iter_lines():
        if not line:
            continue

        line = line.decode()

        if not line.startswith("data:"):
            continue

        data = line[5:].strip()

        if data == "[DONE]":
            break

        try:
            chunk = json.loads(data)
            delta = chunk["choices"][0]["delta"].get("content")

            if delta:
                text += delta

        except Exception:
            pass

    # try to parse JSON outputs (important for browser agents)
    parsed_content = text
    try:
        parsed_content = json.loads(text)
    except:
        pass

    # return OpenAI-compatible response
    return {
        "id": "chatcmpl-" + str(uuid.uuid4()),
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": parsed_content
                },
                "finish_reason": "stop"
            }
        ],
        "usage": {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0
        }
    }