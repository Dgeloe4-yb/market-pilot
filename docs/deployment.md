# Deployment

This document describes a generic deployment shape. Adapt it to your own authorized infrastructure and secret-management system.

## Runtime configuration

Provide required values as process environment variables. Use `.env.example` only as a reference; the application does not automatically load `.env` files. Keep provider credentials in your deployment platform's secret store and never commit them.

Set production cookies and CORS deliberately:

- `COOKIE_SECURE=1` when the public site is served over HTTPS.
- `CORS_ORIGINS=https://example.com` when the browser and API use different origins.
- `APP_DB` to a writable database location managed outside the repository checkout.
- Provider keys only for connectors and model-backed workflows you are authorized to use.

## API process

Run the FastAPI service on a loopback interface so that only the reverse proxy can reach it directly:

```powershell
python -m uvicorn api.app:app --host 127.0.0.1 --port 8001
```

Use your service manager to restart the process on failure and to supply environment variables without writing secrets into source-controlled files.

## Frontend and reverse proxy

Build the frontend with `npm.cmd ci` and `npm.cmd run build`, then serve the generated `dist` directory through your web server. Configure the reverse proxy for `https://example.com` so that requests under `/api` are forwarded to `http://127.0.0.1:8001` and all other application routes fall back to `index.html`.

Terminate TLS at the reverse proxy. Do not expose the development server or the FastAPI loopback port directly to the public internet.

## Pre-release checks

- Run the frontend production build and all affected backend test scripts.
- Confirm `/api/health` through the reverse proxy.
- Scan the checkout and reachable Git history for credentials.
- Confirm no raw data, user images, databases, logs, or production output are included.
