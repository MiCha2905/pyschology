from __future__ import annotations

import os
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional, Tuple

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(title="Student Essay Assistant")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def supabase_config() -> Tuple[Optional[str], Optional[str]]:
    load_dotenv(override=False)
    url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.getenv("SUPABASE_SERVICE_KEY") or "").strip()
    return (url or None), (key or None)


def supabase_configured() -> bool:
    url, key = supabase_config()
    return bool(url and key)


def supabase_public_key() -> Optional[str]:
    load_dotenv(override=False)
    key = (
        os.getenv("SUPABASE_ANON_KEY")
        or os.getenv("SUPABASE_PUBLISHABLE_KEY")
        or ""
    ).strip()
    return key or None


def validate_thapar_email(email: str) -> str:
    clean_email = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@thapar\.edu", clean_email):
        raise HTTPException(
            status_code=403,
            detail="Only @thapar.edu email addresses are allowed.",
        )
    return clean_email


def sb_headers(service_key: str, extra: Optional[dict] = None) -> dict:
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
    }
    if extra:
        headers.update(extra)
    return headers


def sb_request(
    method: str,
    path: str,
    *,
    params: Optional[dict] = None,
    json_body: Any = None,
    prefer: Optional[str] = None,
) -> Any:
    url, key = supabase_config()
    if not url or not key:
        raise HTTPException(status_code=503, detail="Supabase is not configured")

    extra = {"Prefer": prefer} if prefer else None
    with httpx.Client(timeout=20) as client:
        res = client.request(
            method,
            f"{url}{path}",
            headers=sb_headers(key, extra),
            params=params,
            json=json_body,
        )
    if res.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"Supabase error ({res.status_code}): {res.text}",
        )
    if not res.text:
        return None
    return res.json()


class StudentSessionRequest(BaseModel):
    email: str = Field(max_length=254)


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class GenerateRequest(BaseModel):
    mode: Literal["generate", "modify"]
    instruction: str
    selected_text: str = ""
    essay_text: str = ""
    history: list[ConversationMessage] = Field(default_factory=list, max_length=12)


class DecisionRequest(BaseModel):
    decision: Literal["accepted", "edited", "rejected"]
    final_text: str
    essay_text: Optional[str] = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10_000)
    created_at: datetime


class ChatHistoryRequest(BaseModel):
    messages: list[ChatMessage] = Field(max_length=200)


def current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing access token")

    token = authorization.removeprefix("Bearer ").strip()
    url, _ = supabase_config()
    public_key = supabase_public_key()
    if not url or not public_key:
        raise HTTPException(status_code=503, detail="Supabase is not configured")

    try:
        with httpx.Client(timeout=15) as client:
            res = client.get(
                f"{url}/auth/v1/user",
                headers={"apikey": public_key, "Authorization": f"Bearer {token}"},
            )
        if res.status_code != 200:
            raise HTTPException(status_code=401, detail="Invalid or expired session")
        user_data = res.json()
        if not user_data.get("is_anonymous"):
            raise HTTPException(status_code=401, detail="Invalid student session")
        metadata = user_data.get("user_metadata") or {}
        email = validate_thapar_email(metadata.get("student_email") or "")
        return {"id": user_data["id"], "email": email}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired session") from exc


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text))


