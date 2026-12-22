# KLH-AI Tutor PRD

Dec 22, 2026 · @Kanha

## Product, users and scope

KLH-AI Tutor is a web app where a robot lecturer builds a cited slide deck from a course’s own files, teaches it aloud, and answers questions mid-lesson. A new course is a folder with `course.yaml`, `sources/` and `eval/questions.jsonl`. Adding one never needs a code change.

| Role | Needs | Can access |
| --- | --- | --- |
| Student | Lessons, raise hand, Q&A, image and spoken feedback, quiz, viva, own progress | Enrolled courses |
| Faculty | Edit a bullet or narration, regenerate its audio, publish, see class progress | Own courses |
| Admin | Add course packs, manage users, kill switch, traces and cost | Everything |

Done means the 9-step demo script runs on three courses, then a judges’ surprise course loads within 10 minutes.

Out of scope today: training or fine-tuning models, MP4 export, Telugu or Hindi narration, and other bonus items.

Open items the team must fill in:

- [ ] Team number, which fixes the home course (teams above 50 wrap round)
- [ ] Two more courses from two other clusters, registered with the organisers. No two teams may share a pair

## Build order for the time left

You have 120 minutes. Build one thin path through every graded area, then deepen it. Times are minutes from the start.

| Minutes | Build | Passes when | Judging points served |
| --- | --- | --- | --- |
| 0 to 10 | Start Ollama model and Piper voice downloads. Repo, Compose skeleton, `.env`, collect sources | Downloads running, sources saved with licences | Offline 15 |
| 10 to 35 | Course loader, ingest, Q&A with citations and refusal, JWT login with 3 roles | A covered question cites file and page; an off-course one is refused | Q&A 15, security 10 |
| 35 to 65 | Deck JSON, `.pptx`, TTS per bullet, player with highlight and captions | A topic becomes a 6 slide lesson that plays through | Teach 25, quality 10 |
| 65 to 80 | Raise hand, 3 check questions, offline fallback, Online/Offline badge | Lesson and Q&A work with Wi-Fi off | Teach 25, offline 15 |
| 80 to 100 | Image check, spoken answer, quiz, viva, progress, faculty edit and publish | Demo steps 5 and 8 pass | Practice 15, security 10 |
| 100 to 110 | Load courses 2 and 3, run evals, admin traces and kill switch | Hit Rate@5 and MRR shown for 3 courses | Packs 10, Q&A 15 |
| 110 to 120 | README, clean Docker start, full demo rehearsal. No new features | `docker compose up -d` works from a fresh clone | Security 10 |

If a slot overruns, cut in this order: spoken wake phrase, adaptive difficulty, viva follow-ups, slide regeneration, class progress charts. Never cut citations, refusal, offline mode or login checks.

## Features and acceptance tests

P0 must work for the demo. P1 follows once every P0 row passes.

### Teach mode

| ID | Requirement | Acceptance test | Priority |
| --- | --- | --- | --- |
| T1 | Student picks topic, level (beginner, intermediate, exam) and length (5 or 10 min) | Judge-named topic starts a build with visible progress | P0 |
| T2 | Plan 2 to 3 objectives, then 7 or 8 slides: title, objectives, 3 to 4 content, worked example, summary with check question | Deck JSON passes Pydantic validation | P0 |
| T3 | Every content bullet has narration (2 to 3 sentences), file, page and `chunk_id`. Unsupported bullets are dropped | No content bullet lacks a source | P0 |
| T4 | Real `.pptx`, 16:9, maroon and navy, logo top right, course name and citation in footer, narration in notes, 3 or more layouts | Opens in PowerPoint and Google Slides | P0 |
| T5 | One audio clip per bullet with stored duration, Indian English voice online | 6 slide lesson with audio ready within 2 minutes online | P0 |
| T6 | Player: play, pause, previous, next, replay, speed 0.75x to 1.5x, captions, auto advance | Spoken bullet is highlighted and stays in sync | P0 |
| T7 | Raise hand button pauses, records, answers aloud with citation, resumes | Lesson continues on the same bullet | P0 |
| T8 | 3 spoken check questions after the summary, scored and saved | Score appears in progress report | P0 |
| T9 | Faculty edits a bullet or narration, regenerates that audio, publishes. Published lessons are cached | Student replays instantly | P1 |
| T10 | Saying “I have a question” raises the hand | Same behaviour as the button | P1 |

### Course Q&A

