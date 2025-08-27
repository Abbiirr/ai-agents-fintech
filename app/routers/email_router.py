import json
from typing import Iterator
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from sse_starlette.sse import EventSourceResponse

from app.schemas.email_request import EmailRequest
from app.schemas.email_draft_out import EmailDraftOut
from app.agents.email_agent import (
    draft_email_with_ollama,
    stream_email_with_ollama,
    _coerce_model_email,
)

router = APIRouter(prefix="/v1/email", tags=["email"])

@router.post("/draft", response_model=EmailDraftOut, summary="Draft a profile-completion email")
def draft_email(req: EmailRequest) -> EmailDraftOut:
    print(req)
    try:
        items_payload = [fi.model_dump() for fi in req.items]
        kwargs = dict(items=items_payload, customer_name=req.customer_name, portal_link=req.portal_link)
        if req.model is not None:
            kwargs["model"] = req.model
        result = draft_email_with_ollama(**kwargs)
        print(result)
        return EmailDraftOut(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to draft email: {e}")

@router.post("/draft/stream", summary="Stream a profile-completion email (normalized JSON once)")
def draft_email_stream(req: EmailRequest):
    try:
        items_payload = [fi.model_dump() for fi in req.items]
        kwargs = dict(items=items_payload, customer_name=req.customer_name, portal_link=req.portal_link)
        if req.model is not None:
            kwargs["model"] = req.model

        def generator() -> Iterator[str]:
            buf = []
            for chunk in stream_email_with_ollama(**kwargs):
                buf.append(chunk)
                joined = "".join(buf).strip()
                try:
                    parsed = json.loads(joined)
                    if isinstance(parsed, dict):
                        out = _coerce_model_email(parsed, req.customer_name, req.portal_link).model_dump_json()
                        yield out
                        return
                except Exception:
                    pass
            raw = "".join(buf).strip()
            out = EmailDraftOut(subject="Your profile information for loan review", body=raw).model_dump_json()
            yield out

        return StreamingResponse(generator(), media_type="application/json")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to stream email: {e}")

@router.post("/draft/sse", summary="SSE stream (deltas + final normalized JSON)")
async def draft_email_sse(req: EmailRequest):
    items_payload = [fi.model_dump() for fi in req.items]
    kwargs = dict(items=items_payload, customer_name=req.customer_name, portal_link=req.portal_link)
    if req.model is not None:
        kwargs["model"] = req.model

    async def event_gen():
        buf = []
        # plain deltas
        for chunk in stream_email_with_ollama(**kwargs):
            buf.append(chunk)
            print(chunk)
            yield {"event": "delta", "data": chunk}
        # final normalized object
        joined = "".join(buf).strip()
        try:
            parsed = json.loads(joined)
            out = _coerce_model_email(parsed, req.customer_name, req.portal_link).model_dump()
        except Exception:
            out = EmailDraftOut(subject="Your profile information for loan review", body=joined).model_dump()
        yield {"event": "final", "data": json.dumps(out)}
        yield {"event": "done", "data": ""}

    return EventSourceResponse(event_gen())
