"""Flow step 1: the rules that must not break. Fake paper text and fake model; no network."""
import json

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool

from cui.research_universe import flow, flow_papers
from cui.research_universe.api import flow as api
from cui.research_universe.api.routes import LibraryContext, LocalPrincipal
from cui.research_universe.store.event_store import InMemoryNativeEventStore
from cui.research_universe.store.paper_store import PaperStore
from cui.research_universe.store.schema import flow_papers as papers_table
from tests.fakes import CapturingLLMClient

XML = """<article><front><article-meta><abstract><sec><title>Methods</title>
<p>A total of 40 adults were recruited. Of these participants, 28 had sufficient sensor data to conduct analysis.</p></sec>
<sec><title>Results</title><p>Using the normalized entropy feature we achieved an accuracy of 86.5%.</p></sec></abstract></article-meta></front>
<body><sec><title>Normalized Entropy</title><p>We defined normalized entropy by dividing the entropy by its maximum value<xref>3</xref>.</p>
<p><graphic/></p><table-wrap><label>Table 1</label><caption><p>Accuracy.</p></caption><table><tr><th>Feature</th><th>Acc</th></tr><tr><td>Normalized entropy</td><td>86.5</td></tr></table></table-wrap></sec></body></article>"""
META = {"source": "openalex", "title": "Phone sensors and depression", "authors": ["Sohrab Saeb", "Mi Zhang"], "year": 2015, "venue": "JMIR", "doi": "10.2196/jmir.4273"}
DEFINITION = "We defined normalized entropy by dividing the entropy by its maximum value"


def answer(**over):
    return json.dumps({"about": "term", "term": "normalized entropy（归一化熵）", "quote": DEFINITION, "explanation": "时间分得有多均匀。",
                       "usage": "用它分出有没有抑郁症状。", "usage_quote": "Using the normalized entropy feature we achieved an accuracy of 86.5%.", **over}, ensure_ascii=False)


class Desk:
    def __init__(self, monkeypatch, replies=(), check=None, against=None, find=None):
        monkeypatch.setattr(api, "lookup", lambda http, kind, value: dict(META))
        monkeypatch.setattr(api, "fetch_blocks", lambda http, meta, search: (flow_papers.xml_blocks(XML)[0], None, "full"))
        self.store = InMemoryNativeEventStore(); self.store.create_active_universe("lib")
        engine = sa.create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        papers_table.create(engine)
        self.llm, self.papers, self.n = CapturingLLMClient(list(replies)), PaperStore(engine), 0
        app = FastAPI()
        app.include_router(api.create_flow_router(self.store, self.papers, LibraryContext("lib"), LocalPrincipal(), self.llm, check, against, find))
        self.http = TestClient(app)
        self.wid = self.post("/flow/papers", text="10.2196/jmir.4273").json()["workspace_id"]

    def post(self, path, **body):
        self.n += 1
        return self.http.post(path, json={"command_id": f"c{self.n}", **body})

    def say(self, text, **body):
        return self.post(f"/flow/workspaces/{self.wid}/say", text=text, **{"first_visible": 0, "last_visible": 5, "reading": 2, **body})

    def thing(self):
        return self.http.get(f"/flow/workspaces/{self.wid}").json()


@pytest.mark.parametrize("text,action", [
    ("能用的只有 28 人，86.5% 说得太满", "note"), ("总待在一两个地方的人，抑郁症状更重。", "note"), ("手上的数据不够", "note"),
    ("改成这样也说不通", "note"), ("为了省电才五分钟采一次", "note"), ("normalized entropy", "note"),
    ("normalized entropy 是什么", "question"), ("他们怎么算的？", "question"), ("what is LOSO", "question"), ("这个相关算强吗", "question"),
    ("撤回", "undo"), ("退一步。", "undo"), ("改成：样本太小", "revise"), ("改成: 样本太小", "revise"), ("你怎么看？", "view"), ("有人反对吗", "oppose"),
    ("哪部分有人做过？", "polish"), ("先放着", "pause"), ("先放着不管也行", "note"), ("再问我一个", "ask_me"), ("回到原文", "read"), ("仔细查", "not_built"),
    ("手机数据能看出抑郁吗，找几篇", "find"), ("有没有关于睡眠的论文？", "find"), ("再来几篇", "more"),
    ("找不到好的论文", "note"), ("我找了几篇论文都这么说", "note"), ("找准了就是好文章", "note"), ("有人找过这方面的论文吗", "question"),
])
def test_what_a_line_means(text, action):
    assert flow.classify(text)[0] == action


def test_user_words_are_kept_verbatim_and_hang_on_the_sentence_they_mention(monkeypatch):
    desk = Desk(monkeypatch)
    typed = "  能用的只有 28 人，86.5% 说得太满 "
    said = desk.say(typed).json()
    note = said["thread"]["notes"][0]
    assert (said["did"], note["text"], note["guessed"]) == ("note", typed, True)
    assert note["anchor"]["quote"] == "Of these participants, 28 had sufficient sensor data to conduct analysis."
    assert desk.thing()["thread"]["notes"] == [note]  # a fresh read gives the same state
    last = desk.http.get("/flow/home").json()["things"][0]
    assert (last["note"]["text"], last["paper"]["cite"], last["workspace_id"]) == (typed, "Saeb 等 2015", desk.wid)
    assert desk.llm.calls == []