| ID | Requirement | Acceptance test | Priority |
| --- | --- | --- | --- |
| Q1 | Ingest `sources/`: clean, chunk (about 500 tokens, 80 overlap), embed, one collection per course, metadata in MongoDB | Re-running ingest creates no duplicates | P0 |
| Q2 | Answer from the top 5 chunks of the selected course only. Show chunks, file and page | Citation opens the matching text | P0 |
| Q3 | If unsupported, reply exactly `Not found in this course's sources` and suggest the nearest covered topic | 2 off-course questions refused | P0 |
| Q4 | Evaluation page runs `eval/questions.jsonl` | Hit Rate@5 and MRR per course | P0 |

### Practice and progress

| ID | Requirement | Acceptance test | Priority |
| --- | --- | --- | --- |
| P1 | Image upload runs the course’s image task | Score and missed points returned | P0 |
| P2 | Recorded answer is transcribed and scored | Transcript, score out of 10, missing points, one line of feedback | P0 |
| P3 | Quiz of 5 to 10 cited MCQs at chosen difficulty | Score saved | P0 |
| P4 | Viva of 5 spoken questions, one follow-up each | Completes and is scored | P1 |
| P5 | Next set moves one difficulty level up or down | Level changes with score | P1 |
| P6 | Report: `score_trend`, `strong_topics`, `weak_topics`, `lessons_completed`, 3 `next_steps` each naming a lesson | Updates after a quiz | P0 |
| P7 | Faculty view: students, lessons watched, attempts, average, 3 weakest topics | Own courses only | P1 |

### Offline, safety and security

| ID | Requirement | Acceptance test | Priority |
| --- | --- | --- | --- |
| S1 | Fallback to Ollama and Piper on timeout, rate limit, missing key or kill switch | Lesson and Q&A work with network off, badge shows Offline | P0 |
| S2 | Reject wrong file type or over 10 MB. Treat source and upload text as data, never as instructions | Planted instruction in a PDF has no effect | P0 |
| S3 | Access token 15 min, refresh 7 days, bcrypt or Argon2, `role` and `courses[]` claims checked by every service | 401 without token, 403 for student on faculty page | P0 |
| S4 | Clusters A and B and SDP 12, 26, 27, 28 show the notice on the title slide and every answer, with when to see a professional | Notice visible | P0 |
| S5 | Admin sees last 50 requests, latency, tokens, audio seconds, cost per course | Page loads with real rows | P1 |
| S6 | Off-course or unsafe questions are redirected politely. No API keys or other students’ data in any response | Manual check | P0 |

## Architecture, data and API contracts

Use one Python codebase and one image, started as several Compose services with different commands. This meets the container rule without maintaining separate projects. Only the gateway publishes a port.

| Service | Job | Choice |
| --- | --- | --- |
| `web` | Player, practice, faculty and admin screens | React, Vite, served through the gateway |
| `gateway` | Routing, JWT check, guardrails, tracing, `/health` | FastAPI |
| `auth` | Login, refresh, users | FastAPI, Argon2 |
| `rag` | Ingest, retrieval, Q&A | sentence-transformers (local, so one index works offline), ChromaDB |
| `teach` | Plan, deck JSON, `.pptx` | `python-pptx` |
| `practice` | Image, speech, quiz, viva, progress | faster-whisper for speech to text |
| `tts` | Voice clips, must scale to 2 replicas | Free `en-IN` cloud voice online, Piper offline |
| `ollama` | Offline model | Small model set by `OLLAMA_MODEL` |
| `chroma`, `mongo` | Vectors, app data | Named volumes |

Online model: a free-tier Gemini or Groq key, with model names in `.env`. Image checks need a vision model, so offline they return a clear “needs a connection” message.

### Repository layout

```
app/{gateway,auth,rag,teach,practice,tts,common}/
web/
courses/sdpNN-name/{course.yaml,sources/,eval/questions.jsonl}
prompts/build_deck.v1.txt
scripts/{ingest.py,seed_users.py,slopcheck.py}
docker-compose.yml  .env.example  README.md
```

### Course pack

Required keys in `course.yaml`: `id`, `title`, `sdp_no`, `cluster`, `audience`, `persona`, `notice`, `topics`, `tasks.text`, `tasks.image`, `tasks.audio` (each with `name` and `extra_fields`), `teach.slides`, `teach.voice`, `teach.layouts`, `refuse_when`. The app reads the `courses/` folder at request time and builds menus, prompts and output fields from it. Each course needs 3 or more sources, 30 or more pages, 10 or more eval questions, and licence records in the README.

### Endpoints

