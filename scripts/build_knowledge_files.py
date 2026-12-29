"""生成演示用的 DOCX 与 PDF 知识库源文件（仓库已附成品，一般不需要重新运行）。

PDF 由本机 Chrome 打印得到，保证是可提取文字的文本型 PDF。
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from docx import Document

OUT = Path(__file__).resolve().parents[1] / "demo-data" / "knowledge"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

LOGISTICS = [
    ("一、发货时间", "现货商品在付款后 24 小时内发货，周日及法定节假日顺延。预售商品以商品页标注的时间为准。"),
    ("二、配送时效", "江浙沪地区发货后 1 至 2 天送达，其他地区 2 至 5 天，新疆、西藏等偏远地区 5 至 8 天。"),
    ("三、配送费用", "单笔订单满 99 元包邮，不满 99 元收取 8 元运费。偏远地区运费以下单页面显示为准。"),
    ("四、签收提醒", "签收时请检查外包装。发现破损请当场拍照并联系客服，店铺核实后补发。"),
]
WARRANTY = [
    ("一、保修期限", "耳机主机与充电盒自签收之日起保修 12 个月。耳塞套、数据线等配件保修 3 个月。"),
    ("二、保修范围", "保修期内出现非人为的性能故障，店铺提供免费维修。同一故障维修两次仍未修好的，免费更换同型号新品。"),
    ("三、非保修范围", "超出保修期、外观磨损、电池正常损耗以及人为损坏不在免费保修范围内，可选择付费维修。"),
]


def build_docx() -> None:
    doc = Document()
    doc.core_properties.author = "回声耳机店（虚构）"
    doc.core_properties.created = doc.core_properties.modified = datetime(2026, 1, 1, tzinfo=timezone.utc)
    doc.add_heading("回声耳机店 物流配送说明 V1.0", 0)
    for title, body in LOGISTICS:
        doc.add_heading(title, 1)
        doc.add_paragraph(body)
    doc.save(str(OUT / "物流配送说明-V1.0.docx"))


def build_pdf() -> None:
    body = "".join(f"<h2>{t}</h2><p>{b}</p>" for t, b in WARRANTY)
    html = (
        "<!doctype html><meta charset=utf-8><title>保修政策 V1.0</title>"
        "<style>@page{margin:22mm}body{font:12pt/1.8 'PingFang SC',sans-serif}h1{font-size:18pt}h2{font-size:13pt}</style>"
        f"<h1>回声耳机店 保修政策 V1.0</h1>{body}"
    )
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "warranty.html"
        source.write_text(html, encoding="utf-8")
        subprocess.run(
            [CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={tmp}/profile",
             f"--print-to-pdf={OUT / '保修政策-V1.0.pdf'}", source.as_uri()],
            check=True, capture_output=True, timeout=60,
        )


if __name__ == "__main__":
    build_docx()
    if Path(CHROME).exists():
        build_pdf()
    else:
        sys.exit("未找到 Google Chrome，已跳过 PDF")
