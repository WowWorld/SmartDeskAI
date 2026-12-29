"""知识库：入库、发布、停用与检索。检索只看“已发布且在有效期内”的文档。"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import date, timedelta
from typing import Any

from ..db import dumps, many, one, tx
from ..errors import AppError
from ..timeutil import now_iso, today
from .kb_parse import ParseError, extract_rules, parse

DOC_TYPES = {"after_sales": "售后政策", "logistics": "物流说明", "warranty": "保修政策", "faq": "使用帮助", "other": "其他"}

EFFECTIVE = (
    "d.publish_status = 'published' AND d.parse_status = 'parsed' "
    "AND (d.effective_from IS NULL OR d.effective_from <= :today) "
    "AND (d.effective_to IS NULL OR d.effective_to >= :today)"
)

# 顾客口语 → 政策用语。只扩展含义明确的说法
SYNONYMS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"没声音|没有声音|无声|不出声|不响|听不见|坏了|坏的|杂音|连不上|充不进|有问题"), "质量问题 故障"),
    (re.compile(r"能换|换吗|换新|换一[个副]|调换|更换|想换|要换|可以换"), "换货"),
    (re.compile(r"能退|退吗|退掉|不想要|退回|想退|要退|可以退"), "退货"),
    (re.compile(r"退钱|退款|钱.{0,4}退"), "退款"),
    (re.compile(r"质保|维修|能修|修吗|免费修"), "保修"),
    (re.compile(r"邮费|快递费|寄回.{0,4}钱"), "运费"),
    (re.compile(r"摔|进水|泡水|压坏"), "人为损坏"),
    (re.compile(r"怎么连|连接|配对|蓝牙"), "蓝牙配对"),
    (re.compile(r"几天到|多久到|什么时候发|多久发|发货"), "发货 送达"),
    (re.compile(r"谁(?:来)?(?:出|付|掏|承担|负责)"), "承担"),
]
_NOISE = re.compile(r"请问|你好|您好|一下|什么|怎么|怎样|如何|多久|多少|几天|可以|能不能|是否|有没有|还是|已经|我的|你们|咱们|这个|那个|耳机|现在|帮我|告诉|想问|知道|[的了吗呢吧啊呀我你您还有能会要是在和跟就都也很]")


def _runs(text: str) -> list[list[str]]:
    """按连续文字切开，每段给出二元词序列。"""
    runs = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", text.lower()):
        runs.append([run] if re.match(r"[a-z0-9]", run) else [run[i : i + 2] for i in range(len(run) - 1)])
    return runs


def _bigrams(text: str) -> list[str]:
    return [token for run in _runs(text) for token in run]


def _query_terms(query: str, vocabulary: set[str]) -> set[str]:
    """问题中的检索词，含同义扩展。"""
    expanded = " ".join(target for pattern, target in SYNONYMS if pattern.search(query))
    rest = query
    for pattern, _ in SYNONYMS:
        rest = pattern.sub(" ", rest)
    terms = set(_bigrams(expanded))
    for run in _runs(_NOISE.sub(" ", rest)):
        for i, token in enumerate(run):
            # “换货运费”会切出“货运”。前后都是已知词而它不是，说明只是跨了词界，不算缺失信息
            boundary = token not in vocabulary and 0 < i < len(run) - 1 and run[i - 1] in vocabulary and run[i + 1] in vocabulary
            if not boundary:
                terms.add(token)
    return terms


def published_chunks(conn: sqlite3.Connection, doc_type: str | None = None) -> list[dict[str, Any]]:
    sql = (
        "SELECT c.id, c.seq, c.heading, c.content, d.id AS doc_id, d.name, d.version, d.doc_type, d.file_name "
        f"FROM kb_chunks c JOIN kb_documents d ON d.id = c.doc_id WHERE {EFFECTIVE}"
    )
    params: dict[str, Any] = {"today": today().isoformat()}
    if doc_type:
        sql += " AND d.doc_type = :doc_type"
        params["doc_type"] = doc_type
    return many(conn, sql + " ORDER BY d.id, c.seq", params)


MIN_COVERAGE = 0.42


def rank(chunks: list[dict[str, Any]], query: str, limit: int = 3) -> list[dict[str, Any]]:
    """二元词 BM25。coverage 是问题里有多少信息量被该段命中，低于门槛即视为“没有依据”。"""
    bags = [_bigrams(f"{c['heading']} {c['heading']} {c['content']}") for c in chunks]
    terms = _query_terms(query, {t for bag in bags for t in bag})
    if not terms or not bags:
        return []
    total = len(bags)
    average = sum(map(len, bags)) / total
    df = {t: sum(t in bag for bag in map(set, bags)) for t in terms}
    idf = {t: math.log(1 + (total - n + 0.5) / (n + 0.5)) for t, n in df.items()}
    # 资料里没有的词 idf 最高，会明显拉低覆盖率，借此识别“资料不足”
    weight = sum(idf.values())
    scored = []
    for chunk, bag in zip(chunks, bags, strict=True):
        score = hit = 0.0
        for t in terms:
            tf = bag.count(t)
            if tf:
                score += idf[t] * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(bag) / average))
                hit += idf[t]
        if hit:
            scored.append({**chunk, "score": round(score, 3), "coverage": round(hit / weight, 3)})
    scored.sort(key=lambda c: (-c["score"], c["doc_id"], c["seq"]))
    return scored[:limit]


_ASKING = re.compile(r"吗|么|呢|能不能|可不可以|可以|是否|怎么|如何|怎样|多久|多少|几天|谁|哪|什么")


def _candidates(query: str) -> list[str]:
    """整句优先，其次是其中真正在提问的分句。

    “我的手机号是…，保修多久？”前半句与问题无关，会拉低覆盖率。只取带疑问的分句，
    避免“签收后，能用比特币付款吗”因为“签收后”三个字就被当成有依据。
    """
    parts = [p.strip() for p in re.split(r"[，。；！？,.;!?\s]+", query) if p.strip()]
    return [query, *(p for p in reversed(parts) if p != query and _ASKING.search(p))]


def search(conn: sqlite3.Connection, query: str, limit: int = 3) -> list[dict[str, Any]]:
    """可作为回答依据的段落。没有足够依据时返回空列表。"""
    chunks = published_chunks(conn)
    ranked = next((r for q in _candidates(query) if (r := rank(chunks, q, limit)) and r[0]["coverage"] >= MIN_COVERAGE), None)
    if not ranked:
        return []
    best = ranked[0]
    return [c for c in ranked if c["score"] >= best["score"] * 0.6 and c["coverage"] >= MIN_COVERAGE * 0.6]


def citation(chunk: dict[str, Any]) -> dict[str, Any]:
    return {k: chunk[k] for k in ("doc_id", "name", "version", "seq", "heading", "content")}


def cite_text(chunk: dict[str, Any]) -> str:
    return f"《{chunk['name']}》{chunk['version']} 第 {chunk['seq']} 段"


def exchange_policy(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """当前生效的售后政策及其换货期限。缺失或识别不出期限时返回 None，由调用方转人工。"""
    doc = one(
        conn,
        f"SELECT d.* FROM kb_documents d WHERE {EFFECTIVE} AND d.doc_type = 'after_sales' ORDER BY d.id DESC LIMIT 1",
        {"today": today().isoformat()},
    )
    if not doc:
        return None
    rules = json.loads(doc["rules"])
    if "exchange_days" not in rules:
        return None
    chunk = one(conn, "SELECT seq, heading, content FROM kb_chunks WHERE doc_id = ? AND seq = ?", (doc["id"], rules["exchange_seq"]))
    return {"doc_id": doc["id"], "name": doc["name"], "version": doc["version"], "days": rules["exchange_days"], **(chunk or {})}


# ---------- 管理 ----------


def to_public(doc: dict[str, Any]) -> dict[str, Any]:
    day = today().isoformat()
    expired = bool(doc["effective_to"] and doc["effective_to"] < day)
    upcoming = bool(doc["effective_from"] and doc["effective_from"] > day)
    return {
        **doc,
        "rules": json.loads(doc["rules"]),
        "doc_type_label": DOC_TYPES[doc["doc_type"]],
        "in_effect": doc["publish_status"] == "published" and not expired and not upcoming,
        "expired": expired,
        "upcoming": upcoming,
    }


def list_documents(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = many(
        conn,
        "SELECT d.*, (SELECT COUNT(*) FROM kb_chunks c WHERE c.doc_id = d.id) AS chunk_count "
        "FROM kb_documents d ORDER BY d.id DESC",
    )
    return [to_public(r) for r in rows]


def get_document(conn: sqlite3.Connection, doc_id: int) -> dict[str, Any]:
    doc = one(conn, "SELECT * FROM kb_documents WHERE id = ?", (doc_id,))
    if not doc:
        raise AppError(404, "not_found", "没有找到这份文档。")
    return {**to_public(doc), "chunks": many(conn, "SELECT seq, heading, content FROM kb_chunks WHERE doc_id = ? ORDER BY seq", (doc_id,))}


def _check_dates(start: str | None, end: str | None) -> None:
    try:
        parsed = [date.fromisoformat(d) if d else None for d in (start, end)]
    except ValueError as exc:
        raise AppError(422, "bad_date", "日期格式应为 YYYY-MM-DD。") from exc
    if parsed[0] and parsed[1] and parsed[0] > parsed[1]:
        raise AppError(422, "bad_date", "生效日期不能晚于失效日期。")


def add_document(
    conn: sqlite3.Connection,
    *,
    name: str,
    version: str,
    doc_type: str,
    file_name: str,
    data: bytes,
    effective_from: str | None = None,
    effective_to: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """解析失败也留一条记录，管理员能看到是哪个文件、为什么失败。"""
    if doc_type not in DOC_TYPES:
        raise AppError(422, "bad_doc_type", "请选择文档类型。")
    _check_dates(effective_from, effective_to)
    file_name = file_name.replace("\\", "/").rsplit("/", 1)[-1][:120]
    try:
        chunks, error = parse(file_name, data), ""
    except ParseError as exc:
        chunks, error = [], str(exc)
    rules = extract_rules(chunks) if doc_type == "after_sales" else {}
    ext = file_name.rsplit(".", 1)[-1].lower()[:10] if "." in file_name else ""
    ts = created_at or now_iso()
    with tx(conn):
        cur = conn.execute(
            "INSERT INTO kb_documents(name, version, doc_type, file_name, file_ext, file_size, parse_status, parse_error, "
            "rules, effective_from, effective_to, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (name, version, doc_type, file_name, ext, len(data), "failed" if error else "parsed", error,
             dumps(rules), effective_from or None, effective_to or None, ts, ts),
        )
        doc_id = int(cur.lastrowid or 0)
        conn.executemany(
            "INSERT INTO kb_chunks(doc_id, seq, heading, content) VALUES (?, ?, ?, ?)",
            [(doc_id, c["seq"], c["heading"], c["content"]) for c in chunks],
        )
    return get_document(conn, doc_id)


def publish(conn: sqlite3.Connection, doc_id: int) -> dict[str, Any]:
    """发布新版本时，同名旧版本与其他售后政策让位，保证同一时刻只有一份口径。

    新版本立即生效则旧版本停用；新版本将来才生效，则旧版本用到前一天为止，中间不留空档。
    """
    doc = get_document(conn, doc_id)
    if doc["parse_status"] != "parsed":
        raise AppError(409, "not_parsed", f"《{doc['name']}》解析失败，不能发布：{doc['parse_error']}")
    if doc["expired"]:
        raise AppError(409, "expired", f"《{doc['name']}》已过失效日期 {doc['effective_to']}，不能发布。")
    siblings = "publish_status = 'published' AND id <> ? AND (name = ? OR (doc_type = 'after_sales' AND ? = 'after_sales'))"
    params = (doc_id, doc["name"], doc["doc_type"])
    with tx(conn):
        if doc["upcoming"]:
            last_day = (date.fromisoformat(doc["effective_from"]) - timedelta(days=1)).isoformat()
            conn.execute(
                f"UPDATE kb_documents SET effective_to = MIN(COALESCE(effective_to, ?), ?), updated_at = ? WHERE {siblings}",
                (last_day, last_day, now_iso(), *params),
            )
        else:
            conn.execute(f"UPDATE kb_documents SET publish_status = 'disabled', updated_at = ? WHERE {siblings}", (now_iso(), *params))
        conn.execute("UPDATE kb_documents SET publish_status = 'published', updated_at = ? WHERE id = ?", (now_iso(), doc_id))
    return get_document(conn, doc_id)


def disable(conn: sqlite3.Connection, doc_id: int) -> dict[str, Any]:
    get_document(conn, doc_id)
    with tx(conn):
        conn.execute("UPDATE kb_documents SET publish_status = 'disabled', updated_at = ? WHERE id = ?", (now_iso(), doc_id))
    return get_document(conn, doc_id)