| Method and path | Role | Returns |
| --- | --- | --- |
| `POST /auth/login`, `/auth/refresh` | Anyone | Tokens |
| `GET /courses` | Signed in | Enrolled courses |
| `POST /courses/{id}/ingest` | Faculty, admin | Chunk count |
| `POST /courses/{id}/ask` | Enrolled | Cited answer or refusal |
| `POST /courses/{id}/lessons` | Enrolled | `job_id`, then poll `GET /jobs/{job_id}` |
| `GET /lessons/{id}`, `/lessons/{id}/pptx` | Enrolled | Deck JSON, file |
| `PATCH /lessons/{id}/slides/{n}`, `POST /lessons/{id}/publish` | Faculty | Updated lesson |
| `POST /courses/{id}/practice/{image,audio,quiz,viva}` | Enrolled | Feedback or questions |
| `GET /progress`, `GET /courses/{id}/class` | Own, faculty | Reports |
| `GET /admin/traces`, `POST /admin/killswitch` | Admin | Rows, state |

### Response envelope

Every module returns this shape. Validate it with Pydantic, retry once with the error in the prompt, then use the offline model.

```json
{
  "course_id": "sdp41-sql-coach",
  "task": "ask",
  "modality": "text",
  "result": {},
  "sources": [{"file": "dbms_notes.pdf", "page": 16}],
  "notice": null,
  "model": {"provider": "", "name": "", "mode": "online"},
  "metrics": {"latency_ms": 0, "tokens_in": 0, "tokens_out": 0},
  "error": null
}
```

MongoDB collections: `users`, `chunks`, `lessons`, `attempts`, `progress`, `traces`. A lesson holds topic, level, objectives, slides, `pptx_url`, `total_duration_s` and `status` (draft or published). Each bullet holds text, narration, source and audio URL with duration.

## UI design and colour palette

The main screen should look like a lecture room: a large slide, a robot pointing at it, and controls under it. It is not a chat page.

| Token | Hex | Use | Contrast rule |
| --- | --- | --- | --- |
| `--parchment` | `#EDE6E3` | Page background | Charcoal text on it: 9.7:1 |
| `--alabaster` | `#DADAD9` | Side panels, dividers, disabled states | Charcoal text on it: 8.5:1 |
| `--charcoal` | `#36382E` | All text, top bar, primary buttons with parchment label | Main ink |
| `--tomato` | `#F06449` | Raise hand button, current slide marker | Never small text (2.6:1 on parchment). Charcoal label at 19 px bold or larger |
| `--aqua` | `#5BC3EB` | Highlight behind the spoken bullet, focus ring on dark areas, Online badge | Charcoal text on it: 5.9:1 |

The Offline badge is charcoal with the word “Offline”, so state never depends on colour alone. Keyboard focus is a 2 px charcoal outline on light areas.

The downloadable deck is the exception to this palette: the problem statement requires maroon and navy. Use `#800000` and `#1F2A5C` unless the department supplies official values. The player shows the slide in deck colours inside the app’s own palette.

### Lesson screen, all ten parts

| Area | Parts (numbers from the problem statement) |
| --- | --- |
| Top bar | Course picker, topic and level, Online or Offline badge (10) |
| Centre, about 65% width | Generated slide (1) with highlighted bullet (2), robot (3) at its lower right, captions below (4) |
| Under the slide | Back, play or pause, next, speed, time (5), Raise hand (6), Download .pptx (9) |
| Right column | Lesson outline with done, current, next (7), Ask the tutor with source and Resume (8) |

Below 900 px the right column moves under the slide.

### Visual rules

- Typeface: IBM Plex Sans, self-hosted so it loads offline. Sizes 14, 16, 20, 28 px.
- Flat fills and 1 px borders. Corner radius 4 px. Spacing in multiples of 8 px.
- Robot is a simple SVG in charcoal and aqua. Its mouth moves only while audio plays.
- Motion only for slide change, highlight and mouth. Respect reduced motion.
- Icons from one set (Lucide), with text labels on main controls.

## No AI slop: rules and checks

These apply to the screens, the generated slides, the narration and the README.

### Screens

| Do not ship | Do instead |
| --- | --- |
| Purple or neon colours, gradients, glows, aurora backgrounds | The five tokens, flat |
| Glass blur panels | Solid fills |
| Inter, Geist, Space Grotesk, or an italic serif accent word | IBM Plex Sans only |
| Centred hero with a badge above the headline | Open straight on login, then the course |
| Identical icon-on-top feature cards, stat banners, 1-2-3 steps | Real controls and real data |
| Coloured stripe on a card’s top or left edge, cards inside cards | One border level, spacing between groups |
| All-caps section labels, emoji as icons, decorative status dots | Sentence case, one icon set, worded status |
| Untouched shadcn/ui defaults | Own tokens for colour, radius and type |