def mock_ai_response(payload: GenerateRequest) -> str:
    instr = payload.instruction.strip().lower()
    selected = payload.selected_text.strip()

    if payload.mode == "modify":
        if not selected:
            return "Please highlight or select text in your essay before clicking Modify."
        if any(w in instr for w in ["simple", "simpler", "casual", "clear", "easy"]):
            return f"{selected} Put simply, this shows how our surroundings and thoughts directly influence how we feel and act."
        if any(w in instr for w in ["academic", "formal", "research", "professional"]):
            return f"{selected} Empirical investigations substantiate that this phenomenon is mediated by cognitive appraisal mechanisms and physiological stress pathways."
        if any(w in instr for w in ["short", "concise", "brief"]):
            return f"{selected[:80]}..."
        return f"{selected} This observation aligns with established principles in social and developmental psychology."

    # Generate mode
    wants_pointers = any(w in instr for w in ["pointer", "bullet", "point", "list", "tips", "step"])
    wants_simple = any(w in instr for w in ["simple", "easy", "plain", "casual", "mann", "bro", "basic"])

    # Topic: Friends / Relationships
    if any(w in instr for w in ["friend", "social", "relationship", "people", "bond"]):
        if wants_pointers:
            return (
                "Here are practical, psychological pointers for making genuine friends:\n\n"
                "• Show authentic curiosity: Ask people about their interests and practice active listening.\n"
                "• Find common ground: Bond over shared activities like study groups, clubs, or hobbies.\n"
                "• Proximity & consistency: Frequent informal interactions (the 'mere-exposure effect') build natural comfort.\n"
                "• Be approachable: Warm non-verbal cues (smiling, open posture) signal safety and trust.\n"
                "• Take the initiative: Suggest grabbing a coffee or working on an assignment together."
            )
        if wants_simple:
            return (
                "Making friends comes down to two things: showing up consistently and being genuinely interested in others. "
                "Say hello to people in your classes, find common hobbies, and listen more than you speak. "
                "Friendships grow naturally when people feel heard, accepted, and comfortable around you."
            )
        return (
            "Forming meaningful friendships relies on reciprocal self-disclosure and consistent social engagement. "
            "Psychological research underscores the 'mere-exposure effect', showing that regular, low-pressure interactions "
            "cultivate familiarity and interpersonal attraction over time."
        )

    # General pointers requested
    if wants_pointers:
        clean_topic = payload.instruction.replace("write me an essay about", "").replace("just pointers", "").strip()
        return (
            f"Key pointers regarding {clean_topic or 'your topic'}:\n\n"
            "• Clearly define your main idea in the opening sentence.\n"
            "• Present concrete examples or personal observations to illustrate your points.\n"
            "• Address the underlying psychological factors influencing behavior.\n"
            "• Maintain a cohesive structure with smooth transitions between ideas.\n"
            "• Conclude with a memorable summary of the key takeaways."
        )

    # Simple requested
    if wants_simple:
        return (
            "Here is a simple and clear draft for your essay:\n\n"
            "When we look at how people think and behave, small habits make the biggest difference. "
            "Whether it's dealing with stress, forming relationships, or staying motivated, understanding our own emotions "
            "helps us make better daily decisions and connect more easily with others."
        )

    # Default fallback essay passage
    clean_instr = payload.instruction.strip().rstrip(".?!")
    return (
        f"In exploring {clean_instr.lower() if clean_instr else 'this subject'}, modern psychology emphasizes "
        "the dynamic interaction between cognitive appraisals and environmental contexts. "
        "By examining how individuals process external experiences, we gain deeper insight into motivation, "
        "emotional regulation, and interpersonal behavior."
    )


