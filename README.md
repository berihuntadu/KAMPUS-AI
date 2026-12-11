# KAMPUS AI

Student-first AI learning platform built with FastAPI and TypeScript/Vite.

## Windows local startup

Copy `backend/.env.example` to `backend/.env` and set `KAMPUS_BOOTSTRAP_ADMIN_EMAIL` and `KAMPUS_BOOTSTRAP_ADMIN_PASSWORD` to a local admin account before starting the API. Demo users and sample academic data are not created automatically.

```powershell
cd C:\Users\bt\Desktop\kampus-ai\backend
.\venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
cd C:\Users\bt\Desktop\kampus-ai\frontend
npm run dev -- --host localhost
```

Local URLs:

- Frontend: http://localhost:5173
- Guest chat: http://localhost:5173/#chat
- API docs: http://127.0.0.1:8000/docs

## Guest access

Guests receive a server-created HTTP-only session and 21 successful answers. Quota is checked and incremented on the backend only after AI generation succeeds. Failed and cancelled requests do not increment quota. Anonymous identity is practical but cannot prevent all account abuse or cookie deletion.

## AI provider

Copy `backend/.env.example` to `backend/.env` and configure:

```env
KAMPUS_AI_BASE_URL=http://localhost:11434/v1
KAMPUS_AI_API_KEY=
KAMPUS_AI_MODEL=llama3
KAMPUS_EMBEDDING_BASE_URL=http://localhost:11434/v1
KAMPUS_EMBEDDING_MODEL=nomic-embed-text
KAMPUS_QDRANT_URL=http://localhost:6333
KAMPUS_QDRANT_COLLECTION=kampus_documents
```

OpenAI is the default chat and embedding provider. Configure `OPENAI_API_KEY` or the KAMPUS-specific key variables in `backend/.env`. Set `KAMPUS_AI_PROVIDER=ollama` and `KAMPUS_EMBEDDING_PROVIDER=ollama` to use local Ollama models instead. API keys remain on the backend and are never sent to the frontend.

## Qdrant and optional local infrastructure

Docker availability may be limited on Windows. When Docker is available:

```powershell
cd C:\Users\bt\Desktop\kampus-ai
docker compose -f infrastructure\docker-compose.yml up -d
```

Qdrant dashboard: http://127.0.0.1:6333/dashboard

PostgreSQL and Qdrant services are available for future migration. The current application still uses SQLite and applies compatibility migrations at startup.

## Tests

```powershell
cd C:\Users\bt\Desktop\kampus-ai\backend
.\venv\Scripts\python.exe -m pytest tests/test_app.py -q
```

```powershell
cd C:\Users\bt\Desktop\kampus-ai\frontend
npm run build
```

## RAG administration

Super and university administrators can use authenticated API routes:

- `GET /api/v1/admin/documents`
- `POST /api/v1/admin/documents`
- `POST /api/v1/admin/documents/{id}/index`
- `DELETE /api/v1/admin/documents/{id}`

Only PDF and plain text files up to 10 MB are accepted. Indexing requires embedding and Qdrant configuration.

## Admin content management

Super and university administrators can open `Dashboard -> Content` to:

- Upload PDF or plain-text learning documents
- Index documents for AI retrieval
- Delete documents
- Upload JPG, PNG, or WebP campus photos
- Delete uploaded photos

Photo and document uploads require authentication. Photos are limited to 5 MB and documents are limited to 10 MB.

## Admin data management

Super and university administrators can open `Dashboard -> Manage` to add, edit, and deactivate student/staff accounts, create/edit/delete courses, and publish/edit/delete announcements. University administrators can create student and lecturer accounts; super administrators can also create administrative roles. Dashboard totals come from saved records rather than sample statistics.

## Admin free-trial management

Super and university administrators can open `Dashboard -> Trials` to grant a registered student a 30-day premium trial or remove a trial early. Trial access expires automatically; after expiry or removal, the student's normal free AI-response limit applies again. An active paid subscription cannot be replaced with a trial.

## Deploying publicly on Render

The root `render.yaml` defines a Render Blueprint with a FastAPI service and a static Vite site. Deploy it as follows:

1. Push the project to a GitHub repository.
2. Sign in to Render, choose **New → Blueprint**, and connect the repository containing `render.yaml`.
3. During setup, enter the required values when prompted:
   - `KAMPUS_BOOTSTRAP_ADMIN_EMAIL` and `KAMPUS_BOOTSTRAP_ADMIN_PASSWORD`: credentials for the first administrator. Use a unique, strong password.
   - `OPENAI_API_KEY`: your server-side AI provider key.
   - `KAMPUS_CORS_ORIGINS`: the exact HTTPS URL of the frontend static site.
   - `VITE_API_BASE_URL`: the exact HTTPS URL of the backend web service.
4. Create the Blueprint and wait for both services to finish building. If you did not have the service URLs when prompted, copy them from each service's Render dashboard, set the two URL variables above, and redeploy.
5. Open the frontend URL, sign in with the bootstrap administrator, and confirm the dashboard and API are working.
6. Remove `KAMPUS_BOOTSTRAP_ADMIN_PASSWORD` from the backend service's Render environment after the first successful login. The administrator account remains in the persistent database.
7. Open `Dashboard -> Trials` when you need to grant or remove a student's 30-day trial.

The backend uses SQLite and local file uploads, so the Blueprint attaches a persistent disk at `/var/data`. This requires a paid Render web-service plan and keeps the backend to one instance; do not scale it horizontally. The frontend is a static site. Keep `KAMPUS_TOKEN_SECRET` generated by the Blueprint, and do not commit `.env` files.

The Render configuration enables secure cross-site guest cookies. For a custom domain, use HTTPS and set `KAMPUS_CORS_ORIGINS` to the exact frontend origin. The default setup supports AI chat; document retrieval/indexing additionally requires a hosted Qdrant instance configured with `KAMPUS_QDRANT_URL` and `KAMPUS_QDRANT_API_KEY`. `KAMPUS_DATABASE_URL` is not used by the current SQLite implementation.

## Deploying the frontend on GitHub Pages

GitHub Pages hosts only the frontend. Deploy the FastAPI backend separately first; the backend can use the existing Render Blueprint in `render.yaml`.

1. Create a GitHub repository and push the project to its `main` branch.
2. In GitHub, open **Settings -> Pages** and set **Source** to **GitHub Actions**.
3. Deploy the backend to Render and copy its public HTTPS URL, for example `https://kampus-ai-api.onrender.com`.
4. In GitHub, open **Settings -> Secrets and variables -> Actions -> Variables**.
5. Add a repository variable named `VITE_API_BASE_URL` with the backend URL. Do not include a trailing slash.
6. Open **Actions**, run **Deploy KAMPUS AI frontend to GitHub Pages**, and wait for both the build and deploy jobs to finish.
7. Open the Pages URL shown in the GitHub Pages environment. For a normal project repository, it will be `https://YOUR-USERNAME.github.io/YOUR-REPOSITORY/`.
8. Configure the Render backend `KAMPUS_CORS_ORIGINS` variable with the exact Pages URL, including `/` only if the URL ends in `/` according to GitHub. Redeploy the backend.
9. Test guest chat, login, and dashboard requests. If Pages reports the site but API requests fail, verify `VITE_API_BASE_URL`, CORS, and the backend `/health` endpoint.