def test_selected_text_wins_over_guessing_and_a_guess_can_be_moved(monkeypatch):
    desk = Desk(monkeypatch)
    note = desk.say("86.5% 说得太满", selection={"block": 2, "start": 0, "end": 35}).json()["thread"]["notes"][0]
    assert (note["anchor"]["quote"], note["guessed"]) == ("A total of 40 adults were recruited", False)
    moved = desk.post(f"/flow/workspaces/{desk.wid}/move", note_id=note["id"], place={"block": 4, "start": 0, "end": 5}).json()["thread"]["notes"]
    assert [(n["text"], n["anchor"]["quote"]) for n in moved] == [("86.5% 说得太满", "Using")]
    assert desk.say("x", selection={"block": 2, "start": 0, "end": 9999}).status_code == 422


def test_rewording_keeps_the_old_sentence_and_undo_brings_it_back(monkeypatch):
    desk = Desk(monkeypatch)
    desk.say("第一句")
    note = desk.say("改成：第二句").json()["thread"]["notes"][0]
    assert (note["text"], note["history"]) == ("第二句", [{"text": "第一句", "seen": []}])
    back = desk.say("撤回").json()["thread"]["notes"][0]
    assert (back["text"], back["history"]) == ("第一句", [])
    gone = desk.say("退一步").json()
    assert gone["thread"]["notes"] == [] and desk.say("撤回").status_code == 422
    assert desk.say("改成：没有旧句").status_code == 422
    first = next(e.id for e in desk.store.read_events(desk.store.get_active_universe("lib")) if e.event_type == "flow_note_written")
    assert [n["text"] for n in desk.post(f"/flow/workspaces/{desk.wid}/undo", step_id=first, undone=False).json()["thread"]["notes"]] == ["第一句"]


def test_definition_is_the_papers_own_sentence_and_uses_are_counted_by_code(monkeypatch):
    desk = Desk(monkeypatch, [answer()])
    a = desk.say("normalized entropy 是什么").json()["thread"]["answers"][0]
    blocks = desk.thing()["paper"]["blocks"]
    q = a["quote"]
    assert a["quote_status"] == "found" and blocks[q["block"]]["text"][q["start"]:q["end"]] == q["quote"] == DEFINITION
    assert a["term"] == "normalized entropy"
    assert [blocks[i]["text"][s:e].lower() for i, s, e in a["uses"]] == ["normalized entropy"] * 4  # results, heading, definition, table cell


@pytest.mark.parametrize("quote", [
    "Normalized entropy is the Shannon entropy scaled to the unit interval",  # not in the paper
    "A total of 40 adults were recruited",  # in the paper, but not about this word
])
def test_a_quote_that_is_not_the_definition_is_never_shown_as_one(monkeypatch, quote):
    a = Desk(monkeypatch, [answer(quote=quote, usage_quote="made up sentence that is not there")]).say("normalized entropy 是什么").json()["thread"]["answers"][0]
    assert (a["quote"], a["quote_status"], a["usage"], a["usage_quote"]) == (None, "unverified", "", None)
    assert Desk(monkeypatch, [answer(quote="")]).say("normalized entropy 是什么").json()["thread"]["answers"][0]["quote_status"] == "absent"


def test_cuis_view_and_empty_lines_record_nothing(monkeypatch):
    view = {"view": "只剩 28 人，结论撑不住", "quote": "Of these participants, 28 had sufficient sensor data"}
    desk = Desk(monkeypatch, [json.dumps(view), json.dumps({**view, "view": "只剩 70% 的人"})])
    events = lambda: len(desk.store.read_events(desk.store.get_active_universe("lib")))
    before = events()
    got = desk.http.post(f"/flow/workspaces/{desk.wid}/view", json={"block": 2})
    assert got.json()["view"] == view["view"] and got.json()["quote"]["block"] == 2
    assert desk.http.post(f"/flow/workspaces/{desk.wid}/view", json={"block": 2}).status_code == 502  # a number the paper does not contain
    assert desk.say("你怎么看").json()["did"] == "view"
    assert desk.say("").status_code == 422 and desk.say("   ").status_code == 422
    assert events() == before


def test_switching_a_misread_line_keeps_the_text_and_a_failed_answer_keeps_the_note(monkeypatch):
    desk = Desk(monkeypatch, ["not json", "not json", "not json", answer()])
    said = desk.say("normalized entropy").json()
    switch = {"as": "question", "instead_of": said["step_id"]}
    assert desk.say("normalized entropy", **switch).status_code == 502
    assert len(desk.thing()["thread"]["notes"]) == 1
    t = desk.say("normalized entropy", **switch).json()["thread"]
    assert t["notes"] == [] and t["answers"][0]["question"] == "normalized entropy"


def test_retrying_the_same_command_records_once(monkeypatch):
    desk = Desk(monkeypatch)
    body = {"command_id": "same", "text": "只记一次", "reading": 2}
    first, again = (desk.http.post(f"/flow/workspaces/{desk.wid}/say", json=body).json() for _ in range(2))
    assert first == again and len(again["thread"]["notes"]) == 1


@pytest.mark.parametrize("text,found", [
    ("https://doi.org/10.2196/jmir.4273", ("doi", "10.2196/jmir.4273")), ("10.2196/JMIR.4273。", ("doi", "10.2196/jmir.4273")),
    ("https://journals.plos.org/plosone/article?id=10.1371%2Fjournal.pone.0266516&x=1", ("doi", "10.1371/journal.pone.0266516")),
    ("https://pubmed.ncbi.nlm.nih.gov/26180009/", ("pmid", "26180009")), ("https://pmc.ncbi.nlm.nih.gov/articles/PMC4526997/", ("pmcid", "PMC4526997")),
    ("https://arxiv.org/pdf/1706.03762v7", ("arxiv", "1706.03762")), ("http://localhost:5432/secret", None), ("file:///etc/passwd", None), ("手机数据能看出抑郁吗", None),
])
def test_only_paper_identifiers_are_accepted(text, found):
    assert flow_papers.parse_identifier(text) == found


