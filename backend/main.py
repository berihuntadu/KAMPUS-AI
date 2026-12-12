import os
import sqlite3
import secrets
import hmac
import hashlib
import base64
import json
import time
import threading
from pathlib import Path
from typing import Any, Dict, List
import httpx
import re
from pypdf import PdfReader
from dotenv import load_dotenv
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue

from fastapi import FastAPI, HTTPException, Depends, Request, Response, UploadFile, File, Form
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

load_dotenv(Path(__file__).resolve().parent / ".env")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "database" / "kampus_ai.db"
DATABASE_PATH = Path(os.getenv("KAMPUS_DB_PATH", DEFAULT_DB_PATH))
UPLOAD_DIR = Path(os.getenv("KAMPUS_UPLOAD_DIR") or PROJECT_ROOT / "documents" / "uploads")
FREE_AI_RESPONSES = int(os.getenv("KAMPUS_FREE_AI_RESPONSES", "21"))
FREE_TRIAL_DAYS = 30
APP_ENV = os.getenv("KAMPUS_ENV", "development").strip().lower()
TOKEN_SECRET = os.getenv("KAMPUS_TOKEN_SECRET", "")
if APP_ENV == "production" and (
    len(TOKEN_SECRET) < 32
    or TOKEN_SECRET in {"change-this-in-production", "replace-with-a-long-random-secret"}
):
    raise RuntimeError("Production requires a strong KAMPUS_TOKEN_SECRET of at least 32 characters")
if not TOKEN_SECRET:
    TOKEN_SECRET = "change-this-in-production"
COOKIE_SECURE = os.getenv("KAMPUS_COOKIE_SECURE", "false").lower() == "true"
COOKIE_SAMESITE = os.getenv("KAMPUS_COOKIE_SAMESITE", "lax").lower()
if COOKIE_SAMESITE not in {"lax", "strict", "none"}:
    raise RuntimeError("KAMPUS_COOKIE_SAMESITE must be lax, strict, or none")
if COOKIE_SAMESITE == "none" and not COOKIE_SECURE:
    raise RuntimeError("KAMPUS_COOKIE_SECURE must be true when KAMPUS_COOKIE_SAMESITE is none")
password_hasher = PasswordHasher()
bearer_auth = HTTPBearer(auto_error=False)
quota_lock = threading.Lock()


def get_db_connection() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def table_columns(connection: sqlite3.Connection, table_name: str) -> set[str]:
    rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row[1] for row in rows}


def ensure_compatibility_columns(connection: sqlite3.Connection) -> None:
    users_columns = table_columns(connection, "users")
    if "password" not in users_columns:
        connection.execute("ALTER TABLE users ADD COLUMN password TEXT NOT NULL DEFAULT 'password123'")
    if "institution" not in users_columns:
        connection.execute("ALTER TABLE users ADD COLUMN institution TEXT NOT NULL DEFAULT 'Demo Institution'")
    if "status" not in users_columns:
        connection.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")

    courses_columns = table_columns(connection, "courses")
    if "lecturer" not in courses_columns:
        connection.execute("ALTER TABLE courses ADD COLUMN lecturer TEXT NOT NULL DEFAULT 'Unknown Lecturer'")
    if "students" not in courses_columns:
        connection.execute("ALTER TABLE courses ADD COLUMN students INTEGER NOT NULL DEFAULT 0")

    announcements_columns = table_columns(connection, "announcements")
    if "audience" not in announcements_columns:
        connection.execute("ALTER TABLE announcements ADD COLUMN audience TEXT NOT NULL DEFAULT 'all'")

    payments_columns = table_columns(connection, "payments")
    if payments_columns and "plan_code" not in payments_columns:
        connection.execute("ALTER TABLE payments ADD COLUMN plan_code TEXT NOT NULL DEFAULT 'monthly'")


def seed_database() -> None:
    with get_db_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS institutions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                code TEXT NOT NULL UNIQUE,
                country TEXT NOT NULL DEFAULT 'Ethiopia',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS departments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institution_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                head_user_id INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (institution_id) REFERENCES institutions(id)
            )
            """
        )
        connection.execute(
            "INSERT OR IGNORE INTO institutions (name, code, country) VALUES ('Arba Minch University', 'AMU', 'Ethiopia')"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL,
                role TEXT NOT NULL,
                institution TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                lecturer TEXT NOT NULL,
                credits INTEGER NOT NULL,
                students INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                audience TEXT NOT NULL
            )
            """
        )

        ensure_compatibility_columns(connection)

        user_count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        admin_email = os.getenv("KAMPUS_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        admin_password = os.getenv("KAMPUS_BOOTSTRAP_ADMIN_PASSWORD", "")
        if bool(admin_email) != bool(admin_password):
            raise RuntimeError(
                "Set both KAMPUS_BOOTSTRAP_ADMIN_EMAIL and KAMPUS_BOOTSTRAP_ADMIN_PASSWORD"
            )
        if admin_email and admin_password:
            existing_admin = connection.execute(
                "SELECT role FROM users WHERE email = ?",
                (admin_email,),
            ).fetchone()
            if existing_admin is None:
                connection.execute(
                    """
                    INSERT INTO users (full_name, email, password, role, institution)
                    VALUES (?, ?, ?, 'super_admin', ?)
                    """,
                    (
                        "Platform Administrator",
                        admin_email,
                        hash_password(admin_password),
                        "Arba Minch University",
                    ),
                )
            elif existing_admin["role"] != "super_admin":
                raise RuntimeError("Bootstrap administrator email is already assigned to a non-admin user")
        elif APP_ENV == "production" and user_count == 0:
            raise RuntimeError(
                "Set KAMPUS_BOOTSTRAP_ADMIN_EMAIL and KAMPUS_BOOTSTRAP_ADMIN_PASSWORD "
                "to create the first production administrator"
            )

        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                university_id INTEGER NOT NULL,
                department_id INTEGER,
                course_id INTEGER,
                owner_user_id INTEGER,
                mime_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                error_message TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS media (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                university_id INTEGER NOT NULL,
                owner_user_id INTEGER,
                mime_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS document_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                page_number INTEGER,
                content TEXT NOT NULL,
                vector_id TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (document_id) REFERENCES documents(id)
            );
            CREATE TABLE IF NOT EXISTS guest_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT UNIQUE NOT NULL,
                successful_responses INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_seen_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS guest_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                title TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (session_id) REFERENCES guest_sessions(session_id)
            );
            CREATE TABLE IF NOT EXISTS guest_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                sources TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id) REFERENCES guest_conversations(id)
            );
            CREATE TABLE IF NOT EXISTS student_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER UNIQUE,
                university_id INTEGER,
                department_id INTEGER,
                year_of_study INTEGER,
                preferred_language TEXT NOT NULL DEFAULT 'en',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                university_id INTEGER,
                title TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                sources TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            );
            CREATE TABLE IF NOT EXISTS usage_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                university_id INTEGER,
                successful_responses INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                plan_code TEXT NOT NULL DEFAULT 'free',
                status TEXT NOT NULL DEFAULT 'active',
                started_at TEXT,
                expires_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                transaction_reference TEXT UNIQUE,
                amount INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'ETB',
                status TEXT NOT NULL DEFAULT 'pending',
                plan_code TEXT NOT NULL DEFAULT 'monthly',
                verified_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                action TEXT NOT NULL,
                details TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    language: str = Field(default="en", min_length=2, max_length=10)
    context: str | None = Field(default=None, max_length=4000)
    conversation_id: int | None = Field(default=None, ge=1)


class SummaryRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=20000)
    max_sentences: int = Field(default=5, ge=1, le=20)


class QuizRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=200)
    difficulty: str = Field(default="medium")
    questions: int = Field(default=3, ge=1, le=10)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=6, max_length=200)


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=6, max_length=200)
    role: str = Field(default="student")


class ProfileRequest(BaseModel):
    university_id: int = Field(..., ge=1)
    department_id: int = Field(..., ge=1)
    year_of_study: int = Field(..., ge=1, le=8)
    preferred_language: str = Field(default="en", pattern="^(en|am)$")


class PaymentRequest(BaseModel):
    provider: str = Field(..., min_length=2, max_length=50)
    transaction_reference: str = Field(..., min_length=4, max_length=100)
    amount: int = Field(..., gt=0)
    plan_code: str = Field(..., pattern="^(monthly|semester|yearly)$")


class AdminUserCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=8, max_length=200)
    role: str = Field(..., pattern="^(super_admin|university_admin|department_head|lecturer|student)$")


class AdminUserUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    email: str = Field(..., min_length=3, max_length=200)


class AdminUserStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(active|inactive)$")


class CourseRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    title: str = Field(..., min_length=2, max_length=200)
    lecturer: str = Field(..., min_length=2, max_length=200)
    credits: int = Field(..., ge=1, le=20)
    students: int = Field(default=0, ge=0)


class AnnouncementRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    body: str = Field(..., min_length=2, max_length=5000)
    audience: str = Field(default="all", pattern="^(all|student|lecturer)$")


app = FastAPI(
    title="KAMPUS AI",
    description="AI-powered Campus Management Platform",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)


@app.on_event("startup")
def startup_event() -> None:
    seed_database()


app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv(
        "KAMPUS_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


ROLES: Dict[str, Dict[str, Any]] = {
    "super_admin": {
        "title": "Super Admin",
        "permissions": [
            "Manage the entire platform",
            "Configure university settings",
            "Manage faculties, departments, programs, and access policies",
            "View system-wide analytics and security reports",
            "Configure AI services and integrations",
        ],
    },
    "university_admin": {
        "title": "University Admin",
        "permissions": [
            "Manage students and lecturers",
            "Manage academic programs and calendars",
            "Handle course registration and student records",
            "Publish announcements and institutional reports",
        ],
    },
    "department_head": {
        "title": "Department Head",
        "permissions": [
            "Manage department information",
            "Assign lecturers to courses",
            "Monitor department academic performance",
            "Review departmental reports",
        ],
    },
    "lecturer": {
        "title": "Lecturer",
        "permissions": [
            "Create courses and materials",
            "Manage assignments, quizzes, and exams",
            "Review submissions and record grades",
            "Track attendance and class performance",
        ],
    },
    "student": {
        "title": "Student",
        "permissions": [
            "Access profile and enrolled courses",
            "Submit assignments and take quizzes",
            "View grades, attendance, and timetable",
            "Chat with AI tutor and study assistant",
        ],
    },
}


AI_MODULES: List[Dict[str, str]] = [
    {"name": "AI Tutor", "summary": "Explains academic concepts in English or Amharic."},
    {"name": "AI Chatbot", "summary": "Handles conversational support with context-aware responses."},
    {"name": "AI Summarizer", "summary": "Creates concise notes from lecture materials and documents."},
    {"name": "AI Quiz Generator", "summary": "Generates multiple-choice, true/false, and short-answer questions."},
    {"name": "AI Study Planner", "summary": "Builds personalized study schedules and learning goals."},
    {"name": "AI Writing Assistant", "summary": "Improves grammar, structure, and academic writing quality."},
    {"name": "AI Document Assistant", "summary": "Answers questions from uploaded PDF or text documents."},
]


@app.get("/")
def home() -> Dict[str, Any]:
    return {
        "message": "Welcome to KAMPUS AI!",
        "status": "Backend is running successfully",
        "project": "KAMPUS AI",
        "type": "AI-powered university management and learning platform",
    }


@app.get("/health")
def health_check() -> Dict[str, str]:
    return {"status": "healthy"}


@app.get("/api/v1/ai/status")
def ai_status() -> Dict[str, Any]:
    chat_provider = OpenAICompatibleProvider()
    embedding_provider = EmbeddingProvider()
    qdrant_url = os.getenv("KAMPUS_QDRANT_URL", "")
    return {
        "chat": {
            "provider": chat_provider.provider,
            "model": chat_provider.model,
            "configured": bool(chat_provider.base_url and (chat_provider.provider == "ollama" or bool(chat_provider.api_key))),
        },
        "embeddings": {
            "provider": embedding_provider.provider,
            "model": embedding_provider.model,
            "configured": bool(embedding_provider.base_url and (embedding_provider.provider == "ollama" or bool(embedding_provider.api_key))),
        },
        "qdrant": {
            "configured": bool(qdrant_url),
            "url": qdrant_url or None,
        },
        "database_url_configured": bool(os.getenv("KAMPUS_DATABASE_URL", "")),
    }


@app.get("/api/v1/overview")
def project_overview() -> Dict[str, Any]:
    return {
        "project": "KAMPUS AI",
        "description": "AI-powered university campus management and learning system",
        "modules": [
            "University Management System",
            "Learning Management System",
            "Student Information System",
            "Academic Analytics",
            "AI Educational Assistant",
            "Digital Communication System",
        ],
        "supported_roles": list(ROLES.keys()),
        "ai_modules": AI_MODULES,
    }


@app.get("/api/v1/roles")
def roles() -> Dict[str, Any]:
    return {"roles": ROLES}


def build_user_profile(row: sqlite3.Row) -> Dict[str, Any]:
    institution = None
    if "institution" in row.keys():
        institution = row["institution"]
    elif "institution_id" in row.keys():
        institution_id = row["institution_id"]
        if institution_id is not None:
            with get_db_connection() as connection:
                institution_row = connection.execute(
                    "SELECT name FROM institutions WHERE id = ?",
                    (institution_id,),
                ).fetchone()
            institution = institution_row["name"] if institution_row else "Demo Institution"
    if institution is None:
        institution = "Demo Institution"

    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "email": row["email"],
        "role": row["role"],
        "institution": institution,
    }


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(stored: str, password: str) -> bool:
    if stored.startswith("$argon2"):
        try:
            return password_hasher.verify(stored, password)
        except VerifyMismatchError:
            return False
    return hmac.compare_digest(stored, password)


seed_database()


