from types import SimpleNamespace

from cui.llm.client import OpenAIClient
from cui.quick_check import S_AGAINST, S_SPLIT, find_against, page_ids, quick_check

SENTENCE = "用手机定位预测抑郁，换一批人可能就不成立了"
SPANS = ["用手机定位预测抑郁，", "换一批人可能就不成立了"]
Q0 = "Location data predicted depressive symptom severity in students"
Q1 = "Accuracy dropped to chance in a second independent sample"


class LLM:
    def __init__(self, judge, spans=SPANS):
        self.judge, self.spans = judge, spans

    def complete_json(self, system, user, retries=2, extra_body=None, timeout=None):
        assert extra_body == {"thinking": {"type": "disabled"}}
        if system == S_SPLIT:
            return {"spans": self.spans, "meaning": ["m"] * len(self.spans)}
        found = [pid for pid in (f"p{i}" for i in range(1, 9)) if f"[{pid}]" in user]
        return {"items": [x for x in self.judge if x["pid"] in found]}


def page(n, title, text, host="pubmed.ncbi.nlm.nih.gov"):
    return {"title": title, "url": f"https://{host}/{n}", "content": f"Abstract {text}. " * 2, "summary": ""}


def item(pid, seg, quote, relation="done_same", missing=""):
    return {"pid": pid, "seg": seg, "relation": relation, "quote": quote, "missing": missing}


def run(llm, pages=(), search=None, resolve=lambda papers: None, base_url="https://api.deepseek.com/"):
    return quick_check(SENTENCE, "t", llm, api_key="k", base_url=base_url, search=search or (lambda q: [dict(p) for p in pages]), resolve=resolve)


def statuses(result):
    return [s["status"] for s in result["spans"]]


def test_split_that_changes_the_sentence_falls_back_to_one_span():
    assert [s["text"] for s in run(LLM([]))["spans"]] == SPANS
    assert [s["text"] for s in run(LLM([], spans=["用手机定位预测抑郁", "换一批人就不成立"]))["spans"]] == [SENTENCE]


def test_quote_not_in_the_text_is_dropped():
    pages = [page(1, "A", Q0)]
    assert statuses(run(LLM([item("p1", 0, Q0)]), pages)) == ["done", "not_found_quick"]
    assert statuses(run(LLM([item("p1", 0, Q0.replace("students", "adults"))]), pages)) == ["not_found_quick"] * 2


def test_a_failed_search_or_judgment_is_never_not_found():
    tried = []

    def flaky(q):
        tried.append(q)
        if q == "m":
            raise TimeoutError
        return [page(1, "A", Q0)]

    r = run(LLM([item("p1", 0, Q0)]), search=flaky)
    assert statuses(r) == ["done", "search_failed"] and r["failures"][0]["query"] == "m"
    assert tried.count("m") == 2

    class BadJudge(LLM):
        def complete_json(self, system, user, **k):
            return super().complete_json(system, user, **k) if system == S_SPLIT else {"oops": 1}
    r = run(BadJudge([]), [page(1, "A", Q0)])
    assert statuses(r) == ["search_failed"] * 2 and r["failures"][0]["stage"] == "judge"

    r = run(LLM([]), base_url="https://api.openai.com/v1")
    assert statuses(r) == ["search_failed"] and r["failures"]


def test_done_with_something_missing_is_only_near():
    r = run(LLM([item("p1", 0, Q0, missing="没有比较两种数据")]), [page(1, "A", Q0)])
    assert statuses(r)[0] == "near" and r["spans"][0]["papers"][0]["diff"] == "没有比较两种数据"


def test_pages_of_one_paper_merge_before_and_after_identification():
    title = "Location data and depression severity in a student sample"
    pages = [page(1, title, Q0), page("articles/PMC7654321", title, Q0 + " x", "pmc.ncbi.nlm.nih.gov"),
             page("profile/2", "Search results page", Q1, "www.researchgate.net"), page("search/author:X", "Search for: All records", Q1, "par.nsf.gov")]

    def resolve(papers):
        for p in papers:
            p.update(title=title, doi="10.1/x", identified=True)

    r = run(LLM([item("p1", 0, Q0), item("p2", 0, Q1), item("p2", 1, Q1), item("p3", 1, Q1)]), pages, resolve=resolve)
    assert [len(s["papers"]) for s in r["spans"]] == [1, 1]
    assert [w["title"] for w in r["whole"]] == [title]