def found(text, title="Phone sensors and depression"):
    card = {"title": title, "authors": ["Sohrab Saeb", "Mi Zhang"], "year": 2015, "doi": "10.2196/JMIR.4273", "url": "https://x", "identified": True, "seen": "part", "relation": "done_same", "quote": "we achieved an accuracy of 86.5%", "diff": ""}
    return {"topic": "手机定位看抑郁", "spans": [{"text": text, "status": "done", "papers": [card]}], "all_spans_done": True, "failures": [],
            "whole": [{k: v for k, v in card.items() if k not in ("relation", "quote", "diff")} | {"by_span": [{"relation": "done_opposite", "quote": "q"}]}]}


def test_a_check_belongs_to_one_wording_and_comes_back_with_it(monkeypatch):
    asked = []
    desk = Desk(monkeypatch, check=lambda text, title, quote, force: asked.append((text, title, quote, force)) or found(text))
    check = lambda nid, **kw: desk.http.post(f"/flow/workspaces/{desk.wid}/check", json={"note_id": nid, **kw})
    note = desk.say(" 86.5% 太满 ").json()["thread"]["notes"][0]
    assert note["check"] is None
    got = check(note["id"]).json()["thread"]["notes"][0]["check"]
    assert asked == [("86.5% 太满", META["title"], "Using the normalized entropy feature we achieved an accuracy of 86.5%.", False)]
    card = got["spans"][0]["papers"][0]
    assert (card["cite"], card["this_paper"], got["whole"][0]["opposite"]) == ("Saeb 等 2015", True, True)
    assert check(note["id"]).json()["thread"]["notes"][0]["check"] == got and len(asked) == 1  # kept, not run again
    assert desk.say("改成：换了一句").json()["thread"]["notes"][0]["check"] is None
    assert desk.say("撤回").json()["thread"]["notes"][0]["check"] == got
    assert check(note["id"], again=True).status_code == 200 and asked[-1][3] is True
    assert desk.say("撤回").json()["thread"]["notes"] == [] and check(note["id"]).status_code == 404


def test_a_check_that_breaks_is_not_kept_and_can_be_run_again(monkeypatch):
    replies = [RuntimeError("down"), found("一句")]
    def check(*_):
        r = replies.pop(0)
        if isinstance(r, Exception): raise r
        return r
    desk = Desk(monkeypatch, check=check)
    nid = desk.say("一句").json()["thread"]["notes"][0]["id"]
    ask = lambda: desk.http.post(f"/flow/workspaces/{desk.wid}/check", json={"note_id": nid})
    assert ask().status_code == 502 and desk.thing()["thread"]["notes"][0]["check"] is None
    assert ask().json()["thread"]["notes"][0]["check"]["spans"][0]["status"] == "done"
    assert Desk(monkeypatch).http.post(f"/flow/workspaces/{desk.wid}/check", json={"note_id": nid}).status_code == 404


def test_home_leads_with_the_last_days_red_halves_and_where_they_are(monkeypatch):
    def check(text, *_):
        got = found(text)
        if "换人" in text:
            got["spans"] = [got["spans"][0] | {"text": "人太少，"}, {"text": "换人就不准", "status": "not_found_quick", "papers": []}]
        return got
    desk = Desk(monkeypatch, check=check)
    ask = lambda nid: desk.http.post(f"/flow/workspaces/{desk.wid}/check", json={"note_id": nid})
    for text, block in (("人太少，换人就不准", 3), ("86.5% 太满", 2)):
        ask(desk.say(text, reading=block, first_visible=block, last_visible=block).json()["item_id"])
    red = desk.http.get("/flow/home").json()["red"]
    assert [(r["text"], r["halves"], r["ref"], r["cite"]) for r in red] == [("人太少，换人就不准", ["换人就不准"], desk.thing()["paper"]["ref"], "Saeb 等 2015")]
    assert red[0]["block"] == desk.thing()["thread"]["notes"][0]["anchor"]["block"]


QUOTE = "we achieved an accuracy of 86.5%"  # the quote in found()


def polishing(monkeypatch, *replies, **kw):
    """A desk with one checked note on the polishing screen."""
    desk = Desk(monkeypatch, [json.dumps(r, ensure_ascii=False) for r in replies], check=lambda text, *_: found(text), **kw)
    nid = desk.say("86.5% 太满").json()["item_id"]
    path = f"/flow/workspaces/{desk.wid}"
    desk.http.post(f"{path}/check", json={"note_id": nid})
    desk.note = lambda: desk.thing()["thread"]["notes"][0]
    desk.ask = lambda **kw: desk.post(f"{path}/probe", note_id=nid, quotes=[QUOTE], **kw)
    desk.talk = lambda text, **kw: desk.say(text, polishing=nid, quotes=[QUOTE], **kw)
    desk.oppose = lambda: desk.http.post(f"{path}/oppose", json={"note_id": nid})
    return desk


def asks(text, fact="Saeb 等 2015 的准确率是 86.5%"):
    return {"gap": "", "which": 1, "fact": fact, "ask": text}