def sign_token(user_id: int) -> str:
    payload = {"sub": str(user_id), "exp": int(time.time()) + 86400}
    encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).rstrip(b"=").decode()
    signature = hmac.new(TOKEN_SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def verify_token(token: str) -> int:
    try:
        encoded, signature = token.rsplit(".", 1)
        expected = hmac.new(TOKEN_SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        padded = encoded + "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        if int(payload["exp"]) < int(time.time()):
            raise ValueError
        return int(payload["sub"])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired access token")


GUEST_COOKIE = "kampus_guest"


def get_guest_session(request: Request, response: Response) -> str:
    session_id = request.cookies.get(GUEST_COOKIE)
    if not session_id:
        session_id = secrets.token_urlsafe(32)
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO guest_sessions (session_id, successful_responses, last_seen_at)
            VALUES (?, 0, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id) DO UPDATE SET last_seen_at=CURRENT_TIMESTAMP
            """,
            (session_id,),
        )
    response.set_cookie(
        GUEST_COOKIE,
        session_id,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        max_age=60 * 60 * 24 * 365,
    )
    return session_id


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_auth)) -> Dict[str, Any]:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    user_id = verify_token(credentials.credentials)
    with get_db_connection() as connection:
        row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="User not found")
    if "status" in row.keys() and row["status"] != "active":
        raise HTTPException(status_code=401, detail="Account is inactive")
    return build_user_profile(row)


def subscription_is_entitled(subscription: sqlite3.Row | None) -> bool:
    if not subscription or subscription["status"] != "active" or subscription["plan_code"] == "free":
        return False
    expires_at = subscription["expires_at"]
    if subscription["plan_code"] == "trial" and not expires_at:
        return False
    return not expires_at or expires_at > time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())


def require_roles(*allowed_roles: str):
    def dependency(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        if user["role"] not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return dependency


class OpenAICompatibleProvider:
    def __init__(self) -> None:
        self.provider = os.getenv("KAMPUS_AI_PROVIDER", "openai").strip().lower()
        if self.provider == "ollama":
            self.base_url = os.getenv(
                "KAMPUS_AI_BASE_URL",
                "http://localhost:11434/v1",
            ).rstrip("/")
            self.api_key = os.getenv("KAMPUS_AI_API_KEY", "")
            self.model = os.getenv("KAMPUS_AI_MODEL", "llama3")
        elif self.provider == "google":
            self.base_url = os.getenv(
                "KAMPUS_AI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta",
            ).rstrip("/")
            self.api_key = os.getenv(
                "GOOGLE_API_KEY",
                os.getenv("KAMPUS_AI_API_KEY", ""),
            )
            configured_model = os.getenv("KAMPUS_AI_MODEL", "gemini-flash-latest").strip()
            self.model = (
                "gemini-flash-latest"
                if configured_model in {"", "gemini-2.5-flash"}
                else configured_model
            )
        elif self.provider in {"openai", "openai_compatible", "custom"}:
            self.base_url = os.getenv(
                "KAMPUS_AI_BASE_URL",
                "https://api.openai.com/v1",
            ).rstrip("/")
            self.api_key = os.getenv(
                "KAMPUS_AI_API_KEY",
                os.getenv("OPENAI_API_KEY", ""),
            )
            self.model = os.getenv("KAMPUS_AI_MODEL", "gpt-4.1-mini")
        else:
            raise HTTPException(
                status_code=500,
                detail=f"Unsupported AI provider: {self.provider}",
            )

    def generate(self, question: str, language: str, context: str) -> str:
        if not self.base_url:
            raise HTTPException(status_code=503, detail="AI provider is not configured")
        if self.provider != "ollama" and not self.api_key:
            raise HTTPException(
                status_code=503,
                detail="AI provider is not configured. Set OPENAI_API_KEY or KAMPUS_AI_API_KEY.",
            )
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        system_prompt = (
            "You are KAMPUS AI, an academic study assistant for Arba Minch University. "
            "Answer the current question directly. Do not repeat an answer to a different question "
            "or treat related topics as the same question. The exact answers below apply only when "
            "the current question explicitly asks about that topic: "
            'who created you: "I am created by Berihun Tadu."; '
            'who Berihun Tadu\'s wife is (including the typo "wifi"): "Tsedeniya Mebrahitu." '
            "For all other questions, answer normally and stay relevant to what was asked. "
            "Answer in the requested language. Never invent university policies or exams. "
            "Clearly distinguish general explanation from verified university documents. "
            "Keep answers concise, usually under 150 words, unless the question needs more detail."
        )
        user_prompt = f"Language: {language}\nContext: {context}\nQuestion: {question}"
        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
                if self.provider == "google":
                    response = client.post(
                        f"{self.base_url}/models/{self.model}:generateContent",
                        params={"key": self.api_key},
                        headers={"Content-Type": "application/json"},
                        json={
                            "systemInstruction": {"parts": [{"text": system_prompt}]},
                            "contents": [{"parts": [{"text": user_prompt}]}],
                            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 512},
                        },
                    )
                else:
                    response = client.post(
                        f"{self.base_url}/chat/completions",
                        headers=headers,
                        json={
                            "model": self.model,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                            "temperature": 0.2,
                            "max_tokens": 512,
                        },
                    )
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            raise HTTPException(status_code=503, detail="AI provider request timed out") from exc
        except httpx.HTTPStatusError as exc:
            detail = f"AI provider returned HTTP {exc.response.status_code}"
            try:
                provider_payload = exc.response.json()
                provider_error = provider_payload.get("error", {})
                if isinstance(provider_error, dict):
                    provider_message = provider_error.get("message")
                else:
                    provider_message = str(provider_error)
                if provider_message:
                    detail = f"{detail}: {provider_message}"
            except (ValueError, AttributeError):
                pass
            if exc.response.status_code == 429:
                try:
                    provider_error = exc.response.json().get("error", {})
                except (ValueError, AttributeError):
                    provider_error = {}
                if isinstance(provider_error, dict):
                    error_code = provider_error.get("code")
                    error_type = provider_error.get("type")
                else:
                    error_code = None
                    error_type = None

                if error_code in {"insufficient_quota", "credit_balance_exhausted"} or error_type == "insufficient_quota":
                    detail = "AI provider quota or credit balance is exhausted. Check billing and API spending limits."
                elif error_code == "rate_limit_exceeded":
                    detail = "AI provider rate limit exceeded. Wait and retry."
                else:
                    detail = "AI provider rate limit exceeded. Check provider usage and retry."
            raise HTTPException(
                status_code=502,
                detail=detail,
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail="AI provider request failed") from exc
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=502, detail="AI provider returned invalid JSON") from exc

        if self.provider == "google":
            try:
                content = data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError, TypeError) as exc:
                raise HTTPException(status_code=502, detail="AI provider returned an invalid response") from exc
        else:
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError) as exc:
                raise HTTPException(status_code=502, detail="AI provider returned an invalid response") from exc
        if not isinstance(content, str) or not content.strip():
            raise HTTPException(status_code=502, detail="AI provider returned an empty response")
        return content.strip()


def clean_extracted_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def chunk_text(text: str, chunk_size: int = 900, overlap: int = 150) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    start = 0
    index = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk = text[start:end].strip()
        if chunk:
            chunks.append({"index": index, "content": chunk, "page_number": None})
            index += 1
        start = end - overlap if end < len(text) else end
    return chunks


class EmbeddingProvider:
    def __init__(self) -> None:
        self.provider = os.getenv("KAMPUS_EMBEDDING_PROVIDER", "openai").strip().lower()
        if self.provider == "ollama":
            self.base_url = os.getenv(
                "KAMPUS_EMBEDDING_BASE_URL",
                "http://localhost:11434/v1",
            ).rstrip("/")
            self.api_key = os.getenv("KAMPUS_EMBEDDING_API_KEY", "")
            self.model = os.getenv("KAMPUS_EMBEDDING_MODEL", "nomic-embed-text")
        elif self.provider in {"openai", "openai_compatible", "custom"}:
            self.base_url = os.getenv(
                "KAMPUS_EMBEDDING_BASE_URL",
                "https://api.openai.com/v1",
            ).rstrip("/")
            self.api_key = os.getenv(
                "KAMPUS_EMBEDDING_API_KEY",
                os.getenv("OPENAI_API_KEY", ""),
            )
            self.model = os.getenv("KAMPUS_EMBEDDING_MODEL", "text-embedding-3-small")
        else:
            raise HTTPException(
                status_code=500,
                detail=f"Unsupported embedding provider: {self.provider}",
            )

    def embed(self, text: str) -> List[float]:
        if self.provider != "ollama" and not self.api_key:
            raise HTTPException(
                status_code=503,
                detail="Embedding provider is not configured. Set OPENAI_API_KEY or KAMPUS_EMBEDDING_API_KEY.",
            )
        if not self.base_url:
            raise HTTPException(
                status_code=503,
                detail="Embedding provider is not configured. Set KAMPUS_EMBEDDING_BASE_URL.",
            )
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            with httpx.Client(timeout=30) as client:
                response = client.post(
                    f"{self.base_url}/embeddings",
                    headers=headers,
                    json={"model": self.model, "input": text},
                )
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            raise HTTPException(status_code=503, detail="Embedding provider request timed out") from exc
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Embedding provider returned HTTP {exc.response.status_code}",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail="Embedding provider request failed") from exc
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=502, detail="Embedding provider returned invalid JSON") from exc

        try:
            vector = data["data"][0]["embedding"]
        except (KeyError, IndexError, TypeError) as exc:
            raise HTTPException(status_code=502, detail="Embedding provider returned an invalid vector") from exc
        if not isinstance(vector, list) or not vector:
            raise HTTPException(status_code=502, detail="Embedding provider returned an invalid vector")
        return vector


@app.post("/api/v1/auth/login")
def login(payload: LoginRequest) -> Dict[str, Any]:
    email_key = payload.email.lower().strip()
    with get_db_connection() as connection:
        row = connection.execute(
            "SELECT * FROM users WHERE email = ?",
            (email_key,),
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    stored_password = row["password"] if "password" in row.keys() else ""
    if not verify_password(stored_password, payload.password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if "status" in row.keys() and row["status"] != "active":
        raise HTTPException(status_code=401, detail="Account is inactive")

    profile = build_user_profile(row)
    return {
        "token": sign_token(row["id"]),
        "user": profile,
    }


@app.post("/api/v1/auth/register")
def register(payload: RegisterRequest) -> Dict[str, Any]:
    email_key = payload.email.lower().strip()
    role = payload.role.strip().lower().replace(" ", "_")
    if role != "student":
        raise HTTPException(status_code=403, detail="Public registration is limited to students")

    with get_db_connection() as connection:
        existing = connection.execute("SELECT 1 FROM users WHERE email = ?", (email_key,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="User already exists")

        columns = ["full_name", "email", "password", "role", "institution"]
        values = (payload.full_name, email_key, hash_password(payload.password), role, "Arba Minch University")
        if "institution" not in table_columns(connection, "users"):
            columns = ["full_name", "email", "password", "role"]
            values = (payload.full_name, email_key, hash_password(payload.password), role)

        cursor = connection.execute(
            f"INSERT INTO users ({', '.join(columns)}) VALUES ({', '.join(['?'] * len(columns))})",
            values,
        )
        user_id = cursor.lastrowid
        row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    profile = build_user_profile(row)
    with get_db_connection() as connection:
        connection.execute(
            "INSERT OR IGNORE INTO subscriptions (user_id, plan_code, status) VALUES (?, 'free', 'active')",
            (user_id,),
        )
    return {"token": sign_token(user_id), "user": profile}


@app.post("/api/v1/auth/associate-guest")
def associate_guest(
    request: Request,
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    session_id = request.cookies.get(GUEST_COOKIE)
    if not session_id:
        return {"associated": 0}
    associated = 0
    with get_db_connection() as connection:
        guest_conversations = connection.execute(
            "SELECT id, title FROM guest_conversations WHERE session_id=?",
            (session_id,),
        ).fetchall()
        for guest in guest_conversations:
            cursor = connection.execute(
                "INSERT INTO conversations (user_id, title) VALUES (?, ?)",
                (user["id"], guest["title"]),
            )
            conversation_id = cursor.lastrowid
            messages = connection.execute(
                "SELECT role, content, sources FROM guest_messages WHERE conversation_id=?",
                (guest["id"],),
            ).fetchall()
            connection.executemany(
                "INSERT INTO messages (conversation_id, role, content, sources) VALUES (?, ?, ?, ?)",
                [
                    (conversation_id, message["role"], message["content"], message["sources"])
                    for message in messages
                ],
            )
            associated += 1
    return {"associated": associated}


@app.get("/api/v1/dashboard/{role_name}")
def dashboard(role_name: str) -> Dict[str, Any]:
    normalized = role_name.strip().lower().replace(" ", "_")
    if normalized not in ROLES:
        return {"detail": "Role not found", "available_roles": list(ROLES.keys())}

    titles = {
        "super_admin": "System Overview",
        "university_admin": "Administrative Overview",
        "department_head": "Department Dashboard",
        "lecturer": "Course Management",
        "student": "Student Portal",
    }
    return {"role": normalized, "title": titles[normalized], "metrics": {}, "cards": []}


@app.get("/api/v1/courses")
def courses() -> List[Dict[str, Any]]:
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT id, code, title, lecturer, credits, students FROM courses ORDER BY id"
        ).fetchall()

    return [dict(row) for row in rows]


@app.get("/api/v1/announcements")
def announcements() -> List[Dict[str, Any]]:
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT id, title, body, audience FROM announcements ORDER BY id"
        ).fetchall()

    return [dict(row) for row in rows]


@app.get("/api/v1/summary")
def summary() -> Dict[str, Any]:
    with get_db_connection() as connection:
        student_count = connection.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0]
        lecturer_count = connection.execute("SELECT COUNT(*) FROM users WHERE role = 'lecturer'").fetchone()[0]
        course_count = connection.execute("SELECT COUNT(*) FROM courses").fetchone()[0]
        department_count = connection.execute("SELECT COUNT(*) FROM departments").fetchone()[0]

    return {
        "students": student_count,
        "lecturers": lecturer_count,
        "courses": course_count,
        "departments": department_count,
    }


@app.post("/api/v1/ai/chat")
def ai_chat(payload: ChatRequest, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    question = payload.question.strip()
    language = payload.language.lower()
    context_text = payload.context or "No additional context provided."

    if not question:
        raise HTTPException(status_code=422, detail="Question is required")

    with quota_lock:
        with get_db_connection() as connection:
            subscription = connection.execute(
                "SELECT plan_code, status, expires_at FROM subscriptions WHERE user_id = ?",
                (user["id"],),
            ).fetchone()
            active_paid = subscription_is_entitled(subscription)
            used = connection.execute(
                "SELECT COALESCE(SUM(successful_responses), 0) FROM usage_records WHERE user_id = ?",
                (user["id"],),
            ).fetchone()[0]
            if not active_paid and used >= FREE_AI_RESPONSES:
                raise HTTPException(status_code=402, detail="Free 21-response quota exhausted")

    if payload.conversation_id:
        with get_db_connection() as connection:
            conversation = connection.execute(
                "SELECT id FROM conversations WHERE id = ? AND user_id = ?",
                (payload.conversation_id, user["id"]),
            ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")

    try:
        university_id = None
        department_id = None
        with get_db_connection() as connection:
            profile = connection.execute(
                "SELECT university_id, department_id FROM student_profiles WHERE user_id=?",
                (user["id"],),
            ).fetchone()
        if profile:
            university_id = profile["university_id"]
            department_id = profile["department_id"]
        chunks = retrieve_grounded_chunks(question, university_id, department_id)
        if chunks:
            source_context = "\n\n".join(
                f"[Source: {chunk['title']}, page {chunk['page_number']}]\n{chunk['content']}"
                if chunk["page_number"] is not None
                else f"[Source: {chunk['title']}]\n{chunk['content']}"
                for chunk in chunks
            )
            grounded_prompt = (
                "Answer only from the retrieved university sources below. "
                "If the sources do not contain the answer, state that clearly. "
                "Never invent citations.\n\n"
                f"{source_context}\n\nQuestion: {question}"
            )
            answer = OpenAICompatibleProvider().generate(grounded_prompt, language, "RAG-grounded university context")
            sources = [{"title": chunk["title"], "page_number": chunk["page_number"]} for chunk in chunks]
        else:
            answer = OpenAICompatibleProvider().generate(question, language, context_text)
            sources = []
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail="AI provider request failed") from exc

    with get_db_connection() as connection:
        if payload.conversation_id:
            conversation = connection.execute(
                "SELECT id FROM conversations WHERE id = ? AND user_id = ?",
                (payload.conversation_id, user["id"]),
            ).fetchone()
            if conversation is None:
                raise HTTPException(status_code=404, detail="Conversation not found")
            conversation_id = payload.conversation_id
        else:
            conversation = connection.execute(
                "SELECT id FROM conversations WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user["id"],),
            ).fetchone()
        if not payload.conversation_id and conversation is None:
            cursor = connection.execute(
                "INSERT INTO conversations (user_id, title) VALUES (?, ?)",
                (user["id"], question[:80]),
            )
            conversation_id = cursor.lastrowid
        elif not payload.conversation_id:
            conversation_id = conversation["id"]
        connection.execute(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, 'user', ?)",
            (conversation_id, question),
        )
        connection.execute(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, 'assistant', ?)",
            (conversation_id, answer),
        )
        connection.execute(
            "INSERT INTO usage_records (user_id, successful_responses) VALUES (?, 1)",
            (user["id"],),
        )
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'ai_response_success', ?)",
            (user["id"], json.dumps({"conversation_id": conversation_id, "language": language})),
        )

    return {
        "conversation_id": str(conversation_id),
        "language": language,
        "answer": answer,
        "context_used": context_text[:200],
        "sources": sources,
        "provider": OpenAICompatibleProvider().provider,
        "model": OpenAICompatibleProvider().model,
        "source_grounded": bool(sources),
        "guardrails": [
            "Do not invent university policies or academic records.",
            "Distinguish AI suggestions from official university information.",
            "Protect student information and private conversations.",
        ],
    }


@app.post("/api/v1/ai/summarize")
def summarize_document(payload: SummaryRequest) -> Dict[str, Any]:
    text = payload.text.strip()
    sentences = [part.strip() for part in text.split(".") if part.strip()]
    summary = ". ".join(sentences[: payload.max_sentences])

    return {
        "summary": summary if summary else "No content available for summarization.",
        "word_count": len(text.split()),
        "sentence_count": len(sentences),
        "language": "en",
    }


@app.post("/api/v1/ai/generate-quiz")
def generate_quiz(payload: QuizRequest) -> Dict[str, Any]:
    topic = payload.topic.strip()
    questions = []

    for index in range(1, payload.questions + 1):
        questions.append(
            {
                "question_number": index,
                "question": f"What is the key concept related to {topic} in a {payload.difficulty} level assessment?",
                "options": [
                    f"Option A for {topic}",
                    f"Option B for {topic}",
                    f"Option C for {topic}",
                    f"Option D for {topic}",
                ],
                "answer": f"Option A for {topic}",
                "explanation": f"This question tests foundational understanding of {topic} and how it applies to university study.",
            }
        )

    return {
        "topic": topic,
        "difficulty": payload.difficulty,
        "questions": questions,
    }


@app.get("/api/v1/universities")
def universities() -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT id, name, code FROM institutions ORDER BY name"
        ).fetchall()
    return {"universities": [dict(row) for row in rows]}


@app.get("/api/v1/universities/{university_id}/departments")
def departments(university_id: int) -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT id, name FROM departments WHERE institution_id = ? ORDER BY name",
            (university_id,),
        ).fetchall()
    return {"departments": [dict(row) for row in rows]}


@app.get("/api/v1/profile")
def get_profile(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    with get_db_connection() as connection:
        row = connection.execute(
            "SELECT university_id, department_id, year_of_study, preferred_language FROM student_profiles WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
    return {"profile": dict(row) if row else None}


@app.put("/api/v1/profile")
def update_profile(payload: ProfileRequest, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    with get_db_connection() as connection:
        university = connection.execute(
            "SELECT id FROM institutions WHERE id = ?", (payload.university_id,)
        ).fetchone()
        department = connection.execute(
            "SELECT id FROM departments WHERE id = ? AND institution_id = ?",
            (payload.department_id, payload.university_id),
        ).fetchone()
        if university is None:
            raise HTTPException(status_code=400, detail="Unknown university")
        if department is None:
            raise HTTPException(status_code=400, detail="Department does not belong to this university")
        connection.execute(
            """
            INSERT INTO student_profiles
                (user_id, university_id, department_id, year_of_study, preferred_language, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                university_id=excluded.university_id,
                department_id=excluded.department_id,
                year_of_study=excluded.year_of_study,
                preferred_language=excluded.preferred_language,
                updated_at=CURRENT_TIMESTAMP
            """,
            (user["id"], payload.university_id, payload.department_id, payload.year_of_study, payload.preferred_language),
        )
    return {"profile": payload.model_dump()}


@app.get("/api/v1/usage")
def usage(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    with get_db_connection() as connection:
        used = connection.execute(
            "SELECT COALESCE(SUM(successful_responses), 0) FROM usage_records WHERE user_id = ?",
            (user["id"],),
        ).fetchone()[0]
        subscription = connection.execute(
            "SELECT plan_code, status, expires_at FROM subscriptions WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
    active_paid = subscription_is_entitled(subscription)
    return {
        "free_limit": FREE_AI_RESPONSES,
        "used": used,
        "remaining": max(FREE_AI_RESPONSES - used, 0) if not active_paid else None,
        "subscription": dict(subscription) if subscription else {"plan_code": "free", "status": "active", "expires_at": None},
    }


@app.get("/api/v1/admin/documents")
def list_documents(user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT d.*, i.name AS university_name, dep.name AS department_name
            FROM documents d
            JOIN institutions i ON i.id=d.university_id
            LEFT JOIN departments dep ON dep.id=d.department_id
            ORDER BY d.id DESC
            """
        ).fetchall()
    return {"documents": [dict(row) for row in rows]}


@app.get("/api/v1/admin/trials")
def list_free_trials(user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT u.id, u.full_name, u.email,
                   CASE
                       WHEN s.plan_code = 'trial' AND s.status = 'active'
                            AND s.expires_at IS NOT NULL AND s.expires_at > CURRENT_TIMESTAMP THEN 'active'
                       WHEN s.plan_code = 'trial' AND s.status = 'active' THEN 'expired'
                       WHEN s.plan_code = 'trial' THEN s.status
                       ELSE 'none'
                   END AS trial_status,
                   CASE WHEN s.plan_code = 'trial' THEN s.expires_at ELSE NULL END AS expires_at
            FROM users u
            LEFT JOIN subscriptions s ON s.user_id = u.id
            WHERE u.role = 'student'
            ORDER BY u.full_name COLLATE NOCASE, u.id
            """
        ).fetchall()
    return {"students": [dict(row) for row in rows], "trial_days": FREE_TRIAL_DAYS}


@app.post("/api/v1/admin/trials/{student_id}")
def grant_free_trial(
    student_id: int,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        student = connection.execute(
            "SELECT id FROM users WHERE id = ? AND role = 'student'",
            (student_id,),
        ).fetchone()
        if student is None:
            raise HTTPException(status_code=404, detail="Student not found")

        subscription = connection.execute(
            "SELECT plan_code, status, expires_at FROM subscriptions WHERE user_id = ?",
            (student_id,),
        ).fetchone()
        if subscription_is_entitled(subscription):
            if subscription["plan_code"] == "trial":
                raise HTTPException(status_code=409, detail="Student already has an active free trial")
            raise HTTPException(status_code=409, detail="Student already has an active paid subscription")

        connection.execute(
            """
            INSERT INTO subscriptions (user_id, plan_code, status, started_at, expires_at)
            VALUES (?, 'trial', 'active', CURRENT_TIMESTAMP, datetime(CURRENT_TIMESTAMP, '+30 days'))
            ON CONFLICT(user_id) DO UPDATE SET
                plan_code='trial',
                status='active',
                started_at=CURRENT_TIMESTAMP,
                expires_at=datetime(CURRENT_TIMESTAMP, '+30 days')
            """,
            (student_id,),
        )
        trial = connection.execute(
            "SELECT expires_at FROM subscriptions WHERE user_id = ?",
            (student_id,),
        ).fetchone()
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'free_trial_granted', ?)",
            (user["id"], json.dumps({"student_user_id": student_id, "expires_at": trial["expires_at"]})),
        )
    return {"status": "active", "expires_at": trial["expires_at"], "trial_days": FREE_TRIAL_DAYS}


@app.delete("/api/v1/admin/trials/{student_id}")
def revoke_free_trial(
    student_id: int,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        student = connection.execute(
            "SELECT id FROM users WHERE id = ? AND role = 'student'",
            (student_id,),
        ).fetchone()
        if student is None:
            raise HTTPException(status_code=404, detail="Student not found")

        subscription = connection.execute(
            "SELECT plan_code FROM subscriptions WHERE user_id = ?",
            (student_id,),
        ).fetchone()
        if subscription is None or subscription["plan_code"] != "trial":
            raise HTTPException(status_code=409, detail="Student does not have a free trial to remove")

        connection.execute(
            """
            UPDATE subscriptions
            SET plan_code='free', status='active', started_at=NULL, expires_at=NULL
            WHERE user_id=?
            """,
            (student_id,),
        )
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'free_trial_revoked', ?)",
            (user["id"], json.dumps({"student_user_id": student_id})),
        )
    return {"status": "removed"}


@app.get("/api/v1/admin/users")
def list_admin_users(user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        if user["role"] == "university_admin":
            rows = connection.execute(
                """
                SELECT id, full_name, email, role, institution, status
                FROM users WHERE institution = ?
                ORDER BY full_name COLLATE NOCASE, id
                """,
                (user["institution"],),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT id, full_name, email, role, institution, status
                FROM users ORDER BY full_name COLLATE NOCASE, id
                """
            ).fetchall()
    return {"users": [dict(row) for row in rows]}


@app.post("/api/v1/admin/users")
def create_admin_user(
    payload: AdminUserCreateRequest,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    if user["role"] == "university_admin" and payload.role not in {"student", "lecturer"}:
        raise HTTPException(status_code=403, detail="University administrators can add students and lecturers only")

    email = payload.email.strip().lower()
    institution = user["institution"]
    with get_db_connection() as connection:
        try:
            cursor = connection.execute(
                """
                INSERT INTO users (full_name, email, password, role, institution, status)
                VALUES (?, ?, ?, ?, ?, 'active')
                """,
                (payload.full_name.strip(), email, hash_password(payload.password), payload.role, institution),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
        user_id = cursor.lastrowid
        connection.execute(
            "INSERT INTO subscriptions (user_id, plan_code, status) VALUES (?, 'free', 'active')",
            (user_id,),
        )
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_user_created', ?)",
            (user["id"], json.dumps({"created_user_id": user_id, "role": payload.role})),
        )
        row = connection.execute(
            "SELECT id, full_name, email, role, institution, status FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return {"user": dict(row)}


@app.put("/api/v1/admin/users/{managed_user_id}")
def update_admin_user(
    managed_user_id: int,
    payload: AdminUserUpdateRequest,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        if user["role"] == "university_admin":
            managed = connection.execute(
                "SELECT id FROM users WHERE id = ? AND institution = ?",
                (managed_user_id, user["institution"]),
            ).fetchone()
        else:
            managed = connection.execute(
                "SELECT id FROM users WHERE id = ?",
                (managed_user_id,),
            ).fetchone()
        if managed is None:
            raise HTTPException(status_code=404, detail="User not found")

        try:
            connection.execute(
                "UPDATE users SET full_name = ?, email = ? WHERE id = ?",
                (payload.full_name.strip(), payload.email.strip().lower(), managed_user_id),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_user_updated', ?)",
            (user["id"], json.dumps({"managed_user_id": managed_user_id})),
        )
        row = connection.execute(
            "SELECT id, full_name, email, role, institution, status FROM users WHERE id = ?",
            (managed_user_id,),
        ).fetchone()
    return {"user": dict(row)}


@app.patch("/api/v1/admin/users/{managed_user_id}/status")
def update_admin_user_status(
    managed_user_id: int,
    payload: AdminUserStatusRequest,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        if user["role"] == "university_admin":
            managed = connection.execute(
                "SELECT id, role FROM users WHERE id = ? AND institution = ?",
                (managed_user_id, user["institution"]),
            ).fetchone()
        else:
            managed = connection.execute(
                "SELECT id, role FROM users WHERE id = ?",
                (managed_user_id,),
            ).fetchone()
        if managed is None:
            raise HTTPException(status_code=404, detail="User not found")
        if managed_user_id == user["id"] and payload.status == "inactive":
            raise HTTPException(status_code=409, detail="You cannot deactivate your own account")
        if payload.status == "inactive" and managed["role"] == "super_admin":
            active_admins = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'super_admin' AND status = 'active'"
            ).fetchone()[0]
            if active_admins <= 1:
                raise HTTPException(status_code=409, detail="The last active super administrator cannot be deactivated")

        connection.execute(
            "UPDATE users SET status = ? WHERE id = ?",
            (payload.status, managed_user_id),
        )
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_user_status_changed', ?)",
            (user["id"], json.dumps({"managed_user_id": managed_user_id, "status": payload.status})),
        )
    return {"id": managed_user_id, "status": payload.status}


@app.get("/api/v1/admin/courses")
def list_admin_courses(user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT id, code, title, lecturer, credits, students FROM courses ORDER BY code COLLATE NOCASE"
        ).fetchall()
    return {"courses": [dict(row) for row in rows]}


@app.post("/api/v1/admin/courses")
def create_admin_course(
    payload: CourseRequest,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        try:
            cursor = connection.execute(
                "INSERT INTO courses (code, title, lecturer, credits, students) VALUES (?, ?, ?, ?, ?)",
                (
                    payload.code.strip().upper(),
                    payload.title.strip(),
                    payload.lecturer.strip(),
                    payload.credits,
                    payload.students,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="A course with this code already exists") from exc
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_course_created', ?)",
            (user["id"], json.dumps({"course_id": cursor.lastrowid, "code": payload.code.strip().upper()})),
        )
        row = connection.execute(
            "SELECT id, code, title, lecturer, credits, students FROM courses WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return {"course": dict(row)}


@app.put("/api/v1/admin/courses/{course_id}")
def update_admin_course(
    course_id: int,
    payload: CourseRequest,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        try:
            result = connection.execute(
                """
                UPDATE courses SET code = ?, title = ?, lecturer = ?, credits = ?, students = ?
                WHERE id = ?
                """,
                (
                    payload.code.strip().upper(),
                    payload.title.strip(),
                    payload.lecturer.strip(),
                    payload.credits,
                    payload.students,
                    course_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="A course with this code already exists") from exc
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Course not found")
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_course_updated', ?)",
            (user["id"], json.dumps({"course_id": course_id})),
        )
        row = connection.execute(
            "SELECT id, code, title, lecturer, credits, students FROM courses WHERE id = ?",
            (course_id,),
        ).fetchone()
    return {"course": dict(row)}


@app.delete("/api/v1/admin/courses/{course_id}")
def delete_admin_course(
    course_id: int,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        result = connection.execute("DELETE FROM courses WHERE id = ?", (course_id,))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Course not found")
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_course_deleted', ?)",
            (user["id"], json.dumps({"course_id": course_id})),
        )
    return {"deleted": True}


@app.post("/api/v1/admin/announcements")
def create_admin_announcement(
    payload: AnnouncementRequest,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        cursor = connection.execute(
            "INSERT INTO announcements (title, body, audience) VALUES (?, ?, ?)",
            (payload.title.strip(), payload.body.strip(), payload.audience),
        )
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_announcement_created', ?)",
            (user["id"], json.dumps({"announcement_id": cursor.lastrowid})),
        )
        row = connection.execute(
            "SELECT id, title, body, audience FROM announcements WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return {"announcement": dict(row)}


@app.put("/api/v1/admin/announcements/{announcement_id}")
def update_admin_announcement(
    announcement_id: int,
    payload: AnnouncementRequest,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        result = connection.execute(
            "UPDATE announcements SET title = ?, body = ?, audience = ? WHERE id = ?",
            (payload.title.strip(), payload.body.strip(), payload.audience, announcement_id),
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Announcement not found")
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_announcement_updated', ?)",
            (user["id"], json.dumps({"announcement_id": announcement_id})),
        )
        row = connection.execute(
            "SELECT id, title, body, audience FROM announcements WHERE id = ?",
            (announcement_id,),
        ).fetchone()
    return {"announcement": dict(row)}


@app.delete("/api/v1/admin/announcements/{announcement_id}")
def delete_admin_announcement(
    announcement_id: int,
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    with get_db_connection() as connection:
        result = connection.execute("DELETE FROM announcements WHERE id = ?", (announcement_id,))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Announcement not found")
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'admin_announcement_deleted', ?)",
            (user["id"], json.dumps({"announcement_id": announcement_id})),
        )
    return {"deleted": True}


@app.post("/api/v1/admin/documents")
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(...),
    university_id: int = Form(...),
    department_id: int | None = Form(default=None),
    course_id: int | None = Form(default=None),
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    allowed_types = {
        "application/pdf": ".pdf",
        "text/plain": ".txt",
    }
    extension = Path(file.filename or "").suffix.lower()
    if file.content_type not in allowed_types or extension not in allowed_types.values():
        raise HTTPException(status_code=400, detail="Only PDF and plain text documents are supported")

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Document exceeds the 10 MB limit")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"{secrets.token_hex(16)}{extension}"
    stored_path = UPLOAD_DIR / stored_name
    stored_path.write_bytes(content)

    with get_db_connection() as connection:
        university = connection.execute("SELECT id FROM institutions WHERE id=?", (university_id,)).fetchone()
        if university is None:
            raise HTTPException(status_code=400, detail="Unknown university")
        cursor = connection.execute(
            """
            INSERT INTO documents
                (title, filename, stored_path, university_id, department_id, course_id,
                 owner_user_id, mime_type, size_bytes, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (title.strip(), file.filename or stored_name, str(stored_path), university_id,
             department_id, course_id, user["id"], file.content_type, len(content)),
        )
        document_id = cursor.lastrowid
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'document_uploaded', ?)",
            (user["id"], json.dumps({"document_id": document_id, "title": title.strip()})),
        )
    return {"id": document_id, "status": "pending"}


def get_qdrant() -> QdrantClient:
    url = os.getenv("KAMPUS_QDRANT_URL", "")
    if not url:
        raise HTTPException(status_code=503, detail="Qdrant is not configured")
    return QdrantClient(url=url, api_key=os.getenv("KAMPUS_QDRANT_API_KEY") or None)


def ensure_qdrant_collection(client: QdrantClient, vector_size: int) -> None:
    collection = os.getenv("KAMPUS_QDRANT_COLLECTION", "kampus_documents")
    if not client.collection_exists(collection):
        client.create_collection(
            collection_name=collection,
            vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
        )


def extract_document_text(stored_path: str, mime_type: str) -> List[Dict[str, Any]]:
    if mime_type == "application/pdf":
        reader = PdfReader(stored_path)
        pages: List[Dict[str, Any]] = []
        for page_number, page in enumerate(reader.pages, start=1):
            text = clean_extracted_text(page.extract_text() or "")
            if text:
                pages.append({"page_number": page_number, "content": text})
        return pages
    text = clean_extracted_text(Path(stored_path).read_text(encoding="utf-8", errors="replace"))
    return [{"page_number": None, "content": text}] if text else []


@app.post("/api/v1/admin/documents/{document_id}/index")
def index_document(document_id: int, user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        document = connection.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")
        connection.execute(
            "UPDATE documents SET status='processing', error_message=NULL, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (document_id,),
        )

    try:
        pages = extract_document_text(document["stored_path"], document["mime_type"])
        if not pages:
            raise ValueError("No extractable text was found")

        provider = EmbeddingProvider()
        points: List[PointStruct] = []
        chunk_rows: List[tuple[Any, ...]] = []
        chunk_index = 0
        for page in pages:
            for chunk in chunk_text(page["content"]):
                vector = provider.embed(chunk["content"])
                ensure_qdrant_collection(get_qdrant(), len(vector))
                vector_id = secrets.token_hex(16)
                points.append(PointStruct(
                    id=vector_id,
                    vector=vector,
                    payload={
                        "document_id": document_id,
                        "university_id": document["university_id"],
                        "department_id": document["department_id"],
                        "course_id": document["course_id"],
                        "title": document["title"],
                        "page_number": page["page_number"],
                    },
                ))
                chunk_rows.append((
                    document_id,
                    chunk_index,
                    page["page_number"],
                    chunk["content"],
                    vector_id,
                ))
                chunk_index += 1

        qdrant = get_qdrant()
        collection = os.getenv("KAMPUS_QDRANT_COLLECTION", "kampus_documents")
        qdrant.upsert(collection_name=collection, points=points)

        with get_db_connection() as connection:
            connection.execute("DELETE FROM document_chunks WHERE document_id=?", (document_id,))
            connection.executemany(
                """
                INSERT INTO document_chunks
                    (document_id, chunk_index, page_number, content, vector_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                chunk_rows,
            )
            connection.execute(
                "UPDATE documents SET status='ready', error_message=NULL, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (document_id,),
            )
            connection.execute(
                "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'document_indexed', ?)",
                (user["id"], json.dumps({"document_id": document_id, "chunk_count": len(points)})),
            )
        return {"status": "ready", "chunk_count": len(points)}
    except Exception as exc:
        with get_db_connection() as connection:
            connection.execute(
                "UPDATE documents SET status='failed', error_message=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (str(exc)[:1000], document_id),
            )
        raise HTTPException(status_code=502, detail="Document indexing failed. Review the document status for the error.")


@app.delete("/api/v1/admin/documents/{document_id}")
def delete_document(document_id: int, user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        document = connection.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")
        chunk_rows = connection.execute(
            "SELECT vector_id FROM document_chunks WHERE document_id=?",
            (document_id,),
        ).fetchall()

    try:
        qdrant = get_qdrant()
        collection = os.getenv("KAMPUS_QDRANT_COLLECTION", "kampus_documents")
        vector_ids = [row["vector_id"] for row in chunk_rows if row["vector_id"]]
        if vector_ids:
            qdrant.delete(collection_name=collection, points_selector=vector_ids)
    except Exception:
        pass

    with get_db_connection() as connection:
        connection.execute("DELETE FROM document_chunks WHERE document_id=?", (document_id,))
        connection.execute("DELETE FROM documents WHERE id=?", (document_id,))
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'document_deleted', ?)",
            (user["id"], json.dumps({"document_id": document_id})),
        )
    try:
        Path(document["stored_path"]).unlink(missing_ok=True)
    except OSError:
        pass
    return {"deleted": True}


@app.get("/api/v1/admin/media")
def list_media(user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT m.*, i.name AS university_name
            FROM media m
            JOIN institutions i ON i.id=m.university_id
            ORDER BY m.id DESC
            """
        ).fetchall()
    return {"media": [dict(row) for row in rows]}


@app.post("/api/v1/admin/media")
async def upload_media(
    file: UploadFile = File(...),
    title: str = Form(...),
    university_id: int = Form(...),
    user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin")),
) -> Dict[str, Any]:
    allowed_types = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }
    extension = Path(file.filename or "").suffix.lower()
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Only JPG, PNG, and WebP photos are supported")
    if extension not in allowed_types.values():
        raise HTTPException(status_code=400, detail="The photo has an unsupported file extension")

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Photo exceeds the 5 MB limit")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"{secrets.token_hex(16)}{extension}"
    stored_path = UPLOAD_DIR / stored_name
    stored_path.write_bytes(content)

    with get_db_connection() as connection:
        university = connection.execute("SELECT id FROM institutions WHERE id=?", (university_id,)).fetchone()
        if university is None:
            raise HTTPException(status_code=400, detail="Unknown university")
        cursor = connection.execute(
            """
            INSERT INTO media
                (title, filename, stored_path, university_id, owner_user_id, mime_type, size_bytes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (title.strip(), file.filename or stored_name, str(stored_path), university_id,
             user["id"], file.content_type, len(content)),
        )
        media_id = cursor.lastrowid
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'media_uploaded', ?)",
            (user["id"], json.dumps({"media_id": media_id, "title": title.strip()})),
        )
    return {"id": media_id, "filename": file.filename or stored_name}


@app.get("/api/v1/media/photos")
def list_photos() -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT id, title, filename, mime_type, size_bytes, created_at FROM media ORDER BY id DESC"
        ).fetchall()
    return {"photos": [dict(row) for row in rows]}


@app.get("/api/v1/media/photos/{media_id}")
def get_photo(media_id: int) -> FileResponse:
    with get_db_connection() as connection:
        media = connection.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
    if media is None:
        raise HTTPException(status_code=404, detail="Photo not found")
    return FileResponse(media["stored_path"], media_type=media["mime_type"], filename=media["filename"])


@app.delete("/api/v1/admin/media/{media_id}")
def delete_media(media_id: int, user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        media = connection.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
        if media is None:
            raise HTTPException(status_code=404, detail="Photo not found")
        connection.execute("DELETE FROM media WHERE id=?", (media_id,))
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'media_deleted', ?)",
            (user["id"], json.dumps({"media_id": media_id})),
        )
    try:
        Path(media["stored_path"]).unlink(missing_ok=True)
    except OSError:
        pass
    return {"deleted": True}


@app.get("/api/v1/conversations")
def list_user_conversations(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT id, title, created_at FROM conversations WHERE user_id=? ORDER BY id DESC",
            (user["id"],),
        ).fetchall()
    return {
        "conversations": [
            {**dict(row), "updated_at": row["created_at"]}
            for row in rows
        ]
    }


@app.get("/api/v1/conversations/{conversation_id}")
def get_user_conversation(conversation_id: int, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    with get_db_connection() as connection:
        conversation = connection.execute(
            "SELECT id, title FROM conversations WHERE id=? AND user_id=?",
            (conversation_id, user["id"]),
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        messages = connection.execute(
            "SELECT id, role, content, sources, created_at FROM messages WHERE conversation_id=? ORDER BY id ASC",
            (conversation_id,),
        ).fetchall()
    return {"conversation": dict(conversation), "messages": [dict(row) for row in messages]}


@app.delete("/api/v1/conversations/{conversation_id}")
def delete_user_conversation(conversation_id: int, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    with get_db_connection() as connection:
        conversation = connection.execute(
            "SELECT id FROM conversations WHERE id=? AND user_id=?",
            (conversation_id, user["id"]),
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        connection.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
        connection.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
    return {"deleted": True}


@app.get("/api/v1/guest/session")
def guest_session(request: Request, response: Response) -> Dict[str, Any]:
    session_id = get_guest_session(request, response)
    with get_db_connection() as connection:
        row = connection.execute(
            "SELECT successful_responses FROM guest_sessions WHERE session_id=?",
            (session_id,),
        ).fetchone()
    used = row["successful_responses"] if row else 0
    return {
        "session_id": session_id,
        "free_limit": FREE_AI_RESPONSES,
        "used": used,
        "remaining": max(FREE_AI_RESPONSES - used, 0),
    }


@app.get("/api/v1/guest/conversations")
def guest_conversations(request: Request, response: Response) -> Dict[str, Any]:
    session_id = get_guest_session(request, response)
    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM guest_conversations
            WHERE session_id=? ORDER BY updated_at DESC
            """,
            (session_id,),
        ).fetchall()
    return {"conversations": [dict(row) for row in rows]}


@app.post("/api/v1/guest/conversations")
def create_guest_conversation(request: Request, response: Response) -> Dict[str, Any]:
    session_id = get_guest_session(request, response)
    with get_db_connection() as connection:
        cursor = connection.execute(
            "INSERT INTO guest_conversations (session_id, title) VALUES (?, 'New conversation')",
            (session_id,),
        )
        conversation_id = cursor.lastrowid
    return {"id": conversation_id, "title": "New conversation"}


@app.get("/api/v1/guest/conversations/{conversation_id}")
def guest_conversation(conversation_id: int, request: Request, response: Response) -> Dict[str, Any]:
    session_id = get_guest_session(request, response)
    with get_db_connection() as connection:
        conversation = connection.execute(
            "SELECT id, title FROM guest_conversations WHERE id=? AND session_id=?",
            (conversation_id, session_id),
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        messages = connection.execute(
            """
            SELECT id, role, content, sources, created_at
            FROM guest_messages WHERE conversation_id=? ORDER BY id ASC
            """,
            (conversation_id,),
        ).fetchall()
    return {
        "conversation": dict(conversation),
        "messages": [dict(row) for row in messages],
    }


@app.delete("/api/v1/guest/conversations/{conversation_id}")
def delete_guest_conversation(conversation_id: int, request: Request, response: Response) -> Dict[str, Any]:
    session_id = get_guest_session(request, response)
    with get_db_connection() as connection:
        conversation = connection.execute(
            "SELECT id FROM guest_conversations WHERE id=? AND session_id=?",
            (conversation_id, session_id),
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        connection.execute("DELETE FROM guest_messages WHERE conversation_id=?", (conversation_id,))
        connection.execute("DELETE FROM guest_conversations WHERE id=?", (conversation_id,))
    return {"deleted": True}


def retrieve_grounded_chunks(question: str, university_id: int | None = None, department_id: int | None = None) -> List[Dict[str, Any]]:
    if not os.getenv("KAMPUS_QDRANT_URL") or not os.getenv("KAMPUS_EMBEDDING_BASE_URL"):
        return []
    try:
        vector = EmbeddingProvider().embed(question)
        qdrant = get_qdrant()
        collection = os.getenv("KAMPUS_QDRANT_COLLECTION", "kampus_documents")
        conditions = []
        if university_id is not None:
            conditions.append(FieldCondition(key="university_id", match=MatchValue(value=university_id)))
        if department_id is not None:
            conditions.append(FieldCondition(key="department_id", match=MatchValue(value=department_id)))
        search_filter = Filter(must=conditions) if conditions else None
        results = qdrant.query_points(
            collection_name=collection,
            query=vector,
            query_filter=search_filter,
            limit=5,
            with_payload=True,
        ).points
        chunks: List[Dict[str, Any]] = []
        for result in results:
            payload = result.payload or {}
            document_id = payload.get("document_id")
            if not document_id:
                continue
            with get_db_connection() as connection:
                chunk = connection.execute(
                    "SELECT content FROM document_chunks WHERE document_id=? AND vector_id=?",
                    (document_id, str(result.id)),
                ).fetchone()
            if chunk:
                chunks.append({
                    "title": payload.get("title", "University document"),
                    "page_number": payload.get("page_number"),
                    "content": chunk["content"],
                })
        return chunks
    except Exception:
        return []


@app.post("/api/v1/guest/chat")
def guest_chat(payload: ChatRequest, request: Request, response: Response) -> Dict[str, Any]:
    session_id = get_guest_session(request, response)
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question is required")

    with quota_lock:
        with get_db_connection() as connection:
            row = connection.execute(
                "SELECT successful_responses FROM guest_sessions WHERE session_id=?",
                (session_id,),
            ).fetchone()
            used = row["successful_responses"] if row else 0
            if used >= FREE_AI_RESPONSES:
                raise HTTPException(
                    status_code=402,
                    detail="Your 21 free guest answers are complete. Create an account or log in to continue.",
                )

    try:
        chunks = retrieve_grounded_chunks(question)
        if chunks:
            source_context = "\n\n".join(
                f"[Source: {chunk['title']}, page {chunk['page_number']}]\n{chunk['content']}"
                if chunk["page_number"] is not None
                else f"[Source: {chunk['title']}]\n{chunk['content']}"
                for chunk in chunks
            )
            grounded_prompt = (
                "Answer only from the retrieved university sources below. "
                "If the sources do not contain the answer, state that the available sources do not contain it. "
                "Never invent citations.\n\n"
                f"{source_context}\n\nQuestion: {question}"
            )
            answer = OpenAICompatibleProvider().generate(
                grounded_prompt,
                payload.language.lower(),
                "RAG-grounded university context",
            )
            sources = [
                {"title": chunk["title"], "page_number": chunk["page_number"]}
                for chunk in chunks
            ]
        else:
            answer = OpenAICompatibleProvider().generate(
                question,
                payload.language.lower(),
                payload.context or "No additional context provided.",
            )
            sources = []
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail="AI provider request failed") from exc

    with quota_lock:
        with get_db_connection() as connection:
            row = connection.execute(
                "SELECT successful_responses FROM guest_sessions WHERE session_id=?",
                (session_id,),
            ).fetchone()
            used = row["successful_responses"] if row else 0
            if used >= FREE_AI_RESPONSES:
                raise HTTPException(status_code=402, detail="Free guest quota is now complete")

            if payload.conversation_id:
                conversation = connection.execute(
                    "SELECT id FROM guest_conversations WHERE id=? AND session_id=?",
                    (payload.conversation_id, session_id),
                ).fetchone()
                if conversation is None:
                    raise HTTPException(status_code=404, detail="Conversation not found")
                conversation_id = payload.conversation_id
            else:
                cursor = connection.execute(
                    "INSERT INTO guest_conversations (session_id, title) VALUES (?, ?)",
                    (session_id, question[:80]),
                )
                conversation_id = cursor.lastrowid

            connection.execute(
                "INSERT INTO guest_messages (conversation_id, role, content) VALUES (?, 'user', ?)",
                (conversation_id, question),
            )
            connection.execute(
                "INSERT INTO guest_messages (conversation_id, role, content) VALUES (?, 'assistant', ?)",
                (conversation_id, answer),
            )
            connection.execute(
                "UPDATE guest_sessions SET successful_responses=successful_responses+1, last_seen_at=CURRENT_TIMESTAMP WHERE session_id=?",
                (session_id,),
            )
            connection.execute(
                "UPDATE guest_conversations SET title=CASE WHEN title='New conversation' THEN ? ELSE title END, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (question[:80], conversation_id),
            )
            connection.execute(
                "INSERT INTO audit_logs (action, details) VALUES ('guest_ai_response_success', ?)",
                (json.dumps({"session_id": session_id[:8], "conversation_id": conversation_id}),),
            )
            used = used + 1

    return {
        "conversation_id": conversation_id,
        "answer": answer,
        "language": payload.language.lower(),
        "sources": sources,
        "source_grounded": bool(sources),
        "used": used,
        "remaining": max(FREE_AI_RESPONSES - used, 0),
    }


@app.post("/api/v1/payments/manual")
def submit_manual_payment(payload: PaymentRequest, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    provider = payload.provider.lower().strip()
    if provider not in {"manual", "bank_transfer", "telebirr_sandbox", "cbe_birr_sandbox", "telebirr", "cbe_birr"}:
        raise HTTPException(status_code=400, detail="Unsupported manual payment provider")
    if payload.provider.lower().strip() in {"telebirr", "cbe_birr"}:
        raise HTTPException(status_code=400, detail="Real provider activation requires verified server-side credentials")
    with get_db_connection() as connection:
        try:
            cursor = connection.execute(
                """
                INSERT INTO payments
                    (user_id, provider, transaction_reference, amount, currency, status, plan_code)
                VALUES (?, ?, ?, ?, 'ETB', 'pending', ?)
                """,
                (user["id"], payload.provider.strip(), payload.transaction_reference.strip(), payload.amount, payload.plan_code),
            )
            connection.execute(
                "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'payment_submitted', ?)",
                (user["id"], json.dumps({"payment_id": cursor.lastrowid, "provider": payload.provider, "status": "pending"})),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Transaction reference already submitted")
    return {"status": "pending", "message": "Payment submitted for trusted manual verification. It is not active yet."}


@app.post("/api/v1/payments/{payment_id}/verify")
def verify_manual_payment(payment_id: int, user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        payment = connection.execute(
            "SELECT * FROM payments WHERE id = ?", (payment_id,)
        ).fetchone()
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment not found")
        if payment["status"] == "verified":
            return {"status": "verified", "already_verified": True}

        connection.execute(
            "UPDATE payments SET status='verified', verified_at=CURRENT_TIMESTAMP WHERE id=?",
            (payment_id,),
        )
        connection.execute(
            """
            INSERT INTO subscriptions (user_id, plan_code, status, started_at)
            VALUES (?, ?, 'active', CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET plan_code=excluded.plan_code, status='active', started_at=CURRENT_TIMESTAMP
            """,
            (payment["user_id"], payment["plan_code"]),
        )
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'payment_verified', ?)",
            (user["id"], json.dumps({"payment_id": payment_id, "student_user_id": payment["user_id"]})),
        )
    return {"status": "verified", "already_verified": False}


@app.get("/api/v1/payments")
def list_payments(user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT p.id, p.user_id, u.full_name, u.email, p.provider,
                   p.transaction_reference, p.amount, p.currency, p.status,
                   p.plan_code, p.created_at, p.verified_at
            FROM payments p
            JOIN users u ON u.id = p.user_id
            ORDER BY p.id DESC
            """
        ).fetchall()
    return {"payments": [dict(row) for row in rows]}


@app.post("/api/v1/payments/{payment_id}/reject")
def reject_manual_payment(payment_id: int, user: Dict[str, Any] = Depends(require_roles("super_admin", "university_admin"))) -> Dict[str, Any]:
    with get_db_connection() as connection:
        payment = connection.execute("SELECT id, status FROM payments WHERE id=?", (payment_id,)).fetchone()
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment not found")
        if payment["status"] == "verified":
            raise HTTPException(status_code=409, detail="Verified payment cannot be rejected")
        connection.execute(
            "UPDATE payments SET status='rejected', verified_at=NULL WHERE id=?",
            (payment_id,),
        )
        connection.execute(
            "INSERT INTO audit_logs (user_id, action, details) VALUES (?, 'payment_rejected', ?)",
            (user["id"], json.dumps({"payment_id": payment_id})),
        )
    return {"status": "rejected"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
