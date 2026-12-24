# LinkedIn AI Content Creator — Backend (FastAPI)

The backend for the React Native app in `../linkedinApp`. It owns everything the app must not hold: AI keys, LinkedIn OAuth tokens, the approval gate, and publishing.

## Core flow

```
App: POST /content-jobs {prompt, prefs}
  -> API creates Post(status=RESEARCHING) + ContentJob, enqueues worker task, returns {jobId, postId}
  -> Worker: research (web search, real sources) -> GENERATING -> draft text + hashtags + image prompt
             -> generate image -> store durably -> PostVersion v1 -> PENDING_APPROVAL -> notification
App polls GET /content-jobs/{jobId} (shows progress stages) -> shows preview
App: POST /posts/{id}/approve {version, idempotencyKey}
  -> server checks owner + version is current + LinkedIn connected -> APPROVED -> PUBLISHING (worker)
  -> LinkedIn API -> PUBLISHED (with LinkedIn URL) or FAILED (retryable)
App: POST /posts/{id}/reject {version} -> REJECTED (terminal, never publishable)
```

Rules enforced server-side:
- The allowed status changes are defined in `app/modules/content/state_machine.py`. A rejected post can never move to approved or published.
- Approval is tied to a version. Editing the text or regenerating the image creates a new version and clears the earlier approval.
- An approval carries an idempotency key, so a double tap or a network retry never posts twice.
- Publishing always uses the LinkedIn account the user connected. No profile ID is hardcoded.

## Folder structure

```
linkedinApp-Backend/
├── app/
│   ├── main.py                  # app factory, CORS, router mount, /health
│   ├── core/                    # config (env settings), security (JWT, hashing, token encryption), logging, exceptions
│   ├── db/                      # SQLAlchemy async engine/session, declarative Base
│   ├── api/
│   │   ├── deps.py              # get_db, get_current_user
│   │   └── v1/router.py         # mounts every module router under /api/v1
│   ├── modules/                 # one folder per domain: router -> service -> repository -> models
│   │   ├── auth/                # signup, login, refresh, logout, forgot-password OTP, reset, change password
│   │   ├── users/               # profile (name, avatar), preferences (tone, length, hashtags, saved prompt, notif toggles)
│   │   ├── linkedin/            # OAuth connect/callback/status/disconnect, client.py wraps LinkedIn REST API
│   │   ├── content/             # content jobs, posts, versions, sources, state_machine.py
│   │   ├── publishing/          # approve / reject / publish attempts, idempotency
│   │   └── notifications/       # in-app notification feed
│   ├── integrations/            # third-party adapters, swappable
│   │   ├── ai/                  # llm_client, research (web search), image_generator, prompts
│   │   ├── storage/             # local / S3 image storage behind one interface
│   │   └── email/               # OTP + transactional email
│   ├── workers/                 # ARQ background tasks: generation pipeline, publishing
│   └── shared/                  # enums (mirror frontend statuses), pagination
├── migrations/                  # Alembic
├── tests/                       # unit/ (pure logic), api/ (HTTP)
├── scripts/                     # seed_dev_data.py etc.
├── media/                       # local image storage in development
├── .env.example  requirements.txt  Dockerfile  docker-compose.yml
```

Inside each module:
- `router.py` handles HTTP only.
- `schemas.py` holds the Pydantic request and response models.
- `service.py` holds the business rules.
- `repository.py` holds the database queries.
- `models.py` holds the SQLAlchemy tables.

Routers never touch the database directly.

## Data model (planned)

| Table | Key fields |
|---|---|
| users | id, full_name, email (unique), password_hash, avatar_url, is_verified |
| user_preferences | user_id, default_tone, default_length, hashtag_pref, saved_prompt, notif_* toggles |
| refresh_tokens | user_id, token_hash, expires_at, revoked_at |
| password_reset_otps | user_id, code_hash, expires_at, attempts, used_at |
| linkedin_accounts | user_id, member_urn, name, email, headline, avatar_url, access_token_enc, refresh_token_enc, expires_at |
| content_jobs | id, user_id, prompt, audience, tone, length, language, goal, instructions, stage, error |
| posts | id, user_id, job_id, topic, status, current_version, linkedin_post_url, published_at |
| post_versions | post_id, version, post_text, hashtags[], image_url, image_prompt, created_at |
| post_sources | post_version_id, title, url |
| publish_attempts | post_id, version, idempotency_key (unique), status, linkedin_response, error |
| notifications | user_id, type, title, message, post_id, read_at, created_at |

## API map (frontend screen → endpoint)

| Screen | Endpoint |
|---|---|
| SignUp | `POST /auth/signup` |
| Login | `POST /auth/login` → access + refresh token |
| (session) | `POST /auth/refresh`, `POST /auth/logout` |
| ForgotPassword | `POST /auth/forgot-password` (emails 6-digit OTP) |
| OtpVerification | `POST /auth/verify-otp` → short-lived reset token |
| ResetPassword | `POST /auth/reset-password` |
| ChangePassword | `POST /auth/change-password` |
| Profile / ProfileDetail | `GET/PATCH /users/me`, `POST /users/me/avatar`, `GET/PATCH /users/me/preferences` |
| ConnectLinkedInModal / LinkedInAccountCard | `GET /linkedin/connect-url`, `GET /linkedin/callback`, `GET /linkedin/status`, `DELETE /linkedin` |
| CreatePost | `POST /content-jobs`, `GET /content-jobs/{jobId}` |
| Dashboard | `GET /posts/stats`, `GET /posts?limit=5`, `GET /content-jobs/active` |
| Posts (filters + search) | `GET /posts?status=&q=&cursor=` |
| PostDetail | `GET /posts/{id}`, `PATCH /posts/{id}`, `POST /posts/{id}/regenerate-image`, `POST /posts/{id}/regenerate-draft`, `DELETE /posts/{id}` |
| Approve / Reject | `POST /posts/{id}/approve`, `POST /posts/{id}/reject` |
| NotificationHistory | `GET /notifications`, `POST /notifications/read-all`, `DELETE /notifications` |

## Decisions

- **Async FastAPI + PostgreSQL + Redis/ARQ**: a generation run takes 20–60 s, so it never runs inside a request. The app polls the job instead.
- **n8n**: the AI pipeline lives in `integrations/ai` and `workers/`, not in n8n, so the approval gate and LinkedIn tokens stay in one trusted service. The existing n8n workflow is the reference for the prompts and the output shape (`topic, linkedin_post, image_prompt, sources`).
- **Auth**: email + password with JWT. Access tokens are short-lived and refresh tokens are rotated and stored hashed. Signing in to the app and connecting a LinkedIn account are separate flows.

## Deploy

See [RAILWAY.md](RAILWAY.md).

## Run

```bash
cp .env.example .env
docker compose up -d db redis
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload
arq app.workers.worker.WorkerSettings   # separate terminal
pytest
```