def test_an_answer_is_kept_verbatim_and_is_not_a_note(monkeypatch):
    desk = polishing(monkeypatch, asks("你说的太满，是跟什么比？"), asks("那换成随便猜，你觉得能对多少？"))
    pid = desk.ask().json()["item_id"]
    assert desk.ask().json()["item_id"] == pid  # still waiting: not asked twice
    typed = "  跟随便猜比吧？ "
    said = desk.talk(typed, probe_id=pid).json()
    assert said["did"] == "reply" and len(said["thread"]["notes"]) == 1
    assert desk.note()["probes"][0]["answer"] == typed and desk.note()["check"]
    assert desk.http.get("/flow/home").json()["things"][0]["note"]["text"] == "86.5% 太满"
    assert desk.ask().json()["item_id"] != pid and typed.strip() in desk.llm.last_user  # the next one knows the answer
    assert desk.say("撤回").json()["thread"]["notes"][0]["probes"][0]["answer"] is None


@pytest.mark.parametrize("bad", [
    asks("你说的太满，是跟 70% 比吗？"), asks("你说的太满，是跟什么比？", "Saeb 等 2015 的准确率是 91%"), asks("你应该写清楚跟什么比？"), asks("太满，是跟什么比？对谁说？"), asks("你说的太满，是跟什么比？", "有人的准确率是 86.5%"),
])
def test_a_question_that_breaks_the_rules_is_dropped(monkeypatch, bad):
    desk = polishing(monkeypatch, bad, bad)
    assert desk.ask().json()["item_id"] is None and desk.note()["probes"] == []


def test_only_stored_quotes_are_asked_about(monkeypatch):
    desk = polishing(monkeypatch)
    assert desk.post(f"/flow/workspaces/{desk.wid}/probe", note_id=desk.note()["id"], quotes=["别处来的一句"]).status_code == 422


def test_set_aside_stays_until_the_user_asks(monkeypatch):
    desk = polishing(monkeypatch, asks("你说的太满，是跟什么比？"), asks("那你怎么定满不满？"))
    desk.ask()
    assert desk.talk("先放着").json()["did"] == "pause" and desk.note()["paused"]
    calls = len(desk.llm.calls)
    assert desk.ask().json()["item_id"] is None and len(desk.llm.calls) == calls
    desk.talk("改成：换了一句"); assert desk.note()["paused"]  # for the note, not for one wording
    desk.say("撤回")
    assert desk.ask(again=True).json()["item_id"] and not desk.note()["paused"]


def test_a_revision_keeps_what_was_on_screen_and_undo_restores_the_old_check(monkeypatch):
    desk = polishing(monkeypatch)
    old = desk.note()["check"]
    desk.talk("改成：样本小，准确率可能虚高")
    event = [e for e in desk.store.read_events(desk.store.get_active_universe("lib")) if e.event_type == "flow_note_written"][-1]
    assert [q["quote"] for q in event.payload["because"]] == [QUOTE]
    note = desk.note()
    assert (note["check"], note["before"]["check"], note["history"]) == (None, old, [{"text": "86.5% 太满", "seen": ["Saeb 等 2015"]}])
    desk.post(f"/flow/workspaces/{desk.wid}/undo", step_id=note["reworded_step"])
    assert (desk.note()["text"], desk.note()["check"], desk.note()["history"]) == ("86.5% 太满", old, [])


def test_looking_for_the_opposite_is_kept_per_wording_and_a_failure_is_not_none(monkeypatch):
    replies = [RuntimeError("down"), {"contrary": "86.5% 不算满", "papers": [], "failures": []}]
    def against(*_):
        r = replies.pop(0)
        if isinstance(r, Exception): raise r
        return r
    desk = polishing(monkeypatch, against=against)
    assert desk.oppose().status_code == 502 and desk.note()["against"] is None
    assert desk.oppose().json()["thread"]["notes"][0]["against"]["contrary"] == "86.5% 不算满"
    assert desk.oppose().status_code == 200 and desk.note()["against"]["papers"] == []  # kept, not run again
    desk.talk("改成：换了一句"); assert desk.note()["against"] is None and desk.note()["before"]["against"]
    desk.say("撤回"); assert desk.note()["against"]


def test_bad_links_and_uploads_are_refused_with_a_reason(monkeypatch):
    desk = Desk(monkeypatch)
    assert "认不出来" in desk.post("/flow/papers", text="https://example.com/paper").json()["detail"]
    up = lambda data: desk.http.post("/flow/papers/pdf?command_id=u&name=a.pdf", content=data, headers={"content-type": "application/pdf"})
    assert (up(b"<html>not a pdf</html>").status_code, up(b"%PDF-1.4 broken").status_code) == (422, 422)
    monkeypatch.setattr(api, "MAX_PDF", 10)
    assert up(b"%PDF-" + b"0" * 100).status_code == 413


TITLE = "Phone sensors and depression"
BODY = " ".join(f"Sentence {i} of the article body about phones and mood." for i in range(120))


def page(title=TITLE, body=BODY, refs="Smith J. A cited paper. 2001."):
    return (f'<html><head><meta name="citation_title" content="{title}"></head><body><nav><p>Journal home</p></nav><h1>{title}</h1>'
            f'<section class="article-body"><h2>Abstract</h2><p>Short abstract.</p><h2>Methods</h2><p>{body}</p><table><tr><th>N</th><td>28</td></tr></table>'
            f'<h2>References</h2><p>{refs}</p></section><footer><p>Cookies</p></footer></body></html>')


