"""Finding papers: what may be offered, and what is said when it cannot be done. Fake search, lookup and model."""
from datetime import date

from cui.find_papers import S_QUERIES, find_papers

QUOTE = "Location data predicted depressive symptom severity in students"


class LLM:
    def __init__(self, **over):
        self.over = over

    def complete_json(self, system, user, **_):
        if system == S_QUERIES:
            return {"queries": ["手机与抑郁", "phones and depression", "mobile sensing"]}
        pids = [f"p{i}" for i in range(1, 30) if f"[p{i}]" in user]
        return {"items": [{"pid": p, "fits": True, "quote": QUOTE, "did": "用定位看学生的抑郁", "note": 0, **self.over} for p in pids]}


def page(n, text=QUOTE, title=None):
    return {"title": title or f"Phones and depressive symptoms in a sample of students, study {n}", "url": f"https://doi.org/10.1000/springer.{n}", "content": f"Abstract {text}. ", "summary": ""}


def known(papers):
    for p in papers:
        if not p["ids"]["doi"].endswith("bad"):
            p |= {"identified": True, "authors": ["Ann Lee"], "year": date.today().year, "doi": p["ids"]["doi"], "abstract": QUOTE, "venue": "J"}


def run(llm=None, pages=(), notes=(), skip=(), search=None, earlier=lambda words: []):
    return find_papers("手机数据能看出抑郁吗", list(notes), list(skip), [], llm or LLM(), api_key="k", base_url="https://api.deepseek.com", search=search or (lambda q: [dict(p) for p in pages]), resolve=known, earlier=earlier)


def keys(result):
    return [p["key"] for p in result["papers"]]


def test_only_identified_papers_that_are_not_here_yet():
    pages = [page("1"), page("bad"), page("2"), page("3")]
    skip = [{"key": "doi:10.1000/springer.2", "title": "x"}, {"key": "first", "title": pages[3]["title"]}]  # one by DOI, one by title only
    assert keys(run(pages=pages)) == [f"doi:10.1000/springer.{n}" for n in "123"]
    assert keys(run(pages=pages, skip=skip)) == ["doi:10.1000/springer.1"]


def test_a_preprint_gives_way_to_its_published_version():
    preprint = {**page("x", title="Sleep quality and other predictors of grades in Rwandan undergraduate students"), "url": "https://doi.org/10.21203/rs.3.rs-1/v1"}
    other = {**page("y", title="Screen time and eyesight in children who live by the sea"), "url": "https://doi.org/10.21203/rs.3.rs-2/v1"}
    journal = page("1", title="Sleep quality, grades, and associated predictors among undergraduate students at the University of Rwanda")
    assert keys(run(pages=[preprint, other, journal])) == ["doi:10.21203/rs.3.rs-2/v1", "doi:10.1000/springer.1"]


def test_the_line_must_rest_on_a_sentence_that_is_there():
    ok = run(pages=[page("1")])["papers"][0]
    assert (ok["did"], ok["quote"], ok["seen"]) == ("用定位看学生的抑郁", QUOTE, "abstract")
    line = lambda **over: [(p["did"], p["quote"]) for p in run(LLM(**over), [page("1")])["papers"]]
    assert line(quote=QUOTE.replace("students", "adults")) == [("", "")]
    assert line(did="28 名学生里看出了抑郁") == line(did="最早用定位看抑郁") == [("", QUOTE)]  # the paper is real and fits: only the claim goes
    assert line(fits=False) == []


def test_a_related_sentence_is_one_the_user_wrote():
    notes = [{"id": "n1", "text": "定位能看出抑郁"}]
    related = lambda n: run(LLM(note=n), [page("1")], notes)["papers"][0]["note_id"]
    assert [related(1), related(0), related(2), related("1")] == ["n1", None, None, None]


def test_failures_are_told_apart_from_nothing_found():
    def down(q): raise TimeoutError
    assert [f["stage"] for f in run(search=down)["failures"]] == ["search"] * 3
    assert run(pages=[page("bad")])["failures"][0]["stage"] == "identify"
    assert run(pages=[])["failures"] == [] and run(pages=[])["queries"]


def test_one_earlier_paper_in_every_three():
    class WithWords(LLM):
        def complete_json(self, system, user, **_):
            return super().complete_json(system, user) | ({"earlier": "mobile phone (sensor), depression: x|y"} if system == S_QUERIES else {})
    asked = []
    old = lambda n: {"ids": {"doi": f"10.1000/old.{n}"}, "parts": [], "identified": True, "title": f"An early look at phones number {n}", "authors": ["Li Wu"], "year": 2012, "venue": "J",
                     "doi": f"10.1000/old.{n}", "abstract": QUOTE, "url": f"https://doi.org/10.1000/old.{n}", "seen": "abstract"}
    def earlier(words):
        asked.append(words)
        return [old(1), old(2) | {"doi": "10.1000/springer.2", "ids": {"doi": "10.1000/springer.2"}}]  # the second is among the recent hits already
    pages = [page(str(n)) for n in range(1, 5)]
    assert [k.split("/")[1] for k in keys(run(WithWords(), pages, earlier=earlier))] == ["springer.1", "springer.2", "old.1", "springer.3", "springer.4"]
    assert asked == ["mobile phone sensor depression x y"]  # nothing that means something to the search address
    def down(words): raise TimeoutError
    r = run(WithWords(), pages, earlier=down)
    assert len(r["papers"]) == 4 and r["failures"][0]["stage"] == "search"


def test_papers_that_can_be_read_in_full_come_first_and_only_among_those_that_fit():
    def resolve(papers):
        known(papers)
        for p in papers:
            n = p["ids"]["doi"].rsplit(".", 1)[-1]
            p["full"] = {"1": "no", "2": "unknown", "3": "yes"}.get(n, "no")
    pages = [page(str(n)) for n in (1, 2, 3, 4)]
    class Unfit(LLM):
        def complete_json(self, system, user, **_):
            got = super().complete_json(system, user)
            return got if system == S_QUERIES else {"items": [x | ({"fits": False} if x["pid"] == "p4" else {}) for x in got["items"]]}
    r = find_papers("手机数据能看出抑郁吗", [], [], [], Unfit(), api_key="k", base_url="https://api.deepseek.com", search=lambda q: [dict(p) for p in pages], resolve=resolve, earlier=lambda w: [])
    assert [(p["key"][-1], p["full"]) for p in r["papers"]] == [("3", "yes"), ("2", "unknown"), ("1", "no")]