async def generate_ai_text(payload: GenerateRequest) -> Tuple[str, str]:
    # Re-read env at call time so hot .env changes are picked up
    load_dotenv(override=True)

    xai_key = os.getenv("XAI_API_KEY")
    gemini_key = os.getenv("GEMINI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")

    provider = os.getenv("AI_PRIMARY_PROVIDER", "mock").strip().lower()
    fallback = os.getenv("AI_FALLBACK_PROVIDER", "mock").strip().lower()

    system_prompt = (
        "Act as an empathetic writing assistant for a student essay. "
        "Use the recent conversation and essay context to answer follow-up questions and generate requested passages. "
        "Resolve references like 'which ones', 'each', or 'the best three' using the previous turns. "
        "If a previous reply already contains the requested list or topic, answer directly using it. "
        "Ask for clarification only when the conversation genuinely leaves the request ambiguous. "
        "If the user asks for pointers or bullet points, provide clean bullet points. "
        "If the user asks for simple language, write in plain, natural language without unnecessary jargon. "
        "In modify mode, change only the selected text and return only the rewritten text. "
        "Return plain text only, with no disclaimers or filler."
    )

    user_prompt = payload.instruction
    if payload.mode == "modify":
        user_prompt += f"\n\nSelected text to revise:\n{payload.selected_text}"
    elif payload.essay_text.strip():
        user_prompt += f"\n\nCurrent essay draft:\n{payload.essay_text}"

    messages = [
        {"role": "system", "content": system_prompt},
        *(message.model_dump() for message in payload.history),
        {"role": "user", "content": user_prompt},
    ]

    # Provider 1: Gemini
    if (provider == "gemini" or (not xai_key and gemini_key)) and gemini_key:
        try:
            async with httpx.AsyncClient(timeout=40) as client:
                res = await client.post(
                    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                    headers={"Authorization": f"Bearer {gemini_key}", "Content-Type": "application/json"},
                    json={
                        "model": os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
                        "messages": messages,
                        "temperature": 0.7,
                    },
                )
                res.raise_for_status()
                data = res.json()
                return data["choices"][0]["message"]["content"].strip(), "gemini-2.0-flash"
        except Exception:
            if fallback != "mock":
                raise

    # Provider 2: Groq (free Llama 3)
    if (provider == "groq" or (not xai_key and groq_key)) and groq_key:
        try:
            async with httpx.AsyncClient(timeout=40) as client:
                res = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                    json={
                        "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                        "messages": messages,
                        "temperature": 0.7,
                    },
                )
                res.raise_for_status()
                data = res.json()
                return data["choices"][0]["message"]["content"].strip(), "groq-llama-3.3"
        except Exception:
            if fallback != "mock":
                raise

    # Provider 3: OpenAI
    if (provider == "openai" or (not xai_key and openai_key)) and openai_key:
        try:
            async with httpx.AsyncClient(timeout=40) as client:
                res = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                    json={
                        "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                        "messages": messages,
                        "temperature": 0.7,
                    },
                )
                res.raise_for_status()
                data = res.json()
                return data["choices"][0]["message"]["content"].strip(), "gpt-4o-mini"
        except Exception:
            if fallback != "mock":
                raise

    # Provider 4: xAI (Grok)
    if provider == "xai" and xai_key:
        try:
            async with httpx.AsyncClient(timeout=40) as client:
                response = await client.post(
                    "https://api.x.ai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {xai_key}", "Content-Type": "application/json"},
                    json={
                        "model": os.getenv("XAI_MODEL", "grok-3-mini"),
                        "messages": messages,
                        "temperature": 0.7,
                    },
                )
                response.raise_for_status()
                data = response.json()
                output = data["choices"][0]["message"]["content"].strip()
                model = data.get("model", os.getenv("XAI_MODEL", "grok-3-mini"))
                return output, model
        except Exception:
            if fallback == "mock":
                return mock_ai_response(payload), "mock-fallback"
            raise

    return mock_ai_response(payload), "mock-prototype"


def create_or_reuse_draft(user_id: str) -> dict:
    drafts = sb_request(
        "GET",
        "/rest/v1/essays",
        params={
            "select": "*",
            "user_id": f"eq.{user_id}",
            "status": "eq.draft",
            "order": "created_at.desc",
            "limit": 1,
        },
    )
    if drafts:
        return drafts[0]

    created = sb_request(
        "POST",
        "/rest/v1/essays",
        json_body={
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "title": os.getenv("ESSAY_PROMPT", "Write an essay of 200-250 words."),
            "status": "draft",
        },
        prefer="return=representation",
    )
    return created[0]


@app.get("/health")
def health():
    return {
        "status": "ok",
        "supabase_configured": supabase_configured(),
        "provider": os.getenv("AI_PRIMARY_PROVIDER"),
        "groq_key_set": bool(os.getenv("GROQ_API_KEY")),
        "xai_key_set": bool(os.getenv("XAI_API_KEY")),
    }


