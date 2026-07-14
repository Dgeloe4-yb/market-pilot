# Architecture

Market Pilot is split into a React interface and a Python research service. The product is a prototype: the repository shows the workflow and safety boundaries, while model-backed or connector-backed runs require credentials supplied by the operator.

## Frontend

The frontend is built with React 18, Vite 5, and Tailwind CSS 4. It renders the research workflow, de-identified persona cards, evidence views, and final reports. Browser requests use the same-origin `/api` path. During local development, Vite proxies that path to the FastAPI service at `http://localhost:8001`.

## API

The FastAPI application lives under `collector/api`. It provides authentication, job execution, report retrieval, and a health endpoint. Runtime configuration comes from process environment variables; the application does not automatically load `.env` files.

## Research flow

```text
authorized public-signal collection
  -> masking and de-identification
  -> research-panel construction
  -> evidence-aware question answering
  -> aggregation with limitations
  -> report rendering
```

- Collection prepares source-grounded signals from an operator-authorized provider.
- Masking removes or replaces personal identifiers before user-facing output.
- Panel construction selects and labels direct or contextual evidence.
- Answering uses the research question together with the selected evidence.
- Aggregation separates deterministic counts from model-written synthesis and retains uncertainty notes.
- The frontend renders the resulting evidence, personas, and report.

## Data boundary

The public repository must not contain credentials, raw collected data, user images, local databases, or production run output. Examples must be synthetic or explicitly sanitized.
