# KLH-AI Tutor

KLH-AI Tutor builds cited lecture decks from course source files, teaches each bullet aloud with synchronized highlights and captions, answers raised-hand questions mid-lesson, and runs offline using Ollama and Piper. Every course is defined strictly by `courses/<id>/course.yaml`, `sources/`, and `eval/questions.jsonl` with no course ids hardcoded in Python or React.

## Architecture

Only `gateway` publishes a port (`GATEWAY_PORT`, default `8000`). All other services communicate on the internal Compose network, and every backend service exposes `/health` and validates JWT signature, expiry, `role`, and `courses[]` claims through the shared dependency in `app/common/security.py`.

```mermaid
flowchart LR
    Browser["Browser"] --> Gateway["gateway :8000 (published)"]
    Gateway --> Web["web (React + Vite via nginx)"]
    Gateway --> Auth["auth :8001 (Argon2 + JWT)"]
    Gateway --> Rag["rag :8002 (embeddings + ChromaDB)"]
    Gateway --> Teach["teach :8003 (deck JSON + .pptx)"]
    Gateway --> Practice["practice :8004 (vision, STT, quiz, viva)"]
    Gateway --> Tts["tts :8005 (--scale tts=2)"]
    Teach --> Rag
    Teach --> Tts
    Practice --> Rag
    Practice --> Tts
    Auth --> Mongo["mongo (mongo_data)"]
    Rag --> Mongo
    Rag --> Chroma["chroma (chroma_data)"]
    Teach --> Mongo
    Teach --> Media["media_data volume"]
    Practice --> Mongo
    Tts --> Media
    Gateway --> Cloud["Gemini or Groq API (online)"]
    Gateway --> Ollama["ollama (offline LLM)"]
    Rag --> Ollama
    Teach --> Ollama
    Practice --> Ollama
```

## Setup from a fresh clone

Prerequisites: Docker Desktop with Compose v2, Python 3.11+ (optional for local checks), and a free-tier Gemini or Groq API key for online mode.

1. Copy `.env.example` to `.env` and fill in `JWT_SECRET`, `GEMINI_API_KEY` (or `GROQ_API_KEY`), and demo user passwords:

```bash
cp .env.example .env
```

2. Download the Piper offline voice model into `models/piper/` (ignored by git):

```bash
mkdir -p models/piper
curl -L -o models/piper/en_US-lessac-medium.onnx \
  https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx
curl -L -o models/piper/en_US-lessac-medium.onnx.json \
  https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json
```

3. Start the stack (supports scaling `tts` to 2 replicas):

```bash
docker compose up -d --build --scale tts=2
```

4. Pull the offline Ollama model into the `ollama_data` volume:

```bash
docker compose exec ollama ollama pull qwen2.5:3b
```

5. Seed demo accounts (also runs automatically on `auth` startup) and ingest all courses:

```bash
docker compose exec auth python scripts/seed_users.py
docker compose exec rag python scripts/ingest.py
```

6. Open `http://localhost:8000` and sign in using the seeded demo credentials from your `.env`. Check service status and cloud reachability at `http://localhost:8000/health`.

## Courses and source licences

Note: SDP 41 matches `sdp41-sql-coach` in `docs/PRD.md`. Because SDP 2 and SDP 9 course names and PDFs were not supplied at build time, `sdp02-nutrition-health` (Cluster A) and `sdp09-personal-finance` (Cluster B) are provisional open-licence packs that also exercise the required safety notice banner. Replace them with official course packs before final submission if your registered topics differ.

### SDP 41: SQL and Relational Databases (`sdp41-sql-coach`, Cluster C)

| Title | Source URL | Licence | Size (bytes) | Pseudo-pages |
| --- | --- | --- | ---: | ---: |
| PostgreSQL 16 Tutorial: SQL Language, Joins, Aggregates, Foreign Keys, Transactions | https://www.postgresql.org/docs/16/tutorial-sql.html | PostgreSQL License | 24,898 | 10 |
| PostgreSQL 16 Data Definition: Tables, Defaults, Constraints, Altering, Schemas | https://www.postgresql.org/docs/16/ddl-basics.html | PostgreSQL License | 48,839 | 18 |
| PostgreSQL 16 Queries: Table Expressions, Select Lists, Union, Order, Limit, WITH CTEs | https://www.postgresql.org/docs/16/queries-overview.html | PostgreSQL License | 67,832 | 27 |
| PostgreSQL 16 Indexes and Concurrency Control | https://www.postgresql.org/docs/16/indexes-intro.html | PostgreSQL License | 41,251 | 15 |

Total: 4 files, 70 pseudo-pages (450 words per page, matching `app/rag/main.py`). Eval file: `courses/sdp41-sql-coach/eval/questions.jsonl` (14 verified questions).

### SDP 2: Human Nutrition Basics (`sdp02-nutrition-health`, Provisional Cluster A)

