#!/usr/bin/env python3
"""Download real open-licence source documents for the three course packs."""

from __future__ import annotations

import html
import json
import math
import re
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "KLH-AI-Tutor-CourseFetcher/1.0 (educational hackathon)"


def fetch_bytes(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def html_to_markdown(raw_html: str) -> str:
    # Remove script/style/nav/toc/footer noise
    cleaned = re.sub(r"<(script|style|nav|header|footer|noscript)[^>]*>[\s\S]*?</\1>", " ", raw_html, flags=re.I)
    cleaned = re.sub(r"<h1[^>]*>([\s\S]*?)</h1>", r"\n\n# \1\n\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<h2[^>]*>([\s\S]*?)</h2>", r"\n\n## \1\n\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<h3[^>]*>([\s\S]*?)</h3>", r"\n\n### \1\n\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<(p|div|tr|li|br)[^>]*>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<pre[^>]*>([\s\S]*?)</pre>", lambda m: "\n\n```\n" + m.group(1) + "\n```\n\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    lines = [ln.strip() for ln in cleaned.splitlines()]
    out = []
    blank = False
    for ln in lines:
        if not ln:
            if not blank:
                out.append("")
            blank = True
        else:
            out.append(ln)
            blank = False
    return "\n".join(out).strip()


def fetch_pg_doc_group(course_dir: Path, out_name: str, title: str, pages: list[str]) -> dict:
    parts = [
        f"# {title}",
        "Source: PostgreSQL 16 Official Documentation",
        "Licence: PostgreSQL License (https://www.postgresql.org/about/licence/)",
        "URLs:",
    ]
    urls = [f"https://www.postgresql.org/docs/16/{p}" for p in pages]
    parts.extend(f"- {u}" for u in urls)
    parts.append("")
    for p in pages:
        url = f"https://www.postgresql.org/docs/16/{p}"
        raw = fetch_bytes(url).decode("utf-8", errors="ignore")
        # Extract main documentation content div if present
        m = re.search(r'<div id="docContent"[^>]*>([\s\S]*?)</div>\s*<div class="navfooter"', raw, re.I)
        snippet = m.group(1) if m else raw
        parts.append(html_to_markdown(snippet))
        parts.append("")

    content = "\n".join(parts).strip() + "\n"
    out_path = course_dir / "sources" / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    words = len(content.split())
    return {
        "file": out_name,
        "title": title,
        "url": urls[0],
        "urls": urls,
        "licence": "PostgreSQL License",
        "bytes": out_path.stat().st_size,
        "words": words,
        "pages": max(1, math.ceil(words / 450)),
    }


def fetch_wikibooks_group(course_dir: Path, out_name: str, title: str, page_titles: list[str]) -> dict:
    parts = [
        f"# {title}",
        "Source: Wikibooks (Wikimedia Foundation)",
        "Licence: Creative Commons Attribution-ShareAlike 4.0 (CC BY-SA 4.0)",
        "URLs:",
    ]
    urls = [f"https://en.wikibooks.org/wiki/{urllib.parse.quote(t.replace(' ', '_'))}" for t in page_titles]
    parts.extend(f"- {u}" for u in urls)
    parts.append("")
    for pt in page_titles:
        api_url = (
            "https://en.wikibooks.org/w/api.php?action=parse&prop=text&format=json&redirects=1&page="
            + urllib.parse.quote(pt)
        )
        data = json.loads(fetch_bytes(api_url).decode("utf-8"))
        html_body = data.get("parse", {}).get("text", {}).get("*", "")
        if html_body:
            parts.append(f"## {pt}")
            parts.append(html_to_markdown(html_body))
            parts.append("")

    content = "\n".join(parts).strip() + "\n"
    out_path = course_dir / "sources" / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    words = len(content.split())
    return {
        "file": out_name,
        "title": title,
        "url": urls[0],
        "urls": urls,
        "licence": "CC BY-SA 4.0",
        "bytes": out_path.stat().st_size,
        "words": words,
        "pages": max(1, math.ceil(words / 450)),
    }


def main() -> None:
    # 1. SDP 41: SQL and Relational Databases (PostgreSQL 16 Official Docs)
    sql_dir = ROOT / "courses" / "sdp41-sql-coach"
    sql_manifest = [
        fetch_pg_doc_group(
            sql_dir,
            "pg16_sql_tutorial.md",
            "PostgreSQL 16 Tutorial: SQL Language, Joins, Aggregates, Foreign Keys, Transactions",
            [
                "tutorial-sql.html",
                "tutorial-select.html",
                "tutorial-join.html",
                "tutorial-agg.html",
                "tutorial-update.html",
                "tutorial-delete.html",
                "tutorial-views.html",
                "tutorial-fk.html",
                "tutorial-transactions.html",
            ],
        ),
        fetch_pg_doc_group(
            sql_dir,
            "pg16_ddl_constraints.md",
            "PostgreSQL 16 Data Definition: Tables, Defaults, Constraints, Altering, Schemas",
            [
                "ddl-basics.html",
                "ddl-default.html",
                "ddl-constraints.html",
                "ddl-alter.html",
                "ddl-schemas.html",
            ],
        ),
        fetch_pg_doc_group(
            sql_dir,
            "pg16_queries_ctes.md",
            "PostgreSQL 16 Queries: Table Expressions, Select Lists, Union, Order, Limit, WITH CTEs",
            [
                "queries-overview.html",
                "queries-table-expressions.html",
                "queries-select-lists.html",
                "queries-union.html",
                "queries-order.html",
                "queries-limit.html",
                "queries-with.html",
            ],
        ),
        fetch_pg_doc_group(
            sql_dir,
            "pg16_indexes_transactions.md",
            "PostgreSQL 16 Indexes and Concurrency Control",
            [
                "indexes-intro.html",
                "indexes-types.html",
                "indexes-multicolumn.html",
                "indexes-unique.html",
                "mvcc-intro.html",
                "transaction-iso.html",
            ],
        ),
    ]
    (sql_dir / "sources_manifest.json").write_text(json.dumps(sql_manifest, indent=2), encoding="utf-8")
    print("SDP 41 ready:", sum(m["pages"] for m in sql_manifest), "pseudo-pages")

    # 2. SDP 2: Provisional Cluster A (Human Nutrition - UH Pressbooks CC BY + Wikibooks CC BY-SA)
    nut_dir = ROOT / "courses" / "sdp02-nutrition-health"
    (nut_dir / "sources").mkdir(parents=True, exist_ok=True)
    pdf_url = "https://pressbooks.oer.hawaii.edu/humannutrition2/open/download?type=pdf"
    pdf_path = nut_dir / "sources" / "uh_human_nutrition_2020.pdf"
    if not pdf_path.is_file():
        pdf_path.write_bytes(fetch_bytes(pdf_url, timeout=120))
    from pypdf import PdfReader
    reader = PdfReader(str(pdf_path))
    nut_manifest = [
        {
            "file": pdf_path.name,
            "title": "Human Nutrition: 2020 Edition (University of Hawaii at Manoa)",
            "url": "https://pressbooks.oer.hawaii.edu/humannutrition2/",
            "download_url": pdf_url,
            "licence": "CC BY 4.0",
            "bytes": pdf_path.stat().st_size,
            "words": None,
            "pages": len(reader.pages),
        },
        fetch_wikibooks_group(
            nut_dir,
            "wikibooks_nutrition_overview.md",
            "Wikibooks: Nutrition and Diet",
            ["Nutrition", "Nutrition and Diet"],
        ),
        fetch_wikibooks_group(
            nut_dir,
            "wikibooks_vitamin_c.md",
            "Wikibooks: Nutrition Vitamin C",
            ["Nutrition/Vitamin C", "Vitamin C"],
        ),
    ]
    (nut_dir / "sources_manifest.json").write_text(json.dumps(nut_manifest, indent=2), encoding="utf-8")
    print("SDP 2 ready:", sum(m["pages"] for m in nut_manifest), "pages")

    # 3. SDP 9: Provisional Cluster B (Finance Fundamentals - Wikibooks CC BY-SA 4.0)
    fin_dir = ROOT / "courses" / "sdp09-personal-finance"
    fin_manifest = [
        fetch_wikibooks_group(
            fin_dir,
            "wikibooks_finance_tvm.md",
            "Wikibooks Principles of Finance: Basics and Time Value of Money",
            [
                "Principles of Finance/Section 1/Chapter 1/The Basics/Money",
                "Principles of Finance/Section 1/Chapter 2/Time Value of Money/Introduction",
                "Principles of Finance/Section 1/Chapter 2/Time Value of Money/Opportunity Cost",
                "Principles of Finance/Section 1/Chapter 2/Time Value of Money/Compounding and FV",
                "Principles of Finance/Section 1/Chapter 2/Time Value of Money/PV and NPV",
                "Principles of Finance/Section 1/Chapter 3/Applications of Time Value of Money/Annuities",
                "Principles of Finance/Section 1/Chapter 3/Applications of Time Value of Money/Perpetuities",
            ],
        ),
        fetch_wikibooks_group(
            fin_dir,
            "wikibooks_finance_markets_bonds.md",
            "Wikibooks Principles of Finance: Markets and Bonds",
            [
                "Principles of Finance/Section 1/Chapter/Financial Markets and Institutions/Interest",
                "Principles of Finance/Section 1/Chapter/Financial Markets and Institutions/Bond Markets",
                "Principles of Finance/Section 1/Chapter/Financial Markets and Institutions/Stock Markets",
                "Principles of Finance/Section 1/Chapter/Financial Markets and Institutions/Money Markets",
                "Principles of Finance/Section 1/Chapter 4/Bonds/Valuation",
                "Principles of Finance/Section 1/Chapter 4/Bonds/YTM",
                "Principles of Finance/Section 1/Chapter 4/Bonds/The Yield Curve",
            ],
        ),
        fetch_wikibooks_group(
            fin_dir,
            "wikibooks_finance_risk_budgeting.md",
            "Wikibooks Principles of Finance and Personal Finance: Risk, Budgeting, Debt",
            [
                "Principles of Finance/Section 1/Chapter 5/Risk/Risk",
                "Principles of Finance/Section 1/Chapter 6/Corp/Beta",
                "Personal Finance/Budgeting",
                "Personal Finance/Paying Debt",
                "Personal Finance/Retirement",
                "Personal Finance/Assets/Stock",
            ],
        ),
    ]
    (fin_dir / "sources_manifest.json").write_text(json.dumps(fin_manifest, indent=2), encoding="utf-8")
    print("SDP 9 ready:", sum(m["pages"] for m in fin_manifest), "pseudo-pages")


if __name__ == "__main__":
    main()