def test_generic_page_titles_do_not_merge_different_papers():
    r = run(LLM([item("p1", 0, Q0), item("p2", 0, Q1)]), [page(1, "Proceedings of the ACM on Interactive Mobile Technologies", Q0), page(2, "Proceedings of the ACM on Interactive Mobile Technologies", Q1)])
    assert len(r["spans"][0]["papers"]) == 2


def test_every_half_done_is_not_the_whole_done():
    pages = [page(1, "A", Q0), page(2, "B", Q1)]
    r = run(LLM([item("p1", 0, Q0), item("p2", 1, Q1)]), pages)
    assert r["all_spans_done"] and r["whole"] == []
    both = [page(1, "A", f"{Q0}. {Q1}")]
    r = run(LLM([item("p1", 0, Q0), item("p1", 1, Q1, "done_opposite")]), both)
    assert [x["relation"] for x in r["whole"][0]["by_span"]] == ["done_same", "done_opposite"]
    assert statuses(r) == ["done", "done_opposite"]


def test_identifiers_come_out_of_urls():
    assert page_ids("https://www.medrxiv.org/content/10.1101/2021.07.19.21260786v1.full.pdf#4") == {"doi": "10.1101/2021.07.19.21260786"}
    assert page_ids("https://journals.plos.org/digitalhealth/article?id=10.1371%2Fjournal.pdig.0001621#2") == {"doi": "10.1371/journal.pdig.0001621"}
    assert page_ids("https://europepmc.org/article/MED/34234186#1") == {"pmid": "34234186"}
    assert page_ids("http://arxiv.las.ac.cn/abs/1912.06686v1#1") == {"arxiv": "1912.06686"}


def test_llm_client_sends_extra_options_only_when_asked():
    sent = []
    reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))])
    client = OpenAIClient(api_key="k", model="m")
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **k: sent.append(k) or reply)))
    client.complete_json("s", "u")
    client.complete_json("s", "u", timeout=5, extra_body={"a": 1})
    assert set(sent[0]) == {"model", "messages", "temperature", "response_format"}
    assert sent[1] == sent[0] | {"timeout": 5, "extra_body": {"a": 1}}


def test_a_line_that_is_not_a_judgment_is_skipped_unless_asked_for():
    from cui.quick_check import check_note

    class Reader:
        def complete_json(self, *a, **k): return {"claim": False, "topic": "手机定位看抑郁"}
    run = lambda force, url="https://api.deepseek.com/": check_note("这段没看懂", "Title", "", force, Reader(), api_key="k", base_url=url, check=lambda s, topic, llm, **k: {"ran": topic})
    assert run(False) == {"skipped": True, "topic": "手机定位看抑郁"}
    assert run(True) == {"topic": "手机定位看抑郁", "ran": "手机定位看抑郁"}
    assert run(False, "https://other.example/")["ran"] == "Title"  # no search there: quick_check says why


def test_only_quotes_judged_against_the_sentence_are_shown_as_against():
    class Sides(LLM):
        sides = [{"n": 1, "side": "with"}, {"n": 2, "side": "against"}, {"n": 3, "side": "unclear"}]

        def complete_json(self, system, user, **k):
            if system == S_AGAINST:
                return {"contrary": "换一批人仍然成立", "topic": "t"}
            return {"items": self.sides} if "判断：" in user and "原文：" in user else super().complete_json(system, user, **k)

    pages = [page(1, "A", Q0), page(2, "B", Q1), page(3, "C", Q0 + " again")]
    judged = [item("p1", 0, Q0), item("p2", 0, Q1, "near", "只有一批人"), item("p3", 0, Q0, "done_opposite")]
    look = lambda search: find_against(SENTENCE, "t", "", [], Sides(judged, spans=["换一批人仍然成立"]), api_key="k", base_url="https://api.deepseek.com/",
                                       check=lambda *a, **k: quick_check(*a, search=search, resolve=lambda papers: None, **k))
    got = look(lambda q: [dict(p) for p in pages])
    assert [(p["title"], p["relation"], p["diff"]) for p in got["papers"]] == [("B", "done_opposite", "只有一批人")] and not got["failures"]

    def down(q):
        raise TimeoutError
    assert look(down)["failures"]  # nothing found, but the page can tell that it was not searched