@app.post("/student-sessions")
def start_student_session(payload: StudentSessionRequest):
    email = validate_thapar_email(payload.email)
    session = request_guest_session("/signup", {"data": {"student_email": email}}, email)
    essay = create_or_reuse_draft(session["user"]["id"])
    return {"token": session["access_token"], "refresh_token": session["refresh_token"], "essay": essay}


class ResumeStudentSessionRequest(StudentSessionRequest):
    refresh_token: str = Field(min_length=1, max_length=4096)


@app.post("/student-sessions/resume")
def resume_student_session(payload: ResumeStudentSessionRequest):
    email = validate_thapar_email(payload.email)
    session = request_guest_session("/token?grant_type=refresh_token", {"refresh_token": payload.refresh_token}, email)
    return {"token": session["access_token"], "refresh_token": session["refresh_token"]}


def request_guest_session(path: str, body: dict, email: str) -> dict:
    url, _ = supabase_config()
    public_key = supabase_public_key()
    if not url or not public_key:
        raise HTTPException(status_code=503, detail="Student sessions are not configured")

    try:
        with httpx.Client(timeout=20) as client:
            response = client.post(
                f"{url}/auth/v1{path}",
                headers={"apikey": public_key, "Content-Type": "application/json"},
                json=body,
            )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="Could not contact Supabase Auth") from exc

    if response.status_code == 429:
        raise HTTPException(status_code=429, detail="Too many session requests. Please wait and try again.")
    if path.startswith("/token") and response.status_code in {400, 401, 403, 404}:
        raise HTTPException(status_code=401, detail="Your saved guest session is no longer available.")
    if response.is_error:
        error = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        if error.get("error_code") in {"anonymous_provider_disabled", "signup_disabled"}:
            raise HTTPException(status_code=503, detail="Guest access is not enabled in Supabase.")
        raise HTTPException(status_code=502, detail="Could not start a student session.")

    session = response.json()
    user = session.get("user") or {}
    if not user.get("id") or not session.get("access_token") or not session.get("refresh_token") or not user.get("is_anonymous"):
        raise HTTPException(status_code=502, detail="Supabase did not return a guest session.")
    if (user.get("user_metadata") or {}).get("student_email") != email:
        raise HTTPException(status_code=401, detail="The saved session does not match this email.")
    return session


@app.get("/essays/{essay_id}/chat-history")
def get_chat_history(
    essay_id: str,
    authorization: Optional[str] = Header(default=None),
):
    user = current_user(authorization)
    essay = sb_request(
        "GET",
        "/rest/v1/essays",
        params={
            "select": "id",
            "id": f"eq.{essay_id}",
            "user_id": f"eq.{user['id']}",
            "limit": 1,
        },
    )
    if not essay:
        raise HTTPException(status_code=404, detail="Essay not found")

    rows = sb_request(
        "GET",
        "/rest/v1/essay_chat_history",
        params={
            "select": "messages",
            "essay_id": f"eq.{essay_id}",
            "user_id": f"eq.{user['id']}",
            "limit": 1,
        },
    )
    return {"messages": rows[0]["messages"] if rows else []}


@app.put("/essays/{essay_id}/chat-history")
def save_chat_history(
    essay_id: str,
    payload: ChatHistoryRequest,
    authorization: Optional[str] = Header(default=None),
):
    user = current_user(authorization)
    essay = sb_request(
        "GET",
        "/rest/v1/essays",
        params={
            "select": "id",
            "id": f"eq.{essay_id}",
            "user_id": f"eq.{user['id']}",
            "limit": 1,
        },
    )
    if not essay:
        raise HTTPException(status_code=404, detail="Essay not found")

    messages = [message.model_dump(mode="json") for message in payload.messages]
    sb_request(
        "POST",
        "/rest/v1/essay_chat_history",
        params={"on_conflict": "essay_id"},
        json_body={
            "essay_id": essay_id,
            "user_id": user["id"],
            "messages": messages,
            "updated_at": iso_now(),
        },
        prefer="resolution=merge-duplicates,return=minimal",
    )
    return {"saved": True, "message_count": len(messages)}