| Title | Source URL | Licence | Size (bytes) | Pseudo-pages |
| --- | --- | --- | ---: | ---: |
| Human Nutrition: 2020 Edition (Selected pages 1-120 text extract, UH Manoa) | https://pressbooks.oer.hawaii.edu/humannutrition2/ | CC BY 4.0 | 122,128 | 40 |
| Wikibooks: Nutrition and Diet | https://en.wikibooks.org/wiki/Nutrition | CC BY-SA 4.0 | 49,264 | 17 |
| Wikibooks: Nutrition Vitamin C | https://en.wikibooks.org/wiki/Nutrition/Vitamin_C | CC BY-SA 4.0 | 33,434 | 12 |

Total: 3 files, 69 pseudo-pages. The original 26.8 MB PDF exceeded the 10 MB per-file ingest cap, so pages 1 to 120 were extracted to Markdown with original PDF page markers and full CC BY 4.0 attribution. Eval file: `courses/sdp02-nutrition-health/eval/questions.jsonl` (12 verified questions).

### SDP 9: Finance and Money Fundamentals (`sdp09-personal-finance`, Provisional Cluster B)

| Title | Source URL | Licence | Size (bytes) | Pseudo-pages |
| --- | --- | --- | ---: | ---: |
| Wikibooks Principles of Finance: Basics and Time Value of Money | https://en.wikibooks.org/wiki/Principles_of_Finance/Section_1/Chapter_1/The_Basics/Money | CC BY-SA 4.0 | 19,453 | 7 |
| Wikibooks Principles of Finance: Markets and Bonds | https://en.wikibooks.org/wiki/Principles_of_Finance/Section_1/Chapter/Financial_Markets_and_Institutions/Interest | CC BY-SA 4.0 | 57,452 | 20 |
| Wikibooks Principles of Finance and Personal Finance: Risk, Budgeting, Debt | https://en.wikibooks.org/wiki/Principles_of_Finance/Section_1/Chapter_5/Risk/Risk | CC BY-SA 4.0 | 18,255 | 7 |

Total: 3 files, 34 pseudo-pages. Eval file: `courses/sdp09-personal-finance/eval/questions.jsonl` (12 verified questions).

## Online and offline models and voices

| Component | Online choice | Offline choice | Reason |
| --- | --- | --- | --- |
| Text and structured JSON LLM | Gemini `gemini-2.5-flash` (or Groq `llama-3.3-70b-versatile`) via `.env` | Ollama `qwen2.5:3b` | Free-tier cloud APIs return fast JSON with schema retries; `qwen2.5:3b` fits laptop RAM and handles local JSON mode without a network connection. |
| Vision check | Gemini `gemini-2.5-flash` (or Groq `meta-llama/llama-4-scout-17b-16e-instruct`) | Explicit offline notice | Image grading needs a vision model, so offline mode returns a clear message asking for a connection. |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (local) | `sentence-transformers/all-MiniLM-L6-v2` (local) | One local index works identically online and offline with no re-indexing. |
| Text to speech | `edge-tts` with `en-IN-NeerjaNeural` | Piper `en_US-lessac-medium` (63 MB ONNX) | `edge-tts` provides a free Indian English neural voice online; `rhasspy/piper-voices` does not publish an `en_IN` voice directory, so Piper uses `en_US-lessac-medium` offline. |
| Speech to text | `faster-whisper` `tiny.en` (local CPU int8) | `faster-whisper` `tiny.en` (local CPU int8) | Fast local transcription for raise hand, spoken answers, and viva without extra API fees. |

## Retrieval evaluation (Hit Rate@5 and MRR)

Run `POST /courses/{id}/eval` (or press **Run eval** on the Q&A tab) after ingesting courses into ChromaDB. Results are never fabricated; values below are populated after running the live stack.

| Course | Eval questions | Hit Rate@5 | MRR | Status |
| --- | ---: | --- | --- | --- |
| `sdp41-sql-coach` | 14 | Pending live run | Pending live run | Run after `docker compose up -d` and `ingest.py` |
| `sdp02-nutrition-health` | 12 | Pending live run | Pending live run | Run after `docker compose up -d` and `ingest.py` |
| `sdp09-personal-finance` | 12 | Pending live run | Pending live run | Run after `docker compose up -d` and `ingest.py` |

## Adding a surprise course

1. Copy `courses/_template/course.yaml` to `courses/<new-id>/course.yaml` and edit its fields.
2. Put `.pdf`, `.md`, `.txt`, or `.docx` files (each under 10 MB) in `courses/<new-id>/sources/` and optional questions in `courses/<new-id>/eval/questions.jsonl`. Or upload directly on the Admin tab (**Add course pack**).
3. Ingest without changing any code or restarting containers:

```bash
docker compose exec rag python scripts/ingest.py <new-id>
```

## Security and quality checks

- `scripts/slopcheck.py` scans `web/src`, `prompts/`, `README.md`, and generated `*.deck.json` files for banned words, em dashes, emoji, gradients, blur filters, and hex colours outside the palette and deck colours.
- `scripts/verify_logic.py` checks course loading, safety notice enforcement for Clusters A/B and SDP 12/26/27/28, shared JWT role/course 403 handling, and 16:9 `.pptx` generation.
- Secret values stay in `.env` (gitignored); only `.env.example` is committed.
- Uploads reject unsupported file types or files over 10 MB, and retrieved/uploaded text is wrapped in `<SOURCE_DATA>` and `<UPLOADED_DATA>` data tags.
