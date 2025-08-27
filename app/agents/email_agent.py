from typing import List, Dict, Any, Tuple, Iterator
import json
from ollama import Client

from app.rules.email_rules import build_messages
from app.schemas.email_draft_out import EmailDraftOut
import re
import json
from typing import Optional

MODEL_NAME = "gpt-oss:20b"

def _parse_llm_json(text: str) -> Optional[dict]:
    """
    Return a dict parsed from LLM output that may include markdown fences or extra text.
    Strategy:
      1) Try to extract from ```json ... ``` or ``` ... ``` blocks.
      2) Try to parse the whole text.
      3) Scan for the first balanced {...} object and parse that.
    """
    s = text.strip()

    # 1) Extract from fenced code blocks first
    fence_pattern = re.compile(r"```(?:json|JSON)?\s*([\s\S]*?)\s*```", re.IGNORECASE)
    for m in fence_pattern.finditer(s):
        candidate = m.group(1).strip()
        try:
            return json.loads(candidate)
        except Exception:
            pass

    # 2) Try the entire string directly
    try:
        return json.loads(s)
    except Exception:
        pass

    # 3) Find the first balanced JSON object
    start_idx = None
    depth = 0
    for i, ch in enumerate(s):
        if ch == '{':
            if depth == 0:
                start_idx = i
            depth += 1
        elif ch == '}':
            if depth > 0:
                depth -= 1
                if depth == 0 and start_idx is not None:
                    candidate = s[start_idx:i+1]
                    try:
                        return json.loads(candidate)
                    except Exception:
                        # keep scanning for the next object
                        start_idx = None
                        continue

    return None

def normalize_fields(items: List[Dict[str, Any]]) -> Tuple[Dict[str, List[str]], List[str]]:
    present, missing = {}, []
    for row in items:
        raw = row.get("field_name", "")
        values = row.get("field_value", [])
        friendly = raw.replace("_", " ").title()
        if values:
            present[friendly] = [str(v) for v in values]
        else:
            missing.append(friendly)
    return present, missing

def default_fallback_email(customer_name: str, present: Dict[str, List[str]], missing: List[str]) -> Dict[str, str]:
    have_lines = [f"• {k}: {', '.join(vs)}" if vs else f"• {k}" for k, vs in present.items()]
    missing_lines = [f"• {m}" for m in missing] if missing else ["• None — everything looks complete."]
    subject = "Please complete your profile to improve your loan approval chances"
    body = (
        f"Dear {customer_name},\n\n"
        "We’re reviewing your loan request and want to ensure your profile is complete. "
        "Finishing these items helps us evaluate faster and can increase your approval chances.\n\n"
        "What we have:\n"
        f"{chr(10).join(have_lines) if have_lines else '• No information on file yet.'}\n\n"
        "What’s missing:\n"
        f"{chr(10).join(missing_lines)}\n\n"
        "Kindly update your details in your profile portal at your earliest convenience. "
        "If you need any help, just reply to this email.\n\n"
        "Warm regards,\n"
        "Credit Review Team"
    )
    return {"subject": subject, "body": body}

def _build_prompts(items, customer_name, portal_link):
    present, missing = normalize_fields(items)
    system_msg = (
        "You are an assistant at a bank. Write a concise, warm, professional email.\n"
        "Requirements:\n"
        "1) Include a clear Subject line (return as JSON key 'subject').\n"
        "2) Start body with 'Dear {name},'.\n"
        "3) Add two sections with short bullet points:\n"
        "   - 'What we have:' (present fields)\n"
        "   - 'What’s missing:' (missing fields)\n"
        "4) End with a friendly call to action asking the user to update their info at the provided portal link.\n"
        "5) No filler or invented data. Keep total body under ~170 words.\n"
        "Return strict JSON with keys: subject, body."
    )
    user_msg = {"name": customer_name, "portal_link": portal_link, "present": present, "missing": missing}
    return system_msg, user_msg, present, missing

def _coerce_model_email(parsed: dict, default_name: str, default_portal: str) -> EmailDraftOut:
    subj = parsed.get("subject")
    if isinstance(subj, dict):
        subject = (subj.get("text") or subj.get("value") or "").strip()
    elif isinstance(subj, str):
        subject = subj.strip()
    else:
        subject = ""
    if not subject:
        subject = "Update Your Profile Information"

    body_obj = parsed.get("body")
    if isinstance(body_obj, str) and body_obj.strip():
        return EmailDraftOut(subject=subject, body=body_obj.strip())

    greeting = f"Dear {default_name},"
    present_lines, missing_lines = [], []
    cta = f"Please update your profile at {default_portal}."
    closing = "Warm regards,\nCredit Review Team"

    if isinstance(body_obj, dict):
        greeting = body_obj.get("greeting") or greeting

        def _to_str_list(x):
            out = []
            if isinstance(x, list):
                for item in x:
                    if isinstance(item, str):
                        out.append(item.strip())
                    elif isinstance(item, dict):
                        out.append((item.get("text") or item.get("value") or item.get("name") or "").strip() or json.dumps(item))
                    else:
                        out.append(str(item))
            return out

        present_lines = _to_str_list(body_obj.get("present_fields") or body_obj.get("present") or [])
        missing_lines = _to_str_list(body_obj.get("missing_fields") or body_obj.get("missing") or [])
        cta = body_obj.get("call_to_action") or cta
        closing = body_obj.get("closing") or closing

    sections = [greeting, ""]
    if present_lines:
        sections += ["What we have:"] + present_lines + [""]
    if missing_lines:
        sections += ["What’s missing:"] + missing_lines + [""]
    sections += [cta, "", closing]
    body = "\n".join([s for s in sections if s is not None]).strip()

    return EmailDraftOut(subject=subject, body=body)

def draft_email_with_ollama(items, customer_name="Customer",
                            model=MODEL_NAME,
                            portal_link="https://example.com/profile",
                            host="http://10.112.30.10:11434"):
    # rule-based preprocessing of fields
    present, missing = normalize_fields(items)

    client = Client(host=host)
    messages = build_messages(customer_name, portal_link, present, missing)

    # Enforce JSON via schema
    resp = client.chat(
        model=model,
        messages=messages,
        format=EmailDraftOut.model_json_schema(),      # << enforce shape here
        options={"temperature": 0, "num_predict": 512} # deterministic & tight
    )

    # Validate & return as dict (no fence/JSON parsing needed)
    return EmailDraftOut.model_validate_json(resp["message"]["content"]).model_dump()

def stream_email_with_ollama(
    items,
    customer_name="Customer",
    model=MODEL_NAME,
    portal_link="https://example.com/profile",
    host="http://10.112.30.10:11434"
) -> Iterator[str]:
    """Yield raw JSON text chunks from the model as they arrive."""
    system_msg, user_msg, present, missing = _build_prompts(items, customer_name, portal_link)
    try:
        client = Client(host=host)
        stream = client.chat(
            model=model,
            messages=[{"role": "system", "content": system_msg}, {"role": "user", "content": json.dumps(user_msg)}],
            options={"temperature": 0.3},
            stream=True,
        )
        for chunk in stream:
            yield chunk["message"]["content"]
    except Exception:
        fallback = default_fallback_email(customer_name, *normalize_fields(items))
        yield json.dumps(fallback)
