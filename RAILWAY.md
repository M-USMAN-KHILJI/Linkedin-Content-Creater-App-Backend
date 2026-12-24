# Put the backend on Railway

The `Dockerfile` does the technical work: it installs everything, updates the database tables and starts the server.

## 1. Create the project

1. Push this backend to GitHub. `.env` is not pushed, and it must stay that way.
2. On railway.com: **New Project → Deploy from GitHub repo** and choose this repository. The first deploy fails because the variables are missing. That is normal.
3. In the same project add **Database → PostgreSQL**. Keep its name `Postgres`.

## 2. Settings of the backend service

1. **Networking → Generate Domain.** This is your address, for example `https://something.up.railway.app`.
2. **Healthcheck path:** `/health`
3. **Replicas:** keep 1.
4. **Add a volume** to the backend service with mount path `/data`. Post images are kept there. Without it they are lost at every deploy.

## 3. Variables of the backend service

Open **Variables → Raw Editor**, paste this and fill it in:

```
DATABASE_URL=${{Postgres.DATABASE_URL}}
JWT_SECRET_KEY=
TOKEN_ENCRYPTION_KEY=
ADMIN_EMAIL=
ADMIN_PASSWORD=
GEMINI_API_KEY=
TAVILY_API_KEY=
POLLINATIONS_API_KEY=
LINKEDIN_CLIENT_ID=
LINKEDIN_CLIENT_SECRET=
EMAIL_FROM=
BREVO_API_KEY=
FIREBASE_PROJECT_ID=
FIREBASE_PRIVATE_KEY_ID=
FIREBASE_PRIVATE_KEY=
FIREBASE_CLIENT_EMAIL=
FIREBASE_CLIENT_ID=
```

- Do not copy `DATABASE_URL` or `LINKEDIN_REDIRECT_URI` from your `.env`. They point to your computer.
- `ADMIN_PASSWORD`: at least 12 characters.
- Make the two secret keys on your computer, from this folder. Never reuse the ones in `.env`:

```
.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"
.venv\Scripts\python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

The first is `JWT_SECRET_KEY`, the second is `TOKEN_ENCRYPTION_KEY`. Do not change `TOKEN_ENCRYPTION_KEY` later: saved API keys and LinkedIn connections could not be read any more.

If a value is unsafe or missing, the deploy stops and the log says which variable to fix ("Fix these Railway variables: ...").

## 4. Email

New users must open an activation link sent by email. Railway blocks normal email (SMTP, which Gmail uses) on the Free, Trial and Hobby plans.

- **Free, Trial or Hobby plan:** make an account on brevo.com, verify your sender address there, create an API key, and set `BREVO_API_KEY` and `EMAIL_FROM`.
- **Pro plan:** you can leave out `BREVO_API_KEY` and add `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER` and `SMTP_PASSWORD` from your `.env`.

## 5. LinkedIn

In the LinkedIn developer portal, open your app → **Auth** and add this redirect URL with your own address:

```
https://something.up.railway.app/api/v1/linkedin/callback
```

## 6. Check it

Open `https://something.up.railway.app/health`. It must show `{"status":"ok"}`.

## 7. Connect the mobile app

In `linkedinApp/.env` change the address, then start Metro with `npm run start:clean` and build the app again:

```
API_BASE_URL=https://something.up.railway.app/api/v1
```

## Good to know

- The Railway database starts empty. Accounts and posts on your computer are not copied.
- API keys saved in the admin panel are kept in the Railway database, so they survive a deploy.
- Every push to GitHub deploys again.
