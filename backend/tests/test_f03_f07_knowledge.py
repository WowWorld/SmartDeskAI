"""F03 政策问答，F07 知识库。"""

import io

import pytest
from docx import Document

QUESTION = "已经签收了，有一边没声音还能换吗？"


def upload(admin, text, name="售后服务政策", version="V2.0", file_name="policy.txt", doc_type="after_sales", **extra):
    data = text if isinstance(text, bytes) else text.encode()
    r = admin.http.post("/api/admin/documents", files={"file": (file_name, data)}, data={"name": name, "version": version, "doc_type": doc_type, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def published(admin):
    return [d for d in admin.get("/api/admin/documents").json() if d["publish_status"] == "published"]


def test_f03_answer_cites_document_version_and_paragraph(jia):
    message = jia.say(QUESTION)
    cite = jia.card(message, "citations")["items"][0]
    assert (cite["name"], cite["version"], cite["seq"]) == ("售后服务政策", "V1.2", 1)
    assert "15 天内" in message["content"] and "A102" in message["content"]
    assert jia.card(message, "exchange_form")["order_id"] == "A102"


@pytest.mark.parametrize(
    ("question", "doc", "seq"),
    [
        ("换货的运费谁出？", "售后服务政策", 4),
        ("保修多久？", "保修政策", 1),
        ("多久能发货", "物流配送说明", 1),
        ("包邮吗", "物流配送说明", 3),
        ("怎么连蓝牙", "耳机使用帮助", 1),
        ("耳机进水了还能换吗", "售后服务政策", 3),
        ("可以无理由退货吗", "售后服务政策", 2),
        ("新疆几天能到", "物流配送说明", 2),
        ("换货流程是怎样的", "售后服务政策", 5),
        ("我的手机号是 13812345678，保修多久？", "保修政策", 1),
        ("你好，我上周在你们店买的，换货的运费谁出？", "售后服务政策", 4),
    ],
)
def test_f03_known_questions(jia, question, doc, seq):
    message = jia.say(question)
    cites = jia.card(message, "citations")
    assert cites, message["content"]
    assert (doc, seq) in [(c["name"], c["seq"]) for c in cites["items"]]


@pytest.mark.parametrize("question", ["能开增值税专票吗？", "支持比特币付款吗？", "可以寄到国外吗？", "有以旧换新补贴吗？", "你们老板是谁？", "实体店在哪里？", "签收后，能用比特币付款吗？", "我买了耳机，能送我一个手机壳吗？"])
def test_f03_unknown_questions_say_no_basis_and_offer_human(jia, question):
    message = jia.say(question)
    assert "没有能回答" in message["content"], message["content"]
    assert jia.card(message, "handoff_offer") and not jia.card(message, "citations")


def test_f07_upload_publish_disable_changes_answers(admin, jia, yi):
    doc = upload(admin, "一、质量问题换货\n自签收之日起 30 天内，商品出现非人为损坏的质量问题，可申请换货。")
    assert doc["parse_status"] == "parsed" and doc["rules"]["exchange_days"] == 30 and doc["publish_status"] == "draft"
    assert "V1.2" in str(jia.say(QUESTION)["cards"])  # 草稿不参与检索

    admin.post(f"/api/admin/documents/{doc['id']}/publish")
    assert [d["version"] for d in published(admin) if d["doc_type"] == "after_sales"] == ["V2.0"]  # 旧版本自动停用
    message = jia.say(QUESTION)
    assert "30 天内" in message["content"] and jia.card(message, "citations")["items"][0]["version"] == "V2.0"

    admin.post(f"/api/admin/documents/{doc['id']}/disable")
    jia.post("/api/customer/conversation/close", {})
    for client in (jia, yi):  # 新会话不再引用，也没有旧版本悄悄顶上
        fresh = client.say(QUESTION)
        assert "售后服务政策" not in str(fresh["cards"])
        assert "V2.0" not in str(fresh) and client.card(fresh, "handoff_offer")


def test_f07_expired_document_is_not_used(admin, jia):
    doc = upload(admin, "自签收之日起 99 天内，质量问题可申请换货。", effective_to="2020-01-01")
    r = admin.post(f"/api/admin/documents/{doc['id']}/publish")
    assert r.status_code == 409 and "已过失效日期" in r.json()["message"]
    assert "99 天" not in jia.say(QUESTION)["content"]


def test_f07_future_version_keeps_current_until_effective(admin, jia):
    doc = upload(admin, "自签收之日起 60 天内，质量问题可申请换货。", effective_from="2099-01-01")
    admin.post(f"/api/admin/documents/{doc['id']}/publish")
    assert "15 天内" in jia.say(QUESTION)["content"]
    current = next(d for d in published(admin) if d["version"] == "V1.2")
    assert current["effective_to"] == "2098-12-31"


@pytest.mark.parametrize(
    ("file_name", "data", "reason"),
    [
        ("政策.xlsx", b"PK", "不支持 .xlsx 格式"),
        ("空文件.txt", b"", "文件是空的"),
        ("坏文件.docx", b"not a docx", "DOCX 文件损坏"),
        ("坏文件.pdf", b"not a pdf", "PDF"),
        ("无正文.txt", "目录".encode(), "没有识别到正文"),
        ("太大.txt", b"a" * (5 * 1024 * 1024 + 1), "超过 5 MB"),
    ],
)
def test_f07_failed_parse_reports_file_and_reason(admin, file_name, data, reason):
    doc = upload(admin, data, file_name=file_name)
    assert doc["parse_status"] == "failed" and doc["file_name"] == file_name and reason in doc["parse_error"]
    assert admin.post(f"/api/admin/documents/{doc['id']}/publish").status_code == 409


def test_f07_scanned_pdf_is_rejected_with_reason(admin):
    from pypdf import PdfWriter

    writer, buffer = PdfWriter(), io.BytesIO()
    writer.add_blank_page(200, 200)
    writer.write(buffer)
    assert "扫描件" in upload(admin, buffer.getvalue(), file_name="扫描.pdf")["parse_error"]


def test_f07_docx_table_and_gbk_text(admin):
    document, buffer = Document(), io.BytesIO()
    document.add_heading("一、发票", 1)
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "电子发票", "签收后可在订单页申请，1 个工作日内开具。"
    document.save(buffer)
    doc = upload(admin, buffer.getvalue(), name="发票说明", version="V1", file_name="发票.docx", doc_type="other")
    assert doc["chunks"][0]["content"] == "电子发票：签收后可在订单页申请，1 个工作日内开具。"
    assert upload(admin, "一、说明\n这是一段国标编码的文字内容。".encode("gb18030"), file_name="gbk.txt")["parse_status"] == "parsed"


def test_f07_search_test_shows_scores(admin):
    r = admin.post("/api/admin/documents/search", {"query": "换货运费谁承担"}).json()
    assert r["answerable"] and r["hits"][0]["heading"] == "运费承担" and r["hits"][0]["used"]
    assert not admin.post("/api/admin/documents/search", {"query": "支持比特币付款吗"}).json()["answerable"]