def test_a_web_page_gives_only_this_papers_own_body():
    got = flow_papers.article_blocks(page(), TITLE, "Short abstract.")
    assert [b["kind"] for b in got] == ["h", "p", "h", "p", "table"] and got[3]["text"] == BODY and got[4]["text"] == "N\t28"
    assert flow_papers.article_blocks(page(title="A different paper on sleep"), TITLE, "") is None  # never another paper's text
    assert flow_papers.article_blocks(page(body="Only a little."), TITLE, "") is None  # an abstract page is not the full text


def test_the_text_is_looked_for_in_order_and_every_refusal_is_kept():
    import httpx
    calls = []

    def site(r):
        calls.append(r.url.host)
        if r.url.host == "eutils.ncbi.nlm.nih.gov":
            return httpx.Response(200, text="<article><front><abstract><p>a</p></abstract></front></article>")
        if r.url.host == "www.ebi.ac.uk":
            raise httpx.ReadTimeout("slow")
        if r.url.host == "pmc.ncbi.nlm.nih.gov":
            return httpx.Response(200, text=page())
        return httpx.Response(403)
    meta = {"title": TITLE, "abstract": "Short abstract.", "pmcid": "PMC1", "pdf_urls": ["https://publisher.example/a.pdf"], "doi": "10.1000/x"}
    blocks, missing, scope = flow_papers.fetch_blocks(httpx.Client(transport=httpx.MockTransport(site)), meta)
    assert (scope, missing, blocks[3]["text"]) == ("full", None, BODY) and calls.count("www.ebi.ac.uk") == 2  # a timeout is tried once more
    off = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403)))
    pieces = [{"url": "https://other.example/10.1000/x#2", "title": "", "content": BODY[len(BODY) // 2:]}, {"url": "https://other.example/10.1000/x#1", "title": "", "content": BODY[:len(BODY) // 2]},
              {"url": "https://index.example/list", "title": "Phones and sleep", "content": BODY * 2}]  # a longer page about another paper
    blocks, missing, scope = flow_papers.fetch_blocks(off, meta, search=lambda q: pieces)
    assert scope == "part" and " ".join(b["text"] for b in blocks) == BODY and missing.startswith(flow_papers.PART) and "PMC 没取成：对方返回 403" in missing
    blocks, missing, scope = flow_papers.fetch_blocks(off, meta, search=lambda q: pieces[2:])
    assert (scope, blocks[1]["text"]) == ("abstract", "Short abstract.") and "网页搜索里也没有这篇的正文" in missing and "pmc.ncbi.nlm.nih.gov 的网页打不开：对方返回 403" in missing


def test_source_failure_is_not_reported_as_no_such_paper():
    import httpx
    down = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(flow_papers.PaperError, match="没查成.*503.*不等于没有"):
        flow_papers.lookup(down, "doi", "10.1/x")


def test_full_text_replacing_an_abstract_keeps_notes_on_their_sentence(monkeypatch):
    full = flow_papers.xml_blocks(XML)[0]
    desk = Desk(monkeypatch)
    monkeypatch.setattr(api, "lookup", lambda http, kind, value: {**META, "doi": "10.1000/other"})
    monkeypatch.setattr(api, "fetch_blocks", lambda http, meta, search: ([full[2]], "没有找到公开的 PDF", "abstract"))
    desk.wid = desk.post("/flow/papers", text="10.1000/other").json()["workspace_id"]
    assert desk.thing()["paper"]["scope"] == "abstract"
    desk.say("只剩 28 人", last_visible=0, reading=0)
    monkeypatch.setattr(api, "fetch_blocks", lambda http, meta, search: (full, None, "full"))
    assert desk.post("/flow/papers", text="10.1000/other").json()["workspace_id"] == desk.wid
    thing = desk.thing()
    note = thing["thread"]["notes"][0]
    assert (thing["paper"]["scope"], note["anchor"]["block"], note["lost"]) == ("full", 2, False)
    assert thing["paper"]["blocks"][2]["text"][note["anchor"]["start"]:note["anchor"]["end"]] == note["anchor"]["quote"]


def test_a_sentence_just_off_screen_is_still_found():
    blocks = [{"kind": "p", "text": "Filler text."} for _ in range(30)]
    blocks[5]["text"] = "Only 28 people had data."
    assert flow.guess(blocks, "才 28 人", 0, 2, 1)[0] == 5
    assert flow.guess(blocks, "才 28 人", 20, 22, 21) == (21, 0, 0)  # too far to be what the user meant


def test_table_numbers_stay_under_their_own_heading():
    xml = """<article><body><table-wrap><table>
      <tr><td rowspan="2">Features</td><td colspan="2">Classification</td><td>Score</td></tr>
      <tr><td>accuracy</td><td>sensitivity</td><td>error</td></tr>
      <tr><td>Entropy</td><td>69.7</td><td>66.8</td><td>0.2</td></tr></table></table-wrap></body></article>"""
    blocks, _ = flow_papers.xml_blocks(xml)
    assert [r.split("\t") for r in blocks[-1]["text"].split("\n")] == [
        ["Features", "Classification", "", "Score"], ["", "accuracy", "sensitivity", "error"], ["Entropy", "69.7", "66.8", "0.2"]]


def test_pdf_abstract_is_separated_from_the_author_lines():
    page = "A Title About Phones\nAnn Author, Some University, Some City, Some Country, and more\nAbstract\n" + "Mobile sensing data can passively assess symptoms of people.\n" * 4
    blocks = flow_papers.text_blocks([page])
    at = next(i for i, b in enumerate(blocks) if b == {"kind": "h", "text": "Abstract"})
    assert "Ann Author" in blocks[at - 1]["text"] and blocks[at + 1]["text"].startswith("Mobile sensing")


def test_pdf_line_break_hyphens_keep_real_compounds():
    page = "We report leave-one-\nsubject-out results for general-\nizable models with cross-\nvalidation here. The cross-validation was nested.\n"
    assert flow_papers.text_blocks([page * 3])[0]["text"].startswith(
        "We report leave-one-subject-out results for generalizable models with cross-validation here.")


# ---------- one thing, several papers; finding papers; other things ----------

def other_paper(monkeypatch, doi="10.1000/other", title="Sleep regularity and mood in shift workers"):
    monkeypatch.setattr(api, "lookup", lambda http, kind, value: {**META, "doi": doi, "title": title})


def look(desk, wid, ref=None):
    return desk.http.get(f"/flow/workspaces/{wid}", params={} if ref is None else {"paper": ref}).json()


def test_a_thing_from_before_still_opens_and_takes_a_second_paper(monkeypatch):
    """Events written when one thing was one paper have neither ``key`` nor ``said_in``, and no migration adds them."""
    desk = Desk(monkeypatch)
    desk.say("只有 28 人")
    stored = desk.store.read_events(desk.store.get_active_universe("lib"))
    for e in stored:
        for new in ("key", "said_in"):
            e.payload.pop(new, None)
    monkeypatch.setattr(desk.store, "read_events", (lambda real: lambda uid: [*stored, *real(uid)[len(stored):]])(desk.store.read_events))
    assert desk.thing()["papers"][0]["ref"] == "first" and desk.thing()["thread"]["notes"][0]["text"] == "只有 28 人"
    desk.post("/flow/papers", text="10.2196/jmir.4273", workspace_id=desk.wid)  # the same paper again is not a second one
    assert len(desk.thing()["papers"]) == 1 and len(desk.thing()["thread"]["notes"]) == 1
    other_paper(monkeypatch)
    ref = desk.post("/flow/papers", text="10.1000/other", workspace_id=desk.wid).json()["paper"]
    assert [p["ref"] for p in desk.thing()["papers"]] == ["first", ref]
    assert look(desk, desk.wid, "first")["thread"]["notes"][0]["text"] == "只有 28 人"


def test_notes_stay_with_their_own_paper(monkeypatch):
    desk = Desk(monkeypatch)
    first = desk.thing()["paper"]["ref"]
    other_paper(monkeypatch)  # the same text, under another paper: what tells them apart must not be the text alone
    monkeypatch.setattr(api, "fetch_blocks", lambda http, meta, search: ([{"kind": "p", "text": "Shift workers slept less, 28 nights in a row."}], None, "full"))
    second = desk.post("/flow/papers", text="10.1000/other", workspace_id=desk.wid).json()["paper"]
    say = lambda ref, text: desk.http.post(f"/flow/workspaces/{desk.wid}/say?paper={ref}", json={"command_id": text, "text": text, "last_visible": 5}).json()
    say(first, "写在第一篇"); say(second, "写在第二篇")
    texts = lambda ref: [n["text"] for n in look(desk, desk.wid, ref)["thread"]["notes"]]
    assert (texts(first), texts(second), texts("")) == (["写在第一篇"], ["写在第二篇"], [])
    assert say(first, "撤回")["thread"]["notes"] == [] and texts(second) == ["写在第二篇"]  # never one out of sight
    assert look(desk, desk.wid, "doi:nope") == {"detail": "这件事里没有这篇论文，可能是链接不对。"}


def card_for(n, **over):
    return {"key": f"doi:10.1000/{n}", "title": f"A paper about phones and mood number {n}", "authors": ["Ann Lee"], "year": 2020, "venue": "J", "doi": f"10.1000/{n}", "pmid": None,
            "did": "做了一件事", "quote": "We did one thing with phones", "seen": "abstract", "full": "unknown", "note_id": None, "note_text": None, **over}


def finding(monkeypatch, *replies):
    """A desk where a topic was typed at home; ``replies`` = what each look gives, or an exception."""
    calls, replies = [], list(replies)
    def find(topic, notes, skip, tried):
        calls.append({"topic": topic, "notes": notes, "skip": {s["key"] for s in skip}, "tried": tried})
        r = replies.pop(0)
        if isinstance(r, Exception): raise r
        return r
    desk = Desk(monkeypatch, find=find)
    desk.calls = calls
    desk.wid = desk.post("/flow/papers", text="手机数据能看出抑郁吗，找几篇").json()["workspace_id"]
    desk.search = lambda: look(desk, desk.wid, "")["searches"][-1]
    desk.find = lambda **kw: desk.http.post(f"/flow/workspaces/{desk.wid}/find", json={"search_id": desk.search()["id"], **kw})
    return desk


def test_three_at_a_time_never_one_already_here_and_all_there_after_a_reload(monkeypatch):
    desk = finding(monkeypatch, {"queries": ["q1"], "papers": [card_for(n) for n in range(5)], "failures": []}, {"queries": ["q2"], "papers": [card_for(9)], "failures": []})
    assert look(desk, desk.wid)["paper"] is None and desk.search()["pending"]
    desk.find()
    names = lambda: [p["key"][-1] for p in desk.search()["papers"]]
    assert names() == ["0", "1", "2"] and desk.calls[0]["topic"] == "手机数据能看出抑郁吗"
    other_paper(monkeypatch, "10.1000/3", card_for(3)["title"])  # opened by its DOI before it was offered
    desk.post("/flow/papers", text="10.1000/3", workspace_id=desk.wid)
    assert desk.say("再来几篇").json()["did"] == "find"
    assert names() == ["0", "1", "2", "4"] and desk.search()["pending"]  # one was left over; two more have to be looked for
    desk.find()
    assert names() == ["0", "1", "2", "4", "9"] and desk.search()["short"] and not desk.search()["pending"]
    assert desk.calls[1]["tried"] == ["q1"] and {f"doi:10.1000/{n}" for n in range(5)} <= desk.calls[1]["skip"]
    desk.find(); assert len(desk.calls) == 2  # nothing pending: not run again


def test_a_failed_search_is_not_shown_as_none_and_can_be_run_again(monkeypatch):
    down = {"queries": ["q"], "papers": [], "failures": [{"stage": "search", "query": "q", "reason": "ReadTimeout"}]}
    desk = finding(monkeypatch, RuntimeError("down"), down, {"queries": ["q"], "papers": [card_for(1)], "failures": []})
    assert desk.find().status_code == 502 and desk.search()["pending"]  # still to be done
    desk.find()
    assert (desk.search()["papers"], desk.search()["failures"][0]["reason"]) == ([], "ReadTimeout")
    assert desk.http.get("/flow/home").json()["things"][0]["failed"]
    desk.find(again=True)
    assert len(desk.search()["papers"]) == 1 and desk.search()["failures"] == []


def two_things(monkeypatch, **kw):
    """The paper of ``Desk`` in front; another thing about sleep."""
    desk = Desk(monkeypatch, find=lambda *_: {}, **kw)
    desk.sleep = desk.post("/flow/papers", text="新开一件：睡眠不足会让人吃得更多吗").json()["workspace_id"]
    desk.there = lambda: [n["text"] for n in look(desk, desk.sleep, "")["thread"]["notes"]]
    return desk


def test_a_line_for_another_thing_goes_there_and_comes_back_whole(monkeypatch):
    asked = []
    desk = two_things(monkeypatch, check=lambda text, *_: asked.append(text) or found(text))
    line = " 睡眠那边，换一批人会不会也变 "
    said = desk.say(line).json()
    assert (said["did"], said["other"]["workspace_id"], said["other"]["name"], said["thread"]["notes"]) == ("elsewhere", desk.sleep, "睡眠", [])
    assert desk.there() == [line]
    assert desk.http.get("/flow/home").json()["things"][0]["workspace_id"] == desk.wid  # the user is still here
    back = desk.say("撤回").json()
    assert back["back"] == line and desk.there() == []
    desk.post(f"/flow/workspaces/{desk.wid}/undo", step_id=said["step_id"], undone=False); assert desk.there() == [line]
    desk.http.post(f"/flow/workspaces/{desk.sleep}/check?paper=", json={"note_id": said["other"]["note_id"]})
    assert asked == ["换一批人会不会也变"]  # the name is not part of the claim, but the pieces still add up to the line
    assert [s["text"] for s in look(desk, desk.sleep, "")["thread"]["notes"][0]["check"]["spans"]] == [line.strip()]
    here = desk.say(line, **{"as": "note", "instead_of": said["step_id"]}).json()  # 「记在这里」
    assert [n["text"] for n in here["thread"]["notes"]] == [line] and desk.there() == []


@pytest.mark.parametrize("near_miss", [
    "睡眠不好的人也会这样", "他们睡眠那边写得不清楚", "睡眠那边换一批人会不会也变", "吃得多那边，换一批人会不会也变", "抑郁那边，换一批人会不会也变",
    "学校那边，数据要不到", "我觉得睡眠那边，样本太小", "那边，换一批人会不会也变", "第二个实验那边，人太少",
])
def test_a_near_miss_stays_here(monkeypatch, near_miss):
    desk = two_things(monkeypatch)
    assert desk.say(near_miss).json()["did"] == "note" and desk.there() == []


def test_a_name_two_things_share_moves_nothing(monkeypatch):
    desk = two_things(monkeypatch)
    desk.post("/flow/papers", text="新开一件：睡眠和成绩")
    assert desk.say("睡眠那边，换一批人会不会也变").json()["did"] == "note" and desk.there() == []


# ---------- step 5: the user's sentences together ----------

def board(desk, path="", **body):
    r = desk.http.get(f"/flow/workspaces/{desk.wid}/board") if not path else desk.http.post(f"/flow/workspaces/{desk.wid}/board/{path}", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def three_lines(monkeypatch, *replies):
    desk = Desk(monkeypatch, [json.dumps(r) for r in replies])
    for text in ("能用的只有 28 人", "换到大样本就不准了", "这篇写得真啰嗦"):
        desk.say(text)
    desk.ids = [s["id"] for s in board(desk)["sentences"]]
    return desk


def test_the_words_on_a_line_are_the_users_and_outlive_a_rewording(monkeypatch):
    desk = three_lines(monkeypatch)
    a, b, _ = desk.ids
    assert desk.say("连起来看看").json()["did"] == "weave"
    words = " 人太少，准确率才虚高？ "  # reads like a question, is still the line's words
    assert desk.say(words, screen="link", pair=[a, b]).json()["did"] == "link"
    assert [(x["text"], x["a_was"], x["b_was"]) for x in board(desk)["links"]] == [(words, None, None)]
    desk.post(f"/flow/workspaces/{desk.wid}/say?paper=", text="改成：28 人不够", screen="link", polishing=a)  # whatever paper is behind the screen
    now = board(desk)
    assert (now["links"][0]["text"], now["links"][0]["a_was"], now["links"][0]["b_was"]) == (words, "能用的只有 28 人", None)
    assert [s["text"] for s in now["sentences"]] == ["28 人不够", "换到大样本就不准了", "这篇写得真啰嗦"]  # first-written order
    first_b = [e.id for e in desk.store.read_events(desk.store.get_active_universe("lib")) if e.event_type == "flow_note_written" and e.payload["note_id"] == b][0]
    for undone, left in ((True, []), (False, [words])):  # the note goes and comes back, and its line with it
        assert desk.post(f"/flow/workspaces/{desk.wid}/undo", step_id=first_b, undone=undone).status_code == 200
        assert [x["text"] for x in board(desk)["links"]] == left
    assert desk.say("x", screen="link", pair=[a, "nobody"]).status_code == 404


def test_a_dismissed_pair_is_never_guessed_again(monkeypatch):
    both = {"pairs": [{"a": 1, "b": 2}, {"a": 2, "b": 1}, {"a": 1, "b": 1}, {"a": 1, "b": 9}, {"a": True, "b": 3}, "x"]}
    desk = three_lines(monkeypatch, both, both)
    a, b, c = desk.ids
    assert board(desk)["guess_due"]
    assert board(desk, "look", what="pairs")["guesses"] == [{"a": a, "b": b}]  # made-up and doubled numbers are ignored
    assert not board(desk)["guess_due"] and len(desk.llm.calls) == 1
    assert board(desk, "dismiss", command_id="d1", a=b, b=a)["guesses"] == []
    desk.say("改成：28 人太少", screen="link", polishing=a)  # something new to look at, and the model says the same
    assert board(desk, "look", what="pairs")["guesses"] == [] == board(desk)["guesses"]
    assert len(desk.llm.calls) == 2
    desk.say("退一步", screen="link"); desk.say("退一步", screen="link")  # the rewording, then the dismissal: the user's own change of mind
    assert board(desk)["guesses"] == [{"a": a, "b": b}]


def test_a_failed_look_is_not_shown_as_nothing(monkeypatch):
    desk = three_lines(monkeypatch, {"wrong": 1})
    assert desk.http.post(f"/flow/workspaces/{desk.wid}/board/look", json={"what": "pairs"}).status_code == 502
    assert board(desk)["guess_due"]


def every_id_once(now):
    inside = [i for ids in now["rows"].values() for i in ids] + now["left"]
    return sorted(inside) == sorted(s["id"] for s in now["sentences"])


def test_the_outline_holds_every_sentence_once_and_nothing_else(monkeypatch):
    made_up = {"items": [{"n": 2, "row": "背景"}, {"n": 1, "row": "问题"}, {"n": 1, "row": "背景"}, {"n": 7, "row": "我要做的", "text": "我来编一句"}, {"n": 3, "row": "第五行"}]}
    desk = three_lines(monkeypatch, made_up)
    a, b, c = desk.ids
    assert desk.say("排成开题提纲").json()["did"] == "outline"
    now = board(desk, "look", what="rows")
    assert now["rows"] == {"background": [b], "question": [a], "open": [], "plan": []} and now["left"] == [c]
    assert every_id_once(now) and "编" not in json.dumps(now, ensure_ascii=False)


def test_the_users_order_survives_a_new_sentence_and_a_second_sorting(monkeypatch):
    sort = lambda *rows: {"items": [{"n": n, "row": r} for n, r in rows]}
    desk = three_lines(monkeypatch, sort((1, "背景"), (2, "背景"), (3, "不放")), sort((5, "背景"), (1, "问题"), (2, "问题"), (3, "问题")))
    a, b, c = desk.ids
    board(desk, "look", what="rows")
    board(desk, "place", command_id="p1", note_id=b, row="background", before=a)
    board(desk, "place", command_id="p2", note_id=c, row="open", before=None)
    plan = desk.say("我想找两个学校的人再测一遍", screen="outline", row="plan").json()["item_id"]
    desk.say("别人也是小样本")
    new = board(desk)["left"][0]
    now = board(desk, "look", what="rows")
    assert now["rows"] == {"background": [b, a, new], "question": [], "open": [c], "plan": [plan]} and every_id_once(now)
    board(desk, "place", command_id="p3", note_id=a, row=None)  # taken out by the user: Cui does not put it back
    assert board(desk)["left"] == [a] and not board(desk)["sort_due"]
    desk.say("退一步", screen="outline")
    assert board(desk)["rows"]["background"] == [b, a, new]
    assert desk.http.post(f"/flow/workspaces/{desk.wid}/board/place", json={"command_id": "p4", "note_id": "nobody", "row": "open"}).status_code == 404


def test_at_home_a_line_for_one_thing_goes_there_instead_of_being_searched(monkeypatch):
    desk = two_things(monkeypatch)
    n = len(desk.http.get("/flow/home").json()["things"])
    line = "睡眠那边，换一批人会不会也变"
    r = desk.post("/flow/papers", text=line).json()
    assert (r["other"]["workspace_id"], r["paper"], desk.there()) == (desk.sleep, None, [line])
    assert len(desk.http.get("/flow/home").json()["things"]) == n
    desk.post(f"/flow/workspaces/{desk.sleep}/undo", step_id=r["step_id"], undone=True); assert desk.there() == []
    assert desk.post("/flow/papers", text="他们睡眠那边写得不清楚").json()["other"] is None  # a near miss is searched for, as before
    assert desk.post("/flow/papers", text=line, **{"as": "find"}).json()["other"] is None and desk.there() == []
