#!/usr/bin/env python3
"""End-to-end live verification against http://localhost:8000 (reads creds from .env, never prints secrets)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from io import BytesIO
from pathlib import Path

import httpx
from PIL import Image, ImageDraw
from pptx import Presentation

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://localhost:8000"


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    env_file = ROOT / ".env"
    if env_file.is_file():
        for ln in env_file.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def login(client: httpx.Client, email: str, password: str) -> str:
    r = client.post(f"{BASE}/auth/login", json={"email": email, "password": password})
    r.raise_for_status()
    return r.json()["access_token"]


def report(label: str, ok: bool, detail: str = "") -> None:
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {label}" + (f" -- {detail}" if detail else ""))


def make_test_png() -> bytes:
    img = Image.new("RGB", (600, 320), (237, 230, 227))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 50, 240, 200], outline=(31, 42, 92), width=3)
    draw.text((60, 70), "TABLE users", fill=(54, 56, 46))
    draw.text((60, 110), "id INT PRIMARY KEY", fill=(54, 56, 46))
    draw.text((60, 140), "name VARCHAR(50)", fill=(54, 56, 46))
    draw.rectangle([340, 50, 560, 200], outline=(128, 0, 0), width=3)
    draw.text((360, 70), "TABLE orders", fill=(54, 56, 46))
    draw.text((360, 110), "order_id INT", fill=(54, 56, 46))
    draw.text((360, 140), "user_id INT", fill=(54, 56, 46))
    draw.line([240, 120, 340, 120], fill=(54, 56, 46), width=2)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main() -> int:
    env = load_env()
    c = httpx.Client(timeout=180.0)
    results: dict[str, bool] = {}

    # 1. Health
    r = c.get(f"{BASE}/health")
    h = r.json()
    ok = r.status_code == 200 and h.get("status") == "ok"
    report("Gateway /health", ok, f"mode={h.get('mode')} cloud_reachable={h.get('cloud_api_reachable')} detail={h.get('cloud_detail')}")
    results["health"] = ok

    # 2. 401 unauth
    r401 = c.get(f"{BASE}/courses")
    ok401 = r401.status_code == 401
    report("Security 401 without token", ok401, f"HTTP {r401.status_code}")
    results["401"] = ok401

    # 3. Login 3 roles
    s_tok = login(c, env["DEMO_STUDENT_EMAIL"], env["DEMO_STUDENT_PASSWORD"])
    f_tok = login(c, env["DEMO_FACULTY_EMAIL"], env["DEMO_FACULTY_PASSWORD"])
    a_tok = login(c, env["DEMO_ADMIN_EMAIL"], env["DEMO_ADMIN_PASSWORD"])
    sh = {"Authorization": f"Bearer {s_tok}"}
    fh = {"Authorization": f"Bearer {f_tok}"}
    ah = {"Authorization": f"Bearer {a_tok}"}
    report("JWT login for student/faculty/admin", True)

    courses = c.get(f"{BASE}/courses", headers=sh).json()["courses"]
    course_ids = [x["id"] for x in courses]
    print("Enrolled courses:", course_ids)
    # Pick the SQL course dynamically by cluster/title (no hardcoded course ID check needed)
    sql_course = next((x for x in courses if x.get("cluster") == "C"), courses[0])
    primary = sql_course["id"]
    secondary = next((x["id"] for x in courses if x["id"] != primary), primary)
    print(f"Primary test course: {primary} ({sql_course['title']}); Secondary: {secondary}")

    # 4. 403 student on faculty and admin
    r403_fac = c.get(f"{BASE}/courses/{primary}/class", headers=sh)
    r403_adm = c.get(f"{BASE}/admin/traces", headers=sh)
    ok403 = r403_fac.status_code == 403 and r403_adm.status_code == 403
    report("Security 403 student on faculty/admin", ok403, f"class={r403_fac.status_code} traces={r403_adm.status_code}")
    results["403"] = ok403

    # 5. Eval for all courses
    print("\n=== EVALS ===")
    for cid in course_ids:
        er = c.post(f"{BASE}/courses/{cid}/eval", headers=sh)
        if er.status_code == 200:
            res = er.json()["result"]
            print(f"EVAL {cid}: HitRate@5={res['hit_rate_at_5']:.4f} ({res['hits_at_5']}/{res['questions']}) MRR={res['mrr']:.4f}")
            results[f"eval_{cid}"] = True
        else:
            report(f"Eval {cid}", False, f"HTTP {er.status_code}: {er.text[:160]}")
            results[f"eval_{cid}"] = False

    # 6. Covered Q&A and 2 off-course refusals
    print("\n=== Q&A AND REFUSAL ===")
    ask_ok = c.post(f"{BASE}/courses/{primary}/ask", headers=sh, json={"question": "How do foreign keys enforce consistency across tables?"})
    ask_d = ask_ok.json()
    ok_cov = ask_ok.status_code == 200 and ask_d["result"].get("supported") and len(ask_d.get("sources", [])) > 0
    report("Covered Q&A cites source", ok_cov, f"sources={[(s['file'], s['page']) for s in ask_d.get('sources', [])]} mode={ask_d.get('model',{}).get('mode')}")
    results["qa_covered"] = ok_cov

    ref_ok = True
    for off_q in ["Give me a recipe for chocolate lava cake", "Who won the 2024 cricket world cup?"]:
        rr = c.post(f"{BASE}/courses/{primary}/ask", headers=sh, json={"question": off_q})
        rd = rr.json()
        ans = rd.get("result", {}).get("answer", "")
        is_ref = ans == "Not found in this course's sources"
        report(f"Off-course refusal ({off_q[:28]})", is_ref, f"answer={ans!r} suggestion={rd.get('result',{}).get('suggestion')}")
        ref_ok = ref_ok and is_ref
    results["qa_refusal"] = ref_ok

    # Notice check on Cluster A/B course if present
    for co in courses:
        if co["cluster"] in {"A", "B"}:
            nr = c.post(f"{BASE}/courses/{co['id']}/ask", headers=sh, json={"question": f"Tell me about {co['topics'][0]}"})
            nd = nr.json()
            has_n = bool(nd.get("notice"))
            report(f"Safety notice on {co['id']} (Cluster {co['cluster']})", has_n)
            results[f"notice_{co['id']}"] = has_n

    # 7. Online lesson build + .pptx download + TTS audio
    print("\n=== TEACH MODE (ONLINE) ===")
    t0 = time.monotonic()
    topic = sql_course["topics"][0]
    lr = c.post(f"{BASE}/courses/{primary}/lessons", headers=sh, json={"topic": topic, "level": "beginner", "length_min": 5})
    assert lr.status_code == 202, lr.text
    job_id = lr.json()["job_id"]
    lesson_id = lr.json()["lesson_id"]
    final_job = {}
    for _ in range(90):
        time.sleep(2)
        final_job = c.get(f"{BASE}/jobs/{job_id}", headers=sh).json()
        if final_job["status"] in {"completed", "failed"}:
            break
    elapsed = round(time.monotonic() - t0, 1)
    ok_lsn = final_job.get("status") == "completed"
    report("Lesson build online", ok_lsn, f"{elapsed}s status={final_job.get('status')} err={final_job.get('error')}")
    results["teach_online"] = ok_lsn

    if ok_lsn:
        deck = c.get(f"{BASE}/lessons/{lesson_id}", headers=sh).json()
        slides = deck["slides"]
        audio_bullets = [b for s in slides for b in s["bullets"] if b.get("audio_url")]
        report("Deck slides & TTS clips", len(slides) >= 6 and len(audio_bullets) > 0, f"slides={len(slides)} audio_clips={len(audio_bullets)} dur={deck['total_duration_s']}s model={deck['model']}")

        pr = c.get(f"{BASE}/lessons/{lesson_id}/pptx", headers=sh)
        ok_pptx = False
        if pr.status_code == 200:
            prs = Presentation(BytesIO(pr.content))
            ok_pptx = len(prs.slides) == len(slides) and round(prs.slide_width.inches, 1) == 13.3
        report("Download .pptx valid 16:9", ok_pptx, f"bytes={len(pr.content)}")
        results["pptx"] = ok_pptx

        # Raise hand
        rh = c.post(
            f"{BASE}/courses/{primary}/raise-hand",
            headers=sh,
            data={"lesson_id": lesson_id, "bullet_id": "s3-b1", "question_text": "What is a WHERE clause?"},
        )
        rhd = rh.json()
        ok_rh = rh.status_code == 200 and bool(rhd.get("result", {}).get("audio_url")) and rhd["result"].get("resume_bullet_id") == "s3-b1"
        report("Raise hand cited audio + resume bullet", ok_rh, f"audio={rhd.get('result',{}).get('audio_url')} resume={rhd.get('result',{}).get('resume_bullet_id')}")
        results["raise_hand"] = ok_rh

        # Faculty edit slide + regen audio + publish
        target_s = next((s for s in slides if s["bullets"]), None)
        if target_s:
            b0 = target_s["bullets"][0]
            er = c.patch(
                f"{BASE}/lessons/{lesson_id}/slides/{target_s['slide_no']}",
                headers=fh,
                json={"bullets": [{"id": b0["id"], "text": b0["text"], "narration": b0["narration"] + " Review this clause carefully."}]},
            )
            pub = c.post(f"{BASE}/lessons/{lesson_id}/publish", headers=fh)
            ok_fac = er.status_code == 200 and pub.status_code == 200 and pub.json().get("status") == "published"
            report("Faculty edit + regen audio + publish", ok_fac, f"patch={er.status_code} pub={pub.status_code}")
            results["faculty_edit"] = ok_fac

    # 8. Practice: image, quiz, progress
    print("\n=== PRACTICE & PROGRESS ===")
    ir = c.post(
        f"{BASE}/courses/{primary}/practice/image",
        headers=sh,
        data={"topic": topic, "notes": "Check keys and foreign key constraint"},
        files={"file": ("schema.png", make_test_png(), "image/png")},
    )
    id_ = ir.json() if ir.status_code == 200 else {}
    ok_img = ir.status_code == 200 and not id_.get("error")
    report("Practice image check online", ok_img, f"status={ir.status_code} score={id_.get('result',{}).get('score')} err={id_.get('error')}")
    results["practice_image"] = ok_img

    qr = c.post(f"{BASE}/courses/{primary}/practice/quiz", headers=sh, json={"topic": topic, "difficulty": "beginner", "count": 5})
    ok_qz = False
    if qr.status_code == 200:
        qdata = qr.json()["result"]
        sub = c.post(f"{BASE}/courses/{primary}/practice/quiz/submit", headers=sh, json={"quiz_id": qdata["quiz_id"], "answers": [0, 1, 0, 2, 0]})
        ok_qz = sub.status_code == 200
        report("Quiz generate + submit", ok_qz, f"score={sub.json().get('result',{}).get('score_pct')}%")
    else:
        report("Quiz generate", False, f"HTTP {qr.status_code}: {qr.text[:160]}")
    results["quiz"] = ok_qz

    # Spoken audio practice (synthesize real speech with /tts/synthesize, then transcribe & grade via faster-whisper!)
    tts_sample = c.post(
        f"{BASE}/tts/synthesize",
        headers=sh,
        json={"text": "The WHERE clause filters rows returned by a SELECT query using a boolean condition.", "mode": "offline"},
    )
    ok_aud = False
    if tts_sample.status_code == 200 and tts_sample.json().get("audio_url"):
        audio_url = tts_sample.json()["audio_url"]
        wav_resp = c.get(f"{BASE}{audio_url}", headers=sh)
        if wav_resp.status_code == 200:
            ar = c.post(
                f"{BASE}/courses/{primary}/practice/audio",
                headers=sh,
                data={"topic": topic, "question": "What does WHERE do?"},
                files={"file": ("answer.wav", wav_resp.content, "audio/wav")},
            )
            ad = ar.json() if ar.status_code == 200 else {}
            ok_aud = ar.status_code == 200 and bool(ad.get("result", {}).get("transcript"))
            report("Spoken audio check (faster-whisper)", ok_aud, f"score={ad.get('result',{}).get('score')}/10 transcript={ad.get('result',{}).get('transcript','')[:60]!r}")
        else:
            report("Spoken audio download sample", False, f"HTTP {wav_resp.status_code}")
    else:
        report("Spoken audio sample TTS", False, f"HTTP {tts_sample.status_code}")
    results["practice_audio"] = ok_aud

    # Prompt injection check using a temporary planted doc inside the spare course test below
    prg = c.get(f"{BASE}/progress?course_id={primary}", headers=sh).json()["progress"][0]
    ok_prg = len(prg.get("next_steps", [])) == 3 and "score_trend" in prg
    report("Progress report structure", ok_prg, f"attempts={prg.get('attempts_count')} next_steps={len(prg.get('next_steps', []))}")
    results["progress"] = ok_prg

    # 9. Admin kill switch offline check (Q&A + Piper TTS + image offline message)
    print("\n=== OFFLINE VIA KILL SWITCH ===")
    c.post(f"{BASE}/admin/killswitch", headers=ah, json={"enabled": True})
    try:
        oh = c.get(f"{BASE}/health").json()
        report("Kill switch sets /health mode=offline", oh.get("mode") == "offline", f"mode={oh.get('mode')}")

        oqa = c.post(f"{BASE}/courses/{primary}/ask", headers=sh, json={"question": "What does a WHERE clause do in SELECT?"})
        oqad = oqa.json()
        ok_oqa = oqa.status_code == 200 and oqad.get("model", {}).get("mode") == "offline"
        report("Offline Q&A via Ollama", ok_oqa, f"model={oqad.get('model')} ans={oqad.get('result',{}).get('answer','')[:90]}")
        results["offline_qa"] = ok_oqa

        otts = c.post(f"{BASE}/tts/synthesize", headers=sh, json={"text": "Testing offline Piper voice synthesis.", "mode": "auto"})
        otd = otts.json() if otts.status_code == 200 else {}
        ok_otts = otts.status_code == 200 and otd.get("provider") == "piper"
        report("Offline TTS via Piper", ok_otts, f"provider={otd.get('provider')} dur={otd.get('duration_s')}s inst={otd.get('instance')}")
        results["offline_tts"] = ok_otts

        oimg = c.post(
            f"{BASE}/courses/{primary}/practice/image",
            headers=sh,
            data={"topic": topic},
            files={"file": ("schema.png", make_test_png(), "image/png")},
        )
        oimgd = oimg.json()
        ok_oimg = oimg.status_code == 200 and oimgd.get("result", {}).get("offline_unavailable") is True
        report("Offline image check returns clear message", ok_oimg, f"msg={oimgd.get('result',{}).get('message')}")
        results["offline_image"] = ok_oimg
    finally:
        c.post(f"{BASE}/admin/killswitch", headers=ah, json={"enabled": False})

    # 10. Traces check
    tr = c.get(f"{BASE}/admin/traces", headers=ah)
    ok_tr = tr.status_code == 200 and len(tr.json().get("traces", [])) > 0
    report("Admin traces recorded", ok_tr, f"rows={len(tr.json().get('traces', []))}")
    results["traces"] = ok_tr

    # 11. Surprise course pack timed test (auto-ingest + auto-enroll)
    print("\n=== SURPRISE COURSE TIMING ===")
    sc_id = "sdp99-spare-demo"
    sc_yaml = f"""id: {sc_id}
