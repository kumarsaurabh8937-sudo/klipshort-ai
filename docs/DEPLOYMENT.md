# Deployment Guide

## Frontend — Vercel

1. Push the `frontend/` folder to GitHub
2. Import repo in Vercel dashboard → set **Root Directory** to `frontend`
3. Add all `NEXT_PUBLIC_*` environment variables
4. Deploy

## Backend — Railway

1. Create new Railway project
2. Add service from GitHub (`backend/` directory)
3. Add **Redis** plugin from Railway marketplace
4. Set env vars (copy from `.env.example`)
5. Set start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
6. Add **Celery Worker** service: `celery -A tasks.celery_app worker --loglevel=info -Q video_processing,celery`
7. Add **Celery Beat** service: `celery -A tasks.celery_app beat --loglevel=info`

## Cloudflare R2 Setup

1. Use the existing R2 bucket configured in your backend environment; do not rename or recreate it
2. Apply lifecycle rules: Dashboard → R2 → bucket → Settings → Lifecycle
   - Copy rules from `infrastructure/r2-lifecycle-rules.json`
3. Create API token with Object Read + Write permissions
4. (Optional) Add custom domain for public URL

## Firebase Setup

1. Create Firebase project at console.firebase.google.com
2. Enable **Authentication** providers: Google, Email/Password, Phone
3. Create **Firestore** database (production mode)
4. Apply security rules from `infrastructure/firebase-rules/firestore.rules`
5. Generate **Admin SDK** service account key → Project Settings → Service Accounts
6. Add the JSON key values to backend `.env`

## Environment file locations

- Copy the root `.env.example` to `.env` and configure backend credentials there.
- Copy `frontend/.env.local.example` to `frontend/.env.local` and use only public web configuration there.
- API and Celery load `backend/.env` first, then the root `.env`. Existing process variables take precedence.
- Use a valid Firebase service account key, with escaped `\n` newlines in `FIREBASE_ADMIN_PRIVATE_KEY`.
- `R2_PUBLIC_URL` is optional because authenticated downloads use presigned URLs.
- The worker must consume both `video_processing` and `celery` queues to run video tasks and scheduled cleanup.

## Local Development

For the configured Windows checkout, double-click `start-local.bat`. It uses Python 3.14 in `backend/venv` and Redis 5 on port 6380. See `LOCAL-SETUP.txt`. The Dockerfile now uses Python 3.14 to match the pinned dependencies; a Docker build has not been run during this local verification.

Before starting, fill in the root `.env` and `frontend/.env.local` files as described above.


```bash
# 1. Start Redis + backend services
docker compose up --build -d

# 2. Frontend
cd frontend
npm install
npm run typecheck
npm run lint
npm run build
npm run dev       # → http://localhost:3000

# 3. Backend (without Docker)
cd ../backend
pip install -r requirements.txt
uvicorn main:app --reload   # → http://localhost:8000/docs
```

## Startup regression checks

With the backend requirements installed, run from `backend/`:

```bash
python -m unittest discover -s tests -v
```

These checks cover API access controls, CORS, environment loading and health reporting with simulated dependency responses. A separate startup check can run without credentials, but `/health` reports `degraded` until Redis and Firestore respond. Real upload, processing and download tests still require valid Firebase/R2 settings and a running Redis/worker stack.
