"""商品查询与选购条件解析。"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from ..db import many

SCENE_WORDS = {
    "运动": ("跑步", "运动", "健身", "骑行", "夜跑", "马拉松", "跳绳", "撸铁"),
    "通勤": ("通勤", "地铁", "公交", "飞机", "高铁", "出差"),
    "办公": ("办公", "会议", "开会", "网课", "上课"),
    "游戏": ("游戏", "电竞", "吃鸡", "打游戏"),
    "日常": ("日常", "学生", "听歌", "追剧"),
}
FEATURE_WORDS = {
    "降噪": ("降噪", "隔音", "太吵"),
    "防水": ("防水", "防汗", "出汗"),
    "低延迟": ("低延迟", "延迟低", "不延迟"),
    "骨传导": ("骨传导", "不入耳", "开放式"),
    "头戴": ("头戴",),
    "通话清晰": ("通话", "麦克风", "打电话"),
}

_CN_DIGIT = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2, "〇": 0}
_CN_UNIT = {"十": 10, "百": 100, "千": 1000}


def _cn_to_int(text: str) -> int | None:
    """三百 → 300，一百五 → 150，两百五十 → 250。"""
    total, digit, last_unit = 0, 0, 1
    for ch in text:
        if ch in _CN_DIGIT:
            digit = _CN_DIGIT[ch]
        elif ch in _CN_UNIT:
            total += (digit or 1) * _CN_UNIT[ch]
            digit, last_unit = 0, _CN_UNIT[ch]
        else:
            return None
    if digit:
        total += digit * (last_unit // 10 if last_unit >= 100 and text[-2] in _CN_UNIT else 1)
    return total or None


_NUM = r"(\d{2,5}(?:\.\d+)?|[一二两三四五六七八九十百千零]{2,7})"
_YUAN = r"\s*(?:元|块钱|块|rmb|¥)?\s*"


def _num(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return _cn_to_int(text)


def parse_budget(text: str) -> dict[str, int]:
    """返回 {min, max}（单位：分）。没提到预算时返回空字典。"""
    t = text.lower().replace("，", ",").replace("￥", "¥")
    to_cents = lambda v: int(round(v * 100))  # noqa: E731

    if m := re.search(_NUM + _YUAN + r"(?:-|~|～|—|到|至)\s*¥?" + _NUM, t):
        low, high = _num(m[1]), _num(m[2])
        if low and high:
            return {"min": to_cents(min(low, high)), "max": to_cents(max(low, high))}
    if m := re.search(_NUM + _YUAN + r"(?:以内|之内|以下|内|封顶|不到)", t):
        if v := _num(m[1]):
            return {"max": to_cents(v)}
    if m := re.search(r"(?:不超过|不要超过|别超过|低于|少于|最多|不高于|控制在)\s*¥?" + _NUM, t):
        if v := _num(m[1]):
            return {"max": to_cents(v)}
    if m := re.search(_NUM + _YUAN + r"(?:以上|起步|往上)|(?:高于|不低于|至少)\s*¥?" + _NUM, t):
        if v := _num(m[1] or m[2]):
            return {"min": to_cents(v)}
    if m := re.search(_NUM + _YUAN + r"(?:左右|上下|出头)", t):
        if v := _num(m[1]):
            return {"min": to_cents(v * 0.8), "max": to_cents(v * 1.2)}
    if m := re.search(r"预算\D{0,4}?¥?" + _NUM, t):
        if v := _num(m[1]):
            return {"max": to_cents(v)}
    return {}


def _match(words: dict[str, tuple[str, ...]], text: str) -> str | None:
    return next((key for key, group in words.items() if any(w in text for w in group)), None)


def parse_scene(text: str) -> str | None:
    return _match(SCENE_WORDS, text)


def parse_feature(text: str) -> str | None:
    return _match(FEATURE_WORDS, text)


def row_to_product(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **row,
        "scenes": json.loads(row["scenes"]),
        "features": json.loads(row["features"]),
        "on_sale": bool(row["on_sale"]),
    }


def search(conn: sqlite3.Connection, cond: dict[str, Any], limit: int = 4) -> list[dict[str, Any]]:
    """只返回在售且有货的商品，价格从低到高。每次都查库，下架与改价立即生效。"""
    rows = many(conn, "SELECT * FROM products WHERE on_sale = 1 AND stock > 0 ORDER BY price_cents, id")
    result = []
    for product in map(row_to_product, rows):
        if cond.get("max") is not None and product["price_cents"] > cond["max"]:
            continue
        if cond.get("min") is not None and product["price_cents"] < cond["min"]:
            continue
        if cond.get("scene") and cond["scene"] not in product["scenes"]:
            continue
        if cond.get("feature") and cond["feature"] not in product["features"] and cond["feature"] != product["form"]:
            continue
        result.append(product)
    return result[:limit]


def find_by_name(conn: sqlite3.Connection, text: str) -> dict[str, Any] | None:
    """顾客直接提到型号时返回该商品（含已下架或缺货的，由调用方说明状态）。"""
    squash = lambda s: re.sub(r"\s+", "", s).lower()  # noqa: E731
    target = squash(text)
    best = None
    for product in map(row_to_product, many(conn, "SELECT * FROM products")):
        model = squash(product["name"].replace("回声", "").replace("耳机", ""))
        if model and model in target and (best is None or len(model) > len(best[0])):
            best = (model, product)
    return best[1] if best else None


def yuan(cents: int) -> str:
    return f"{cents / 100:.2f}".rstrip("0").rstrip(".")


def describe(cond: dict[str, Any]) -> str:
    """把当前条件说成一句人话，追问时让顾客知道预算还记着。"""
    low, high = cond.get("min"), cond.get("max")
    price = ""
    if low and high:
        price = f"{yuan(low)}～{yuan(high)} 元"
    elif high:
        price = f"{yuan(high)} 元以内"
    elif low:
        price = f"{yuan(low)} 元以上"
    kind = f"{cond.get('scene') or ''}{cond.get('feature') or ''}耳机"
    return f"{price}的{kind}" if price else kind


def card(product: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "sku", "name", "form", "scenes", "features", "summary", "price_cents", "stock")
    return {k: product[k] for k in keys}
