# KAMPUS AI Development Status

## Completed

- FastAPI backend with SQLite-compatible local database
- Password hashing with Argon2
- Signed bearer access tokens
- Public student registration and login
- Server-side role authorization dependencies
- Arba Minch University and department seeding
- University and department lookup APIs
- Editable student academic profile APIs
- Persistent conversations and messages
- Atomic 21-successful-response free quota
- Failed requests do not increment usage
- Manual/sandbox payment submission with pending status
- Admin-only payment verification endpoint
- Audit log records
- Frontend auth integration without fake login fallback
- Frontend AI chat connected to authenticated backend API

## Verified

- Python 3.15.2
- Node.js 26.13.1
- Frontend production build passes
- 7 backend tests pass, including authentication, quota, and public role restrictions

## External dependencies and limitations

- PostgreSQL/Qdrant were not available in this environment; the application currently uses SQLite locally
- No real AI provider API key is configured; chat uses a clearly marked local non-production response
- Real Telebirr/CBE Birr credentials and provider verification APIs are not available
- Manual payment verification requires an authorized admin and does not claim provider verification
- RAG ingestion, embeddings, and document processing are not yet implemented

## Run locally

```powershell
cd C:\Users\bt\Desktop\kampus-ai\backend
.\venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
cd C:\Users\bt\Desktop\kampus-ai\frontend
npm run dev
```

Open `http://localhost:5173`.

## Next tasks

1. Add document upload, extraction, chunking, and permission tables.
2. Add RAG retrieval and an OpenAI-compatible model provider adapter.
3. Add university admin document/course management.
4. Add Amharic interface translations and conversational onboarding.
5. Replace SQLite with PostgreSQL for production and add Alembic migrations.
6. Perform security review, real payment integration, deployment validation, and operational monitoring.
