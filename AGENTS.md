# Market Pilot Codex Instructions

This file is the project-level Codex handoff for `D:\market pilot`.
Keep volatile session progress in `handoff.md`; keep durable repo rules here.

## Project Shape

- Product: Market Pilot, a marketing research product that builds virtual user panels from real scraped data and produces traceable research reports.
- Frontend: Vite + React + Tailwind v4, served on port `5173`.
- Backend/API: FastAPI under `collector/api`, served on port `8001`.
- API routing: frontend calls same-origin `/api`; Vite proxies `/api` to `http://localhost:8001`.
- Current active design direction: dark Linear-like interface, restrained typography, indigo accents, glass panels, and real product UI mocks as evidence.

## Start Commands

Run backend from the collector directory:

```powershell
Set-Location "D:\market pilot\collector"
python -m uvicorn api.app:app --port 8001
```

Run frontend from the repo root:

```powershell
Set-Location "D:\market pilot"
npm.cmd run dev
```

Use `npm.cmd` in PowerShell. If port `8001` is already occupied, prefer stopping the existing backend in the same terminal with Ctrl+C. Only force-kill a listener when the user agrees or when it is clearly the stale project server.

## Verification

- Frontend build: `npm.cmd run build`
- Backend/auth tests, when relevant: run the focused Python test file from `collector`.
- For UI work, verify DOM/state and run a build at minimum. Browser screenshots are helpful, but this project has known preview limitations described below.

## Collaboration Boundaries

This workspace may be shared by multiple sessions. Do not use `git add -A`.
Stage only files you intentionally changed.

Current UI split, when the `feat/ui-polish` handoff is active:

- Home session owns `src/pages/Home.jsx` and `src/components/ProductShowcase.jsx`, `BlurText.jsx`, `ShinyText.jsx`, `RotatingText.jsx`, `SpotlightCard.jsx`.
- Tech session owns `src/pages/Tech.jsx` and newly created `Tech*` components.
- `src/index.css` is shared and high risk. Prefer component-level classes or inline styles. If global CSS is necessary, append a clearly scoped block and do not rewrite another session's block.
- Shared components such as `SpotlightCard`, `BlurText`, `ShinyText`, `RotatingText`, and `Icons.jsx` are read-only unless the user explicitly asks for a shared-component change.

## Design Rules

- Avoid saturated purple/pink gradients, emoji-as-icons, and generic AI-looking decoration.
- Favor restraint, whitespace, crisp hierarchy, and a premium dark interface.
- Use the existing theme tokens in `src/index.css` for color changes instead of hard-coding a new palette throughout components.
- Chinese display headings use the project's display font direction; body text should remain readable and compact.
- Marketing copy should emphasize real data, traceability, non-fabrication, and the willingness to mark unknowns as `NA`.
- When using demo data, label it as demo/sanitized. Do not present roadmap capabilities as already shipped.

## Preview And Animation Caveats

The preview/screenshot environment may run pages in a hidden or suspended tab. Framer Motion, CSS transitions, `requestAnimationFrame`, and IntersectionObserver can pause or fail to trigger.

- Critical content must be visible without relying on `whileInView`.
- Prefer mount-time animation or plain visible defaults for important content.
- For expand/collapse UI, prefer inline `maxHeight` transitions over Framer `height: auto` or Tailwind arbitrary max-height classes.
- Validate animations and canvas-heavy visuals in a real browser when possible. In preview, rely on DOM checks and `getComputedStyle` for basic verification.
- Do not proactively close hosted browser/preview sessions during consecutive screenshot or preview work.
- For visual or interaction bugs, verify the user's final rendered pixels, not only the code's theoretical layout. Canvas/WebGL/video/SVG/animated UI can involve multiple coordinate systems; expose and compare `viewport`, container rect, canvas CSS rect, canvas backing size, DPR, and visible content centroid before tuning layout values.
- If two or three fixes do not change the user's observed result, stop treating it as a simple CSS offset. Switch to diagnostic mode with visible overlays, build/version markers, and runtime measurements so both sides can confirm whether the issue is stale code, browser state, layout coordinates, rendering coordinates, or visual-center definition.

## Data And Secrets

- Never commit real scraped data, user images, local databases, API keys, Resend keys, or run outputs containing real user text.
- `.gitignore` already excludes `collector/data/`, `*.db`, `collector/deepseek_key.txt`, `collector/resend_key.txt`, and related local artifacts.
- `collector/data/` and real databases are transferred out of band, not through git.

## Codex Migration Notes

- Project MCP config lives in `.codex/config.toml`.
- The old Claude `.mcp.json` currently maps to the same `shadcn` MCP server and is retained for Claude compatibility.
- `.claude/settings.local.json` is a Claude-specific local permission history and should not be copied wholesale into Codex config.
- Project-specific Claude guidance may be migrated into this file when it exists. At the time of this migration, there is no repo-root `CLAUDE.md`.
