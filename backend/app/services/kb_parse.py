"""知识库文件解析：文本型 PDF、DOCX、TXT → 段落。"""

from __future__ import annotations

import io
import re
import unicodedata
from typing import Any

MAX_SIZE = 5 * 1024 * 1024
EXTENSIONS = {"pdf", "docx", "txt"}


class ParseError(Exception):
    pass


def _normalize(text: str) -> str:
    # 部分 PDF 会把常用字映射成康熙部首码位（如 ⽤→用），不还原就检索不到
    text = "".join(unicodedata.normalize("NFKC", c) if 0x2E80 <= ord(c) <= 0x2FDF else c for c in text)
    return text.replace("\u00a0", " ").replace("\u200b", "").replace("\r\n", "\n").replace("\r", "\n")


def _from_txt(data: bytes) -> list[str]:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ParseError("无法识别文本编码，请另存为 UTF-8 后重新上传")
    if "\x00" in text:
        raise ParseError("文件内容不是纯文本")
    return _normalize(text).split("\n")


def _from_docx(data: bytes) -> list[str]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:
        raise ParseError("DOCX 文件损坏，或不是有效的 Word 文档") from exc
    lines: list[str] = []
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            lines.append(block.text)
        elif isinstance(block, Table):
            lines += ["：".join(dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip())) for row in block.rows]
    return [_normalize(line) for line in lines]


def _from_pdf(data: bytes) -> list[str]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ParseError("PDF 已加密，请解除密码后重新上传")
        raw = "\n".join(page.extract_text() or "" for page in reader.pages)
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("PDF 文件损坏，无法读取") from exc
    lines = [line.strip() for line in _normalize(raw).split("\n")]
    if not any(lines):
        raise ParseError("PDF 中没有可提取的文字，可能是扫描件。请上传文本型 PDF")
    # PDF 会在版面折行处断开句子，拼回完整段落
    merged: list[str] = []
    for line in lines:
        if merged and line and merged[-1] and not is_heading(merged[-1]) and not is_heading(line) and merged[-1][-1] not in "。！？；：":
            merged[-1] += line
        else:
            merged.append(line)
    return merged


_HEADING = re.compile(r"^(?:第[一二三四五六七八九十\d]+[章节条]|[一二三四五六七八九十]+、|\d+[.、]\s*)")


def is_heading(line: str) -> bool:
    line = line.strip()
    return bool(line) and len(line) <= 24 and bool(_HEADING.match(line)) and line[-1] not in "。；，！？："


def parse(file_name: str, data: bytes) -> list[dict[str, Any]]:
    """返回 [{seq, heading, content}]。失败抛 ParseError，信息可直接给管理员看。"""
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext not in EXTENSIONS:
        raise ParseError(f"不支持 .{ext or '未知'} 格式，请上传 PDF、DOCX 或 TXT")
    if not data:
        raise ParseError("文件是空的")
    if len(data) > MAX_SIZE:
        raise ParseError("文件超过 5 MB")
    lines = {"txt": _from_txt, "docx": _from_docx, "pdf": _from_pdf}[ext](data)

    chunks: list[dict[str, Any]] = []
    heading = ""
    for line in (raw.strip() for raw in lines):
        if not line:
            continue
        if is_heading(line):
            heading = _HEADING.sub("", line).strip() or line
        elif len(line) >= 8 and (heading or line[-1] in "。；！？"):
            chunks.append({"seq": len(chunks) + 1, "heading": heading, "content": line})
    if not chunks:
        raise ParseError("没有识别到正文段落，请检查文件内容")
    return chunks


_NUMERAL = {c: i for i, c in enumerate("零一二三四五六七八九十")}


def extract_rules(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """从售后政策里找出换货期限，供资格核对使用。同一文档出现不同期限时不猜，留空转人工。"""
    pattern = re.compile(r"签收(?:之日起|后|次日起)?[^。；]{0,8}?(\d{1,3}|[一二三四五六七八九十]{1,3})\s*(?:天|日)(?:内|之内)[^。；]{0,40}?换货")
    found: dict[int, int] = {}
    for chunk in chunks:
        for m in pattern.finditer(chunk["content"]):
            raw = m[1]
            if raw.isdigit():
                days = int(raw)
            elif len(raw) == 1:
                days = _NUMERAL[raw]
            elif raw[0] == "十":
                days = 10 + _NUMERAL[raw[1]]
            else:
                days = _NUMERAL[raw[0]] * 10 + (_NUMERAL[raw[2]] if len(raw) == 3 else 0)
            found.setdefault(days, chunk["seq"])
    if len(found) == 1:
        days, seq = next(iter(found.items()))
        return {"exchange_days": days, "exchange_seq": seq}
    if len(found) > 1:
        return {"conflict": sorted(found)}
    return {}
