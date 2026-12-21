# Samachar (`bhiv-News-Ai`) — Daily Review Report (2026-12-19)

## 1. Executive Summary
Today's work focused on unblocking local execution of Samachar (`unified_tools_backend` + `blackhole-frontend`), restoring guest-mode reads under BHIV Auth (Pravesh), enabling cloud-based AI summarization via Groq and Gemini free-tier APIs, fixing article content extraction and analysis timeout issues, and verifying the live stack end-to-end.

---

## 2. Changes Landed & Applied Today

### A. Committed (`064527e`)
- **Commit**: `064527e` — `fix(samachar): allow Option A guest reads and improve AI summary extraction`
- **Files**:
  - [bhiv_auth.py](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/unified_tools_backend/auth/bhiv_auth.py): Updated `require_read_access` to support Option A guest-read fallback when `NEXT_PUBLIC_BHIV_AUTH_STRICT=false`, allowing unauthenticated/guest users to browse the feed and run read-only analysis while still blocking write actions without sign-in.
  - [main.py](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/unified_tools_backend/main.py):
    - Stripped `header`, `figure`, and `figcaption` tags inside `extract_article_content` so navigation/header boilerplate no longer pollutes scraped article text or AI summaries.
    - Raised summarization bounds (`max_tokens=max(512, max_length)` and `max_length=550`) to prevent truncated AI summaries.
  - [news_ai_local.db](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/unified_tools_backend/news_ai_local.db): Local SQLite database updated with persisted feed/analysis state.

### B. Uncommitted Local Changes (Working Tree)
- [api.ts](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/blackhole-frontend/lib/api.ts): Increased `runLegacyWorkflow` client-side `AbortController` timeout from `45000` ms (`45s`) to `120000` ms (`120s`) and updated the timeout error message to `'Backend timeout after 120s'`. This addresses live-updates articles where `POST /api/unified-news-workflow` completed on the backend (`status=200`, `processing_time_ms=76754`) after the `45s` frontend cutoff.
- [news_ai_local.db](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/unified_tools_backend/news_ai_local.db): Local SQLite database changes from live testing.

### C. Environment & Runtime Configuration (Gitignored / Local)
- Configured [unified_tools_backend/.env](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/unified_tools_backend/.env) with `GROQ_API_KEY`, `GROQ_MODEL=openai/gpt-oss-20b`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-flash-latest`, and BHIV Auth (`blackhole_auth` / Pravesh) settings (without relying on local Ollama models).
- Configured [blackhole-frontend/.env.local](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/blackhole-frontend/.env.local) with backend API URLs and BHIV Auth settings (`NEXT_PUBLIC_AUTH_API_URL`, `NEXT_PUBLIC_AUTH_LAUNCHER_URL`, `NEXT_PUBLIC_BHIV_APP_KEY=samachar`, `NEXT_PUBLIC_BHIV_AUTH_STRICT=false`, `BHIV_COOKIE_NAME`, `JWT_SECRET`).

---

## 3. Verification & Test Results

| Check | Scope | Result |
| :--- | :--- | :--- |
| Backend unit/integration tests (`pytest`) | `tests/test_bhiv_auth.py`, `tests/test_news_feed.py`, `tests/test_news_analysis_pipeline.py` | **12 passed** (157 deprecation/key-length warnings) |
| Frontend TypeScript check (`tsc --noEmit`) | `blackhole-frontend` | **Passed** (exit code `0`) |
| Live backend server (`http://localhost:8000/health`) | `uvicorn main:app --host 0.0.0.0 --port 8000` | **HTTP 200** |
| Live frontend server (`http://localhost:3000`) | `next dev` | **HTTP 200** |
| Live `/analyze` bundle check | `/_next/static/chunks/app/analyze/page.js` | Contains updated `120000` timeout (`True`) |

---

## 4. Known Issues & Pending Decisions
1. **Dev-mode JS caching in browser**: [next.config.js](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/blackhole-frontend/next.config.js) sets `Cache-Control: public, max-age=31536000, immutable` on `/:all*(js|css)` even in `next dev`, requiring a hard reload (`Ctrl + Shift + R`) in Chrome after frontend edits.
2. **STT Integration**: [stt/page.tsx](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/blackhole-frontend/app/stt/page.tsx) was intentionally left untouched so a teammate can push the deployed STT service (`http://163.128.209.18:8020`) integration without merge conflicts.
3. **Uncommitted `api.ts` timeout fix**: [api.ts](file:///c:/Users/kanishk/samachar/bhiv-News-Ai/blackhole-frontend/lib/api.ts) is ready to be committed (`git add blackhole-frontend/lib/api.ts`); consider whether `unified_tools_backend/news_ai_local.db` should be excluded or reset before pushing.