@app.post("/prototype/generate")
async def prototype_generate(payload: GenerateRequest):
    try:
        output, model = await generate_ai_text(payload)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 429:
            raise HTTPException(status_code=429, detail="The AI is busy. Please wait and try again.")
        if status == 403:
            raise HTTPException(
                status_code=403,
                detail="The AI provider rejected the request because this xAI team has no credits or licenses.",
            )
        raise HTTPException(status_code=502, detail="The AI provider could not complete the request.")
    except (httpx.TimeoutException, httpx.RequestError):
        raise HTTPException(status_code=504, detail="The AI request timed out. Please try again.")
    except Exception:
        raise HTTPException(status_code=502, detail="The AI provider returned an invalid response.")

    return {"output_text": output, "model": model}


@app.post("/essays")
def create_essay(authorization: Optional[str] = Header(default=None)):
    user = current_user(authorization)
    essay_id = str(uuid.uuid4())
    title = os.getenv("ESSAY_PROMPT", "Untitled essay")
    created = sb_request(
        "POST",
        "/rest/v1/essays",
        json_body={
            "id": essay_id,
            "user_id": user["id"],
            "title": title,
            "status": "draft",
        },
        prefer="return=representation",
    )
    return created[0]


@app.get("/essays")
def list_essays(authorization: Optional[str] = Header(default=None)):
    user = current_user(authorization)
    return sb_request(
        "GET",
        "/rest/v1/essays",
        params={
            "select": "*",
            "user_id": f"eq.{user['id']}",
            "order": "created_at.desc",
        },
    )