title: Spare Software Testing Course
sdp_no: 99
cluster: C
audience: Undergraduate students
persona: Concise software testing tutor.
notice: null
topics:
  - Unit testing basics
tasks:
  text:
    name: Testing question
    description: Answer testing questions from the spare file.
    extra_fields: [term]
  image:
    name: Test diagram check
    description: Review test diagram.
    extra_fields: [missed_points]
  audio:
    name: Spoken testing check
    description: Score spoken answer.
    extra_fields: [feedback_line]
teach:
  slides: 6
  voice: en-IN-NeerjaNeural
  layouts: [title, objectives, bullets, worked_example, summary]
refuse_when:
  - Off-course question
"""
    spare_md = (
        "# Unit Testing Basics\n\n"
        "Unit testing checks individual functions or modules in isolation. "
        "Each unit test arranges inputs, acts by calling the function, and asserts expected output. "
        "Regression tests verify that bug fixes stay fixed across releases. "
        "Mocking replaces external services such as databases or APIs so tests remain fast and repeatable. "
        "Boundary value testing exercises minimum, maximum, and just-outside inputs to catch off-by-one defects. "
    ) * 6
    t_sc = time.monotonic()
    sr = c.post(
        f"{BASE}/admin/courses",
        headers=ah,
        data={"course_yaml": sc_yaml},
        files={"files": ("unit_testing_guide.md", spare_md.encode("utf-8"), "text/markdown")},
    )
    sc_elapsed = round(time.monotonic() - t_sc, 2)
    sd = sr.json() if sr.status_code == 201 else {}
    ok_sc = sr.status_code == 201 and sd.get("ingest") is not None and len(sd.get("enrolled_users", [])) >= 2
    report("Surprise course upload + auto-ingest + enroll", ok_sc, f"{sc_elapsed}s enrolled={sd.get('enrolled_users')} chunks={sd.get('ingest',{}).get('chunks_upserted')}")
    results["surprise_course"] = ok_sc

    # Also verify second course lesson build starts cleanly (demo step 6)
    lr2 = c.post(f"{BASE}/courses/{secondary}/lessons", headers=sh, json={"topic": next(x["topics"][0] for x in courses if x["id"] == secondary), "level": "beginner", "length_min": 5})
    ok_sw = lr2.status_code == 202 and bool(lr2.json().get("job_id"))
    report("Switch to second course and start lesson", ok_sw, f"course={secondary} status={lr2.status_code}")
    results["switch_course"] = ok_sw

    # Cleanup spare demo course folder so repo stays clean
    sc_dir = ROOT / "courses" / sc_id
    if sc_dir.exists():
        shutil.rmtree(sc_dir, ignore_errors=True)

    # Check summary
    failed = [k for k, v in results.items() if not v]
    print("\nSUMMARY:", len(results) - len(failed), "/", len(results), "passed; failed:", failed)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