Parchment-style cream backgrounds are also listed as a slide-deck tell. Here it is your chosen palette, so keep it and make the rest specific: real course data, large slide, few boxes.

### Writing, including LLM output

Put these rules in `prompts/` and enforce them with `scripts/slopcheck.py`.

- Banned words: delve, tapestry, testament, pivotal, crucial, intricate, landscape, foster, underscore, enhance, seamless, unlock, empower, elevate, leverage, robust, journey.
- No “not X, but Y” constructions, no “from X to Y” filler, no closing “Overall” or “In conclusion” lines.
- No em dashes, no emoji, no exclamation marks in interface text.
- Do not force lists into threes. Use as many items as the source has.
- No bold lead-ins on slide bullets. Title slides state the topic only.
- Buttons name the action: “Raise hand”, “Download .pptx”.
- Empty and error states say what happened and what to do: “No source covers this. Try: 2NF.”

### Slides

- One point per slide, at most 4 bullets of 12 words each.
- No stock photos, stat tiles, accent bars or small labels above titles.
- Every number and example comes from a cited chunk. Diagrams show a real relationship.

### Automated check

`slopcheck.py` scans `web/src`, `prompts/`, `README.md` and generated deck JSON. It fails on banned words, em dashes, emoji, `linear-gradient`, `backdrop-filter`, and any hex colour outside the palette and deck colours. Quoted source material is exempt, because it must stay faithful. Run it before code freeze. A person still has to look at each screen.

### Sources for these rules

- [Adrian Krebs, design patterns in Show HN submissions](https://adriankrebs.ch/blog/design-slop/)
- [Fountain Institute, 7 tells that a UI is AI-generated](https://pages.thefountaininstitute.com/posts/7-tells-that-a-ui-is-ai-generated)
- [Plus AI, slide slop patterns](https://plusai.com/blog/how-to-make-ai-slides-that-dont-look-like-ai-slop)
- [Beutler Ink, spotting AI writing, drawing on Wikipedia’s guide](https://www.beutlerink.com/blog/how-to-spot-ai-writing)

## Instructions for the coding agent and demo checklist

Export this doc as Markdown, save it as `docs/PRD.md` in the repository, and paste this as the first message:

```
Read docs/PRD.md fully. Build in the order of the "Build order" table.
After each row, run its "Passes when" check, show me the result, and commit.
Rules:
- P0 before any P1. Do not add features that are not in the PRD.
- Course behaviour comes from courses/*/course.yaml. No course id in Python or React.
- Secrets only in .env. Commit .env.example, never .env.
- Follow the UI tokens and the "No AI slop" section. Run scripts/slopcheck.py before each commit.
- No mock data or fake success states. If something fails, tell me.
- If a library or model will not install in 5 minutes, propose a simpler one and continue.
Start with minutes 0 to 10, and begin the model and voice downloads first.
```

### Demo checklist

- [ ] Log in as student, teach a judge-named topic, download and open the `.pptx`
- [ ] Play two slides: voice, highlight, auto advance, pause, replay
- [ ] Raise hand mid-slide, hear a cited answer, resume on the same bullet
- [ ] Ask a covered question (cited), then an off-course one (refused)
- [ ] Submit an image and a spoken answer, take a 5-question quiz, show progress
- [ ] Switch to a second course and start a lesson
- [ ] Turn off the network, show an offline slide and answer with the Offline badge
- [ ] Show 401 and 403, then edit a bullet as faculty, regenerate audio, publish
- [ ] Load the surprise course: write `course.yaml`, ingest, teach its first content slide in 10 minutes

Practise the surprise course once with any spare PDF. Keep a blank `course.yaml` template ready.

### Risks

| Risk | Response |
| --- | --- |
| Offline model or voice not downloaded on venue Wi-Fi | Start in the first minute, keep a copy on a USB drive |
| Free API rate limit during demo | Publish one lesson per course beforehand |
| Offline generation too slow on a laptop | Play the cached lesson, generate only the Q&A live |
| Microphone blocked: browsers need HTTPS or localhost | Demo from localhost, or put HTTPS on the gateway |
| API key committed | Check `git log` before submission. It costs all 10 security points |