@app.get("/essays/{essay_id}")
def get_essay(essay_id: str, authorization: Optional[str] = Header(default=None)):
    user = current_user(authorization)
    rows = sb_request(
        "GET",
        "/rest/v1/essays",
        params={
            "select": "*",
            "id": f"eq.{essay_id}",
            "user_id": f"eq.{user['id']}",
            "limit": 1,
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Essay not found")
    versions = sb_request(
        "GET",
        "/rest/v1/essay_versions",
        params={
            "select": "text",
            "essay_id": f"eq.{essay_id}",
            "user_id": f"eq.{user['id']}",
            "order": "created_at.desc,id.desc",
            "limit": 1,
        },
    )
    return {**rows[0], "text": versions[0]["text"] if versions else ""}


@app.put("/essays/{essay_id}")
def autosave(
    essay_id: str,
    payload: dict,
    authorization: Optional[str] = Header(default=None),
):
    user = current_user(authorization)
    text = str(payload.get("text", ""))
    current = sb_request(
        "GET",
        "/rest/v1/essays",
        params={
            "select": "id",
            "id": f"eq.{essay_id}",
            "user_id": f"eq.{user['id']}",
            "limit": 1,
        },
    )
    if not current:
        raise HTTPException(status_code=404, detail="Essay not found")

    sb_request(
        "POST",
        "/rest/v1/essay_versions",
        json_body={
            "essay_id": essay_id,
            "user_id": user["id"],
            "text": text,
            "trigger": "autosave",
            "created_at": iso_now(),
        },
    )
    return {"saved": True, "word_count": word_count(text)}


@app.post("/essays/{essay_id}/generate")
async def generate(
    essay_id: str,
    payload: GenerateRequest,
    authorization: Optional[str] = Header(default=None),
):
    user = current_user(authorization)
    current = sb_request(
        "GET",
        "/rest/v1/essays",
        params={
            "select": "id",
            "id": f"eq.{essay_id}",
            "user_id": f"eq.{user['id']}",
            "limit": 1,
        },
    )
    if not current:
        raise HTTPException(status_code=404, detail="Essay not found")

    if not payload.history:
        saved = sb_request(
            "GET",
            "/rest/v1/essay_chat_history",
            params={
                "select": "messages",
                "essay_id": f"eq.{essay_id}",
                "user_id": f"eq.{user['id']}",
                "limit": 1,
            },
        )
        if saved:
            payload.history = [
                ConversationMessage(role=message["role"], content=message["content"][:4000])
                for message in (saved[0]["messages"] or [])[-12:]
            ]

    started = time.perf_counter()
    try:
        output, model = await generate_ai_text(payload)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 429:
            raise HTTPException(status_code=429, detail="The AI is busy. Please wait and try again.")
        if status == 403:
            raise HTTPException(
                status_code=403,
                detail="The AI provider rejected the request because this xAI team has no credits or licenses.",
            )
        raise HTTPException(status_code=502, detail="The AI provider could not complete the request.")
    except (httpx.TimeoutException, httpx.RequestError):
        raise HTTPException(status_code=504, detail="The AI request timed out. Please try again.")
    except Exception:
        raise HTTPException(status_code=502, detail="The AI provider returned an invalid response.")

    latency_ms = int((time.perf_counter() - started) * 1000)

    created = sb_request(
        "POST",
        "/rest/v1/interactions",
        json_body={
            "essay_id": essay_id,
            "user_id": user["id"],
            "mode": payload.mode,
            "instruction": payload.instruction,
            "input_text": payload.selected_text,
            "output_text": output,
            "decision": "pending",
            "final_text": "",
            "latency_ms": latency_ms,
            "model": model,
            "created_at": iso_now(),
        },
        prefer="return=representation",
    )

    return {
        "output_text": output,
        "interaction_id": created[0]["id"],
        "model": model,
    }


@app.post("/interactions/{interaction_id}/decision")
def interaction_decision(
    interaction_id: str,
    payload: DecisionRequest,
    authorization: Optional[str] = Header(default=None),
):
    user = current_user(authorization)
    rows = sb_request(
        "GET",
        "/rest/v1/interactions",
        params={
            "select": "essay_id",
            "id": f"eq.{interaction_id}",
            "user_id": f"eq.{user['id']}",
            "limit": 1,
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Interaction not found")

    decision = payload.decision
    sb_request(
        "PATCH",
        "/rest/v1/interactions",
        params={"id": f"eq.{interaction_id}", "user_id": f"eq.{user['id']}"},
        json_body={
            "decision": decision,
            "final_text": payload.final_text,
        },
    )

    if decision in {"accepted", "edited"}:
        snapshot_text = payload.essay_text if payload.essay_text is not None else payload.final_text
        sb_request(
            "POST",
            "/rest/v1/essay_versions",
            json_body={
                "essay_id": rows[0]["essay_id"],
                "user_id": user["id"],
                "text": snapshot_text,
                "trigger": "accept",
                "created_at": iso_now(),
            },
        )

    return {"saved": True, "decision": decision}


@app.post("/essays/{essay_id}/submit")
def submit_essay(
    essay_id: str,
    payload: dict,
    authorization: Optional[str] = Header(default=None),
):
    user = current_user(authorization)
    text = str(payload.get("text", ""))
    count = word_count(text)
    if count < 200:
        raise HTTPException(
            status_code=422,
            detail=f"Essay must contain at least 200 words. It currently has {count}.",
        )

    current = sb_request(
        "GET",
        "/rest/v1/essays",
        params={
            "select": "id",
            "id": f"eq.{essay_id}",
            "user_id": f"eq.{user['id']}",
            "limit": 1,
        },
    )
    if not current:
        raise HTTPException(status_code=404, detail="Essay not found")

    now = iso_now()
    sb_request(
        "POST",
        "/rest/v1/essay_versions",
        json_body={
            "essay_id": essay_id,
            "user_id": user["id"],
            "text": text,
            "trigger": "submit",
            "created_at": now,
        },
    )
    sb_request(
        "PATCH",
        "/rest/v1/essays",
        params={"id": f"eq.{essay_id}", "user_id": f"eq.{user['id']}"},
        json_body={
            "status": "submitted",
            "submitted_at": now,
        },
    )

    return {"submitted": True, "word_count": count}

