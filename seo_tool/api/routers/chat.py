"""Chat endpoints — conversational SEO assistant via the SEOBrain."""

import json
from typing import Annotated, Any, AsyncGenerator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from seo_tool.api.deps import get_brain
from seo_tool.api.schemas import ChatRequest, ChatResponse
from seo_tool.brain.seo_brain import SEOBrain

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _extract_last_text(history: list[dict[str, Any]]) -> str:
    """Pull the last assistant text block out of the message history."""
    for msg in reversed(history):
        if msg.get("role") != "assistant":
            continue
        content = msg.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    return block.get("text", "")
                # Anthropic SDK objects
                if hasattr(block, "type") and block.type == "text":
                    return block.text
    return ""


def _serialise_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Anthropic SDK objects in history to plain dicts for JSON serialisation."""
    out = []
    for msg in history:
        role = msg.get("role", "")
        content = msg.get("content", "")
        if isinstance(content, list):
            blocks = []
            for block in content:
                if isinstance(block, dict):
                    blocks.append(block)
                elif hasattr(block, "model_dump"):
                    blocks.append(block.model_dump())
                else:
                    blocks.append({"type": getattr(block, "type", "text"), "text": getattr(block, "text", str(block))})
            out.append({"role": role, "content": blocks})
        else:
            out.append({"role": role, "content": content})
    return out


@router.post("", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    brain: Annotated[SEOBrain, Depends(get_brain)],
) -> ChatResponse:
    """Single conversational turn. Returns the assistant reply and updated history."""
    raw_history = [{"role": m.role, "content": m.content} for m in body.history]
    updated_history = await brain.chat(
        domain=body.domain,
        user_message=body.message,
        history=raw_history,
    )
    response_text = _extract_last_text(updated_history)
    return ChatResponse(
        response=response_text,
        history=_serialise_history(updated_history),
    )


async def _sse_tokens(text: str) -> AsyncGenerator[str, None]:
    """Yield the response as SSE events, word by word, to simulate streaming."""
    words = text.split(" ")
    for i, word in enumerate(words):
        chunk = word if i == 0 else " " + word
        yield f"data: {json.dumps({'token': chunk})}\n\n"
    yield "data: [DONE]\n\n"


@router.get("/stream")
async def chat_stream(
    domain: str,
    message: str,
    brain: Annotated[SEOBrain, Depends(get_brain)],
) -> StreamingResponse:
    """SSE streaming chat — GET with query params domain + message."""
    updated_history = await brain.chat(domain=domain, user_message=message, history=None)
    response_text = _extract_last_text(updated_history)

    return StreamingResponse(
        _sse_tokens(response_text),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
