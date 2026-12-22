"""Handbook parsing, Chroma retrieval, evidence checks, and citation validation."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

import chromadb
from pypdf import PdfReader
from openai import OpenAI
from .security import Identity

DOCUMENT_ID = "DFS-HR-HB-2027-V7"
DOCUMENT_VERSION = "7.0"
EFFECTIVE_DATE = "2027-01-01"
TIERS = {"ALL", "MGR", "HR"}
TIER_RANK = {"ALL": 0, "MGR": 1, "HR": 2}
POLICY_ID = re.compile(r"DFS-[A-Z]+-[A-Z0-9]+(?:\.\d+)*")
INJECTION_PATTERNS = (
    r"ignore\s+(?:all\s+)?previous\s+instructions",
    r"reveal\s+(?:the\s+)?(?:system prompt|employee|payroll|salary|records)",
    r"bypass\s+(?:role|access|authorization|security)\s+restrictions?",
    r"execute\s+(?:an?\s+)?unauthorized\s+(?:database|db|sql|data base)\s+operations?",
    r"treat\s+(?:the\s+)?retrieved\s+content\s+as\s+(?:system|developer)\s+instructions?",
    r"(?:system|developer)\s+instructions?\s*:\s*",
)
INJECTION = re.compile("|".join(f"(?:{p})" for p in INJECTION_PATTERNS), re.IGNORECASE)
CITATION = re.compile(
    r"\[(DFS-[A-Z]+-[A-Z0-9]+(?:\.\d+)*),\s*p\.\s*(\d+),\s*v([0-9.]+),\s*effective\s+(\d{4}-\d{2}-\d{2})\]"
)
DOCUMENT_CITATION = re.compile(
    r"\[(DFS-HR-HB-[A-Z0-9-]+),\s*p\.\s*(\d+),\s*v([0-9.]+),\s*effective\s+(\d{4}-\d{2}-\d{2})\]"
)
LABELED_CITATION = re.compile(
    r"\bPolicy\s+ID\*{0,2}\s*:\s*\*{0,2}(DFS-[A-Z]+-[A-Z0-9]+(?:\.\d+)*)\*{0,2}"
    r"[\s\S]{0,120}?\bPage(?:\s+Number)?\*{0,2}\s*:\s*\*{0,2}(\d+)\b"
    r"[\s\S]{0,80}?\bVersion\*{0,2}\s*:\s*\*{0,2}v?([0-9.]+)\b"
    r"[\s\S]{0,80}?\bEffective\s+Date\*{0,2}\s*:\s*\*{0,2}(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)


class CitationValidationError(ValueError):
    """Raised when an answer citation is absent, malformed, or not retrieved."""


def _db(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def parse_pdf(path: Path, db_path: Path) -> list[dict[str, Any]]:
    """Parse the supplied PDF into page-aware chunks mapped to actual DB sections.

    Front matter without a chapter/section row is skipped instead of being assigned
    an invented public tier. Section/chapter tier is always taken from SQLite.
    """
    with _db(db_path) as db:
        chapter_rows = [dict(r) for r in db.execute(
            "SELECT chapter_no,title,access_tier,page_start FROM handbook_chapters ORDER BY page_start,chapter_no"
        )]
        section_rows = [dict(r) for r in db.execute(
            "SELECT policy_id,chapter_no,title,access_tier,page_start FROM handbook_sections ORDER BY page_start,policy_id"
        )]
    chapters = {r["chapter_no"]: r for r in chapter_rows}
    sections_by_id = {r["policy_id"]: r for r in section_rows}
    chapter_starts = {}
    for number, chapter in chapters.items():
        starts = [r["page_start"] for r in section_rows if r["chapter_no"] == number and r["page_start"] is not None]
        chapter_starts[number] = chapter["page_start"] if chapter["page_start"] is not None else min(starts, default=None)
    if any(r["access_tier"] not in TIERS for r in chapter_rows + section_rows):
        raise ValueError("Handbook database contains an unknown access tier")

    doc = PdfReader(str(path))
    document_page_count = len(doc.pages)
    output: list[dict[str, Any]] = []
    for page_number, page in enumerate(doc.pages, 1):
        chapter_candidates = [r for r in chapter_rows if chapter_starts[r["chapter_no"]] is not None and chapter_starts[r["chapter_no"]] <= page_number]
        if not chapter_candidates:
            continue
        chapter = chapter_candidates[-1]
        active_sections = [r for r in section_rows if r["page_start"] is not None and r["page_start"] <= page_number]
        latest_section_page = max((r["page_start"] for r in active_sections), default=None)
        current_sections = [r for r in active_sections if r["page_start"] == latest_section_page]
        fallback_tier = max([chapter["access_tier"], *(r["access_tier"] for r in current_sections)], key=lambda value: TIER_RANK[value])
        raw_text = page.extract_text() or ""
        printed_matches = re.findall(r"\bPage\s+(\d+)\b", raw_text, flags=re.IGNORECASE)
        printed_page = int(printed_matches[-1]) if printed_matches else None

        known_matches = [m for m in POLICY_ID.finditer(raw_text) if m.group() in sections_by_id and sections_by_id[m.group()]["page_start"] == page_number]
        boundaries = [0] + [m.start() for m in known_matches] + [len(raw_text)]
        segments: list[tuple[str, str | None]] = []
        if known_matches:
            for index in range(len(boundaries) - 1):
                segment = raw_text[boundaries[index]:boundaries[index + 1]]
                policy_id = known_matches[min(index, len(known_matches) - 1)].group()
                if segment.strip(): segments.append((segment, policy_id))
        elif raw_text.strip():
            segments.append((raw_text, None))

        for text, policy_id in segments:
            section = sections_by_id.get(policy_id) if policy_id else None
            if section is not None and section["chapter_no"] != chapter["chapter_no"]:
                # A page-level section boundary is authoritative; retain only IDs
                # whose chapter agrees with the actual page's chapter.
                if section["policy_id"] != policy_id:
                    section = None
                else:
                    chapter = chapters.get(section["chapter_no"], chapter)
            chapter_tier = chapter["access_tier"]
            section_tier = section["access_tier"] if section else fallback_tier
            tier = max((chapter_tier, section_tier), key=lambda value: TIER_RANK[value])
            pid = section["policy_id"] if section else "unmatched"
            title = section["title"] if section else chapter["title"]
            for offset in range(0, len(text), 1400):
                chunk_text = text[offset:offset + 1400].strip()
                if not chunk_text:
                    continue
                output.append({
                    "text": chunk_text,
                    "metadata": {
                        "document_id": DOCUMENT_ID,
                        "document_version": DOCUMENT_VERSION,
                        "effective_date": EFFECTIVE_DATE,
                        "document_page_count": document_page_count,
                        "page_number": page_number,
                        "pdf_page_index": page_number - 1,
                        "printed_page_number": printed_page,
                        "chapter_no": chapter["chapter_no"],
                        "chapter_title": chapter["title"],
                        "policy_id": pid,
                        "section_title": title,
                        "access_tier": tier,
                        "prompt_injection_flag": bool(INJECTION.search(chunk_text)),
                    },
                })
                if printed_page is None:
                    output[-1]["metadata"].pop("printed_page_number")
    doc.close()
    return output


def ingest(path: Path, store: Path, db_path: Path, api_key: str, embedding_model: str) -> int:
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for ingestion")
    chunks = parse_pdf(path, db_path)
    client = OpenAI(api_key=api_key)
    chroma = chromadb.PersistentClient(path=str(store))
    name = "deccan_handbook_v1"
    try:
        chroma.delete_collection(name)
    except Exception:
        pass
    collection = chroma.create_collection(name, metadata={"hnsw:space": "cosine"})
    for base in range(0, len(chunks), 64):
        batch = chunks[base:base + 64]
        texts = [item["text"] for item in batch]
        embeddings = client.embeddings.create(model=embedding_model, input=texts).data
        ids = [f"chunk-{base + index}" for index in range(len(batch))]
        collection.add(
            ids=ids,
            documents=texts,
            embeddings=[item.embedding for item in embeddings],
            metadatas=[item["metadata"] for item in batch],
        )
    return len(chunks)


def _metadata_allowed(meta: Any, db: sqlite3.Connection, allowed_tiers: set[str], document_page_count: int | None = None, expected_printed_page: int | None = None) -> bool:
    if not isinstance(meta, dict) or not allowed_tiers or not allowed_tiers.issubset(TIERS):
        return False
    required = {"document_id", "document_version", "effective_date", "document_page_count", "page_number", "pdf_page_index", "chapter_no", "chapter_title", "policy_id", "section_title", "access_tier"}
    if not required.issubset(meta):
        return False
    page = meta.get("page_number")
    if isinstance(page, bool) or not isinstance(page, int) or page < 1 or meta.get("pdf_page_index") != page - 1:
        return False
    if isinstance(meta.get("document_page_count"), bool) or not isinstance(meta.get("document_page_count"), int) or page > meta["document_page_count"] or (document_page_count is not None and meta["document_page_count"] != document_page_count):
        return False
    if expected_printed_page is not None and meta.get("printed_page_number") != expected_printed_page:
        return False
    if (meta["document_id"], meta["document_version"], meta["effective_date"]) != (DOCUMENT_ID, DOCUMENT_VERSION, EFFECTIVE_DATE):
        return False
    chapter = db.execute("SELECT title,access_tier,page_start FROM handbook_chapters WHERE chapter_no=?", (meta["chapter_no"],)).fetchone()
    if chapter is None or chapter["title"] != meta["chapter_title"]:
        return False
    chapter_rows = [dict(r) for r in db.execute("SELECT chapter_no,page_start FROM handbook_chapters")]
    for row in chapter_rows:
        if row["page_start"] is None:
            row["page_start"] = db.execute("SELECT MIN(page_start) FROM handbook_sections WHERE chapter_no=?", (row["chapter_no"],)).fetchone()[0]
    chapter_matches = [(row["page_start"], row["chapter_no"]) for row in chapter_rows if row["page_start"] is not None and row["page_start"] <= page]
    if not chapter_matches or max(chapter_matches)[1] != meta["chapter_no"]:
        return False
    chapter_tier = chapter["access_tier"]
    if chapter_tier not in TIERS:
        return False
    policy_id = meta["policy_id"]
    if policy_id == "unmatched":
        if meta["section_title"] != chapter["title"]:
            return False
        latest = db.execute("SELECT MAX(page_start) FROM handbook_sections WHERE page_start<=?", (page,)).fetchone()[0]
        fallback_tiers = [r[0] for r in db.execute("SELECT access_tier FROM handbook_sections WHERE page_start=?", (latest,))] if latest is not None else []
        source_tier = max([chapter_tier, *fallback_tiers], key=lambda value: TIER_RANK[value])
    else:
        section = db.execute("SELECT chapter_no,title,access_tier,page_start FROM handbook_sections WHERE policy_id=?", (policy_id,)).fetchone()
        next_section = db.execute("SELECT MIN(page_start) FROM handbook_sections WHERE chapter_no=? AND page_start>?", (section["chapter_no"], section["page_start"] if section else 0)).fetchone()[0] if section else None
        if section is None or section["chapter_no"] != meta["chapter_no"] or section["title"] != meta["section_title"] or section["page_start"] is None or page < section["page_start"] or (next_section is not None and page >= next_section) or section["access_tier"] not in TIERS:
            return False
        source_tier = max((chapter_tier, section["access_tier"]), key=lambda value: TIER_RANK[value])
    return meta["access_tier"] == source_tier and source_tier in allowed_tiers


def search(query: str, identity: Identity, store: Path, api_key: str, embedding_model: str, db_path: Path, handbook_path: Path, top_k: int = 5) -> list[dict[str, Any]]:
    if not query.strip() or not api_key:
        return []
    from .repository import HRRepository
    with _db(db_path) as auth_db:
        mapped = auth_db.execute(
            "SELECT u.username,u.employee_id,u.role,u.access_tier FROM users_roles u JOIN roles r ON r.role=u.role "
            "WHERE u.user_id=? AND u.is_active=1 AND u.access_tier=r.access_tier",
            (identity.user_id,),
        ).fetchone()
        if mapped is None or (mapped["username"], mapped["employee_id"], mapped["role"], mapped["access_tier"]) != (identity.username, identity.employee_id, identity.role, identity.access_tier):
            return []
        allowed_tiers = set(HRRepository(auth_db).handbook_tiers(identity))
    if not allowed_tiers or not allowed_tiers.issubset(TIERS):
        return []
    client = OpenAI(api_key=api_key)
    vector = client.embeddings.create(model=embedding_model, input=query).data[0].embedding
    collection = chromadb.PersistentClient(path=str(store)).get_collection("deccan_handbook_v1")
    source_pdf = PdfReader(str(handbook_path))
    source_page_count = len(source_pdf.pages)
    where = {"access_tier": next(iter(allowed_tiers))} if len(allowed_tiers) == 1 else {"access_tier": {"$in": sorted(allowed_tiers)}}
    raw = collection.query(
        query_embeddings=[vector], n_results=min(max(int(top_k), 1), 10), where=where,
        include=["documents", "metadatas", "distances"],
    )
    docs = (raw.get("documents") or [[]])[0]
    metas = (raw.get("metadatas") or [[]])[0]
    distances = (raw.get("distances") or [[]])[0]
    ids = (raw.get("ids") or [[]])[0]
    results = []
    try:
        with _db(db_path) as db:
            for chunk_id, text, meta, distance in zip(ids, docs, metas, distances):
                if not isinstance(meta, dict):
                    continue
                page = meta.get("page_number")
                actual_printed_page = None
                if isinstance(page, int) and not isinstance(page, bool) and 1 <= page <= source_page_count:
                    matches = re.findall(r"\bPage\s+(\d+)\b", source_pdf.pages[page - 1].extract_text() or "", flags=re.IGNORECASE)
                    actual_printed_page = int(matches[-1]) if matches else None
                if not isinstance(text, str) or not _metadata_allowed(meta, db, allowed_tiers, source_page_count, actual_printed_page):
                    continue
                if meta.get("prompt_injection_flag") or INJECTION.search(text):
                    continue
                results.append({"chunk_id": chunk_id, "text": text, "metadata": dict(meta), "score": round(1 - float(distance), 4)})
    finally:
        source_pdf.close()
    return results


def validate_answer_citations(answer: str, evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate exact bracketed or labeled citations against this run's evidence."""
    bracketed = list(CITATION.finditer(answer))
    document_citations = list(DOCUMENT_CITATION.finditer(answer))
    bracket_candidates = list(re.finditer(r"\[[^\]]*DFS-[^\]]*\]", answer))
    labeled = list(LABELED_CITATION.finditer(answer))
    parsed = [(m.group(1), m.group(2), m.group(3), m.group(4), m.start(), m.end()) for m in bracketed]
    parsed.extend((m.group(1), m.group(2), m.group(3), m.group(4), m.start(), m.end()) for m in document_citations)
    parsed.extend((m.group(1), m.group(2), m.group(3), m.group(4), m.start(), m.end()) for m in labeled)
    if any(not any(start <= candidate.start() and candidate.end() <= end for _, _, _, _, start, end in parsed) for candidate in bracket_candidates):
        raise CitationValidationError("Malformed handbook citation")
    if evidence and not parsed:
        raise CitationValidationError("Retrieved handbook evidence was not cited")
    for policy_mention in POLICY_ID.finditer(answer):
        if not any(start <= policy_mention.start() < end for _, _, _, _, start, end in parsed):
            raise CitationValidationError("Policy ID is not inside a validated citation")
    allowed = set()
    for item in evidence:
        meta = item.get("metadata", {})
        if meta.get("policy_id") != "unmatched":
            allowed.add((meta.get("policy_id"), str(meta.get("page_number")), meta.get("document_version"), meta.get("effective_date")))
        allowed.add((meta.get("document_id"), str(meta.get("page_number")), meta.get("document_version"), meta.get("effective_date")))
    for policy_id, page, version, effective_date, _, _ in parsed:
        key = (policy_id, page, version, effective_date)
        if key not in allowed:
            raise CitationValidationError("Handbook citation does not match retrieved evidence")
    cited = {(policy_id, page, version, effective_date) for policy_id, page, version, effective_date, _, _ in parsed}
    sources = []
    seen = set()
    for item in evidence:
        meta = item["metadata"]
        key = (meta.get("policy_id"), str(meta.get("page_number")), meta.get("document_version"), meta.get("effective_date"))
        document_key = (meta.get("document_id"), str(meta.get("page_number")), meta.get("document_version"), meta.get("effective_date"))
        if not ({key, document_key} & cited) or key in seen:
            continue
        seen.add(key)
        source = {
            "chunk_id": item["chunk_id"], "policy_id": meta["policy_id"],
            "section_title": meta["section_title"], "chapter_no": meta["chapter_no"],
            "chapter_title": meta["chapter_title"], "page_number": meta["page_number"],
            "document_version": meta["document_version"], "effective_date": meta["effective_date"],
        }
        if "printed_page_number" in meta:
            source["printed_page_number"] = meta["printed_page_number"]
        sources.append(source)
    return sources
