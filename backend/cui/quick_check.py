"""Quick check: has anyone already done what this sentence says?

Split the sentence, search the web with DeepSeek, merge pages into papers, let
the model judge each paper against each span, keep only judgments whose quote
really is in the fetched text. A failed search or judgment is reported and
never turns into "nothing found". Measured in docs/quickcheck-probe-2026-12-17.md.
"""

from __future__ import annotations

import html
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET

import httpx

from cui.legacy_archive.search.arxiv import BASE_URL as ARXIV, map_arxiv
from cui.legacy_archive.search.crossref import BASE_URL as CROSSREF, map_crossref
from cui.legacy_archive.search.pubmed import map_pubmed_article
from cui.proof import EUTILS, norm

logger = logging.getLogger(__name__)

SEARCH_URL = "https://api.deepseek.com/v1/tools/search"
IDCONV = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
TOP, BATCHES, SHOWN = 40, 8, 3
CROSSREF_TURN = threading.Lock()  # without a key Crossref takes one request at a time, others get a 429
# thinking off: 25s -> 2s per call on deepseek-v4-flash; the SDK's own timeout is 10 minutes
FAST = {"retries": 1, "timeout": 20, "extra_body": {"thinking": {"type": "disabled"}}}
RELATIONS = ("done_same", "done_opposite", "near")  # strongest first

# ponytail: host list, not a classifier; a paper on an unlisted site is missed unless its URL carries an id.
HOSTS = re.compile(r"ncbi\.nlm|europepmc|nature\.com|sciencedirect|springer|ieee|acm\.org|jmir|plos|frontiersin|mdpi|wiley|tandfonline|sagepub|oup\.com|bmj|cell\.com|science\.org|medrxiv|biorxiv|arxiv|osf\.io|semanticscholar|par\.nsf|jamanetwork|nejm|thelancet|bvsalud|openreview|aclanthology|hal\.science|researchgate|cambridge\.org")
LISTING = re.compile(r"/(search|authors?|topics|research-topics|toc|collections?|journals?/[^/]+/?$)(/|$)|\?(.*&)?(q|query|term)=", re.I)
DOI = re.compile(r"10\.\d{4,9}/[^\s?#&\"<>,;)\]|*]+", re.I)
ABSTRACT_PAGE = re.compile(r"pubmed\.ncbi|europepmc\.org/(article|abstract)|arxiv\.org/abs|semanticscholar|sciencedirect\.com/.*/abs/")

S_SPLIT = """研究者随手写下一句判断，要查有没有人做过。做两件事，只输出 JSON：
{"spans": ["..."], "meaning": ["..."], "queries": ["...", "..."]}
spans：把原句切成 1-4 段，每段是一个能单独去查的意思；只有一个意思就不切。「我不信」「说不定」这类语气跟着它说的那件事走，不单独成段。只许切，不许改：各段按顺序拼起来必须和原句一字不差（标点也要保留，跟在前一段末尾）。
meaning：每段一句英文陈述句，写清它在这个研究主题里具体指什么（对象、数据、方法、结果）。每句单独拿出来也要看得懂：原句省略的主语、对象按研究主题补上；反问写成它真正的意思。
queries：2 条英文搜索词，像论文题目那样写，都要带上研究主题的对象和数据。一条写整句的意思；一条换成这个领域的研究者谈这个问题时会用的说法。"""
S_JUDGE = """你在帮研究者查：他这句判断的每一段，有没有人做过。只依据给出的文字，不用你自己的知识。
对每篇论文、每一段，只在文字里有明确依据时输出一条，没有依据就不输出：
- done_same：这篇研究过这一段说的事，结果和这一段一致；
- done_opposite：这篇研究过这一段说的事，结果相反；
- near：做的是很接近的事，但只覆盖了这一段的一部分，或对象、数据、领域不同。
done 必须是这篇自己做了、并报告了结果。只是说「还没人做」「缺少验证」「有待研究」，那恰好说明没做，不算 done，也不输出。只说背景、只提到别人做过（例如「最近的研究表明」），也不算 done；综述自己归纳出来的结论算。
done 还必须覆盖这一段的全部意思：这一段拿两样东西作比较，它就要比过这两样；这一段说谁先谁后、谁引起谁，它就要分得出先后，只说两者有关不够；这一段说变多变少会怎样，它就要看过这个变化。
每条依次写：
quote：从该论文的文字里原样抄一整个分句（不翻译，不改一个字，不用省略号），必须是最能说明问题的那句，done 的要抄它报告自己结果的句子。
missing：用中文写这一段里有、这篇却没做的部分，或对象、数据、领域差在哪；全都做了就留空。
relation：missing 不为空就只能是 near；拿不准也选 near。
只输出 JSON：{"items": [{"pid": "p1", "seg": 0, "quote": "...", "missing": "", "relation": "done_same"}]}"""


S_NOTE = """研究者在读一篇论文，随手写下一句。只输出 JSON：{"claim": true, "topic": "..."}
claim：这句话里有没有一个可以拿别的论文来对照的判断，例如谁和谁有关、什么更好、什么靠不住、该怎么做。只是说看不懂、提醒自己做什么、抄下一个词或一个数、闲话，就是 false。拿不准就是 true。
topic：这句话谈的是什么研究，中文，不超过 30 字，写明研究的对象、数据和要看出什么。不写论文题目，不评价这句话。"""


def check_note(sentence: str, title: str, quote: str, force: bool, llm, *, api_key: str, base_url: str | None, check=None) -> dict:
    """A line written beside ``quote`` while reading ``title``. ``force`` = check it even if it does not read like a judgment."""
    note = {}
    if urlsplit(base_url or "").hostname == "api.deepseek.com":
        try:
            note = llm.complete_json(S_NOTE, f"论文题目：{title}\n写在这句原文旁边：{quote or '没有指定'}\n写下的一句：{sentence}", **FAST)
        except Exception as exc:
            logger.warning("could not read the note first, checking it as is: %s", exc)
    topic = str(note.get("topic") or title)
    if note.get("claim") is False and not force:
        return {"skipped": True, "topic": topic}
    return {"topic": topic} | (check or quick_check)(sentence, topic, llm, api_key=api_key, base_url=base_url)


S_AGAINST = """研究者写下一句判断，要去找结果和它相反的论文。只输出 JSON：{"contrary": "...", "topic": "..."}
contrary：和它相反的一句陈述，中文，像论文结论那样写。原句说「不成立、会变差、没关系」，就写「仍然成立、没有变差、有关系」；原句说有关系，就写没有关系。只反它最后落脚的那个意思，对象、数据、条件照旧，单独拿出来也看得懂。不写「可能」「不一定」。只写一个意思，不超过 45 字。
topic：这句话谈的是什么研究，中文，不超过 30 字，写明研究的对象、数据和要看出什么。"""
S_SIDE = """研究者写了一句判断。下面有几句论文原文，逐条看它报告的结果站在哪一边。只依据这句原文，不用你自己的知识。只输出 JSON：{"items": [{"n": 1, "shows": "...", "side": "unclear"}]}
shows：先用一句中文写清这句原文报告了什么结果：比的是谁和谁，谁高谁低，有没有关系。
side：
- against：shows 里的结果要是真的，研究者的判断，或者判断里的一部分，就说错了，至少在这种情况下不成立。例如判断说换了人就不行，原文在另一批人身上又得到了同样的结果；判断说只有甲引起乙，原文说两个方向都有。判断说的是该怎么做时，原文要真的比过两种做法，而且另一种更好，才算；
- with：shows 里的结果和判断一致；
- unclear：只讲做法或背景，只提到别人的结论，看不出方向，或比的不是判断里那两样东西（判断拿甲和乙比，原文拿甲和丙比）。拿不准也选 unclear。"""


def find_against(sentence: str, title: str, quote: str, seen: list[dict], llm, *, api_key: str, base_url: str | None, check=None) -> dict:
    """Papers whose result goes against ``sentence``: check its contrary, then ask again which side each
    quote is on, because quotes filed under the opposite direction were the most common wrong judgment.
    ``seen``: cards the ordinary check already called opposite. Any model failure raises: not looked is not "none"."""
    look = partial(check or quick_check, llm=llm, api_key=api_key, base_url=base_url)
    if urlsplit(base_url or "").hostname != "api.deepseek.com":
        return {"contrary": "", "papers": [], "failures": look(sentence, title)["failures"]}
    asked = llm.complete_json(S_AGAINST, f"论文题目：{title}\n写在这句原文旁边：{quote or '没有指定'}\n写下的一句：{sentence}", **FAST)
    contrary = str(asked["contrary"]).strip()
    if not norm(contrary):
        raise ValueError("no contrary claim")
    got = look(contrary, str(asked.get("topic") or title), loose=True)
    found = {_title_key(p["title"]) or p["url"]: p for p in [*(p for s in got["spans"] for p in s["papers"]), *seen]}
    cards = list(found.values())
    if cards:
        listed = "\n".join(f"{i}. {p['title']}\n{p['quote']}" for i, p in enumerate(cards, 1))
        sides = {x["n"]: x["side"] for x in llm.complete_json(S_SIDE, f"判断：{sentence}\n\n原文：\n{listed}", **FAST)["items"]}
        # only the near ones keep what they lack, so the page never calls them done; they go last
        cards = sorted((p | {"relation": "done_opposite", "diff": p["diff"] if p["relation"] == "near" else ""} for i, p in enumerate(cards, 1) if sides.get(i) == "against"), key=lambda p: bool(p["diff"]))
    return {"contrary": contrary, "papers": cards[:SHOWN], "failures": got["failures"]}


def plain(quote: str) -> str:
    r"""Formula marks in indexed abstracts, ``\(\beta=0.2\)`` or ``p &lt; .01``, as one reads them in the paper."""
    quote = html.unescape(html.unescape(quote))  # some are escaped twice
    for tex, sign in {"\\beta": "β", "\\alpha": "α", "\\pm": "±", "\\times": "×", "\\leq": "≤", "\\geq": "≥"}.items():
        quote = quote.replace(tex, sign)
    return re.sub(r"\\[()\[\]]|\\(?=%)", "", re.sub(r"\*(\w{1,3})\*", r"\1", quote))


def quick_check(sentence: str, topic: str, llm, *, api_key: str, base_url: str | None, loose: bool = False, search=None, resolve=None) -> dict:
    """``llm`` is the OpenAI-compatible client for the same DeepSeek account as ``api_key``.
    ``loose``: judge the sentence as one piece and keep the near papers beside the done ones; the caller sorts them out.

    ``search(query) -> [{title, url, content, summary}]`` raises on failure;
    ``resolve(papers)`` fills in identities in place. Both are replaceable in tests.
    """
    if urlsplit(base_url or "").hostname != "api.deepseek.com":
        return _result([sentence], {}, [], [{"stage": "search", "query": sentence, "reason": "搜索只能用 DeepSeek 的密钥，现在配的不是 DeepSeek"}])
    search = search or (lambda q: deepseek_search(q, api_key))
    failures: list[dict] = []

    spans, meaning, english = _split(sentence, topic, llm)
    if loose:
        spans, meaning = [sentence], [" ".join(meaning)]
    queries = list(dict.fromkeys([f"{topic} {sentence} 论文", *english, *filter(None, meaning)]))
    with ThreadPoolExecutor(len(queries)) as ex:
        pages = list(ex.map(lambda q: _try(lambda: search(q), "search", q, failures), queries))
    papers = dict(list(merge_pages([p or [] for p in pages]).items())[:TOP])
    top = list(papers)

    segs = "\n".join(f"{i}. {s}（{m}）" for i, (s, m) in enumerate(zip(spans, meaning)))
    head = f"研究主题：{topic}\n原句：{sentence}\n各段：\n{segs}\n\n论文：\n"

    def judge(pids: list[str]) -> list:
        text = "\n\n".join(f"[{p}] {papers[p]['title']}\n{_excerpt(papers[p])}" for p in pids)

        def ask() -> list:
            items = llm.complete_json(S_JUDGE, head + text, **FAST)["items"]
            if not isinstance(items, list):  # a malformed reply is a failure, not "nothing relevant"
                raise ValueError("items is not a list")
            return items
        return _try(ask, "judge", f"{len(pids)} 篇论文", failures, tries=1) or []

    with ThreadPoolExecutor(BATCHES) as ex:
        raw = [x for items in ex.map(judge, filter(None, (top[i::BATCHES] for i in range(BATCHES)))) for x in items]
    items = [x for x in raw if _valid(x, papers, len(spans))]
    for x in items:
        if norm(str(x.get("missing") or "")) not in ("", "无", "没有", "none"):  # it may still say "done" after listing what was not done
            x["relation"] = "near"

    items.sort(key=lambda x: top.index(x["pid"]))
    done_segs = set() if loose else {x["seg"] for x in items if x["relation"] != "near"}
    if loose:
        items = [x for x in items if x["relation"] != "done_opposite"]
    shown = {x["pid"] for x in items if x["relation"] != "near"}
    for seg in set(range(len(spans))) - done_segs:  # spare ones: merging may shrink the list
        shown |= set([x["pid"] for x in items if x["seg"] == seg][: (4 if loose else 2) * SHOWN])
    chosen = {p: papers[p] for p in top if p in shown}
    try:
        (resolve or resolve_papers)(list(chosen.values()))
    except Exception as exc:  # papers stay, flagged as not identified
        logger.warning("paper lookup failed: %s", exc)
    return _result(spans, _merge_identities(chosen), items, failures, loose)


def _try(fn, stage: str, what: str, failures: list[dict], tries: int = 2):
    """The last failure is recorded and gives None."""
    for attempt in range(1, tries + 1):
        try:
            return fn()
        except Exception as exc:
            if attempt == tries:
                code = getattr(getattr(exc, "response", None), "status_code", "")
                failures.append({"stage": stage, "query": what, "reason": f"{type(exc).__name__} {code}".strip()})


def _split(sentence: str, topic: str, llm) -> tuple[list[str], list[str], list[str]]:
    try:
        data = llm.complete_json(S_SPLIT, f"研究主题：{topic}\n原句：{sentence}", **FAST)
    except Exception as exc:
        logger.warning("split failed, checking the sentence whole: %s", exc)
        data = {}
    spans, meaning, queries = data.get("spans") or [], [str(m) for m in data.get("meaning") or []], [str(q) for q in data.get("queries") or []][:3]
    if 1 <= len(spans) <= 4 and all(isinstance(s, str) and norm(s) for s in spans) and "".join(spans) == sentence and len(meaning) == len(spans):
        return spans, meaning, queries
    return [sentence], [" ".join(meaning)], queries


def deepseek_search(query: str, api_key: str) -> list[dict]:
    r = httpx.post(SEARCH_URL, headers={"Authorization": f"Bearer {api_key}"}, json={"query": query, "count": 30, "need_content": True}, timeout=10)
    r.raise_for_status()
    return r.json()["results"]


# ---------- pages -> papers ----------

def page_ids(url: str) -> dict:
    """Identifiers written in the URL itself."""
    u, ids = unquote(url).split("#")[0], {}
    if m := re.search(r"arxiv[\w.]*/(?:abs|pdf|html)/(\d{4}\.\d{4,5})|arxiv\.(\d{4}\.\d{4,5})", u, re.I):
        ids["arxiv"] = m.group(1) or m.group(2)
    elif m := re.search(r"rxiv\.org/.*?(\d{4}\.\d\d\.\d\d\.\d{6,8})", u):
        ids["doi"] = ("10.64898/" if m.group(1) >= "2025.12" else "10.1101/") + m.group(1)  # openRxiv changed its prefix
    elif m := DOI.search(u):
        ids["doi"] = _clean_doi(m.group(0))
    elif m := re.search(r"nature\.com/articles/([\w.-]+)", u):
        ids["doi"] = "10.1038/" + _clean_doi(m.group(1))
    elif m := re.search(r"jmir\.org/\d{4}/\d+/e(\d{5,})", u):  # their PDFs carry the journal's name as title
        ids["doi"] = "10.2196/" + m.group(1)
    if m := re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)|/med/(\d+)", u, re.I):
        ids["pmid"] = m.group(1) or m.group(2)
    if m := re.search(r"PMC/?(?:PMC)?(\d{5,})", u, re.I):
        ids["pmcid"] = "PMC" + m.group(1)
    return ids


def _clean_doi(doi: str) -> str:
    doi = re.sub(r"(_reference)?\.pdf.*$|/(full|abstract|pdf|epub|meta|text|xml)\b.*$", "", doi.lower())
    return doi.rstrip(".:/'")


def clean_title(title: str) -> str:
    """Drop what the site adds after the title ("... - PubMed", "... | Nature")."""
    title = (title or "").removeprefix("[PDF]").strip(" -*")
    head = re.split(r"\s+[|–-]\s+", title)[0]
    return head if _title_key(head) else title


def _title_key(title: str) -> str:
    """Short titles ("Editorial", a journal's name) say nothing about which paper it is."""
    key = norm(title)
    return key[:80] if len(key) >= 40 else ""


def _lead(page: dict) -> tuple:
    """Lower = more likely the opening part of the paper (title and abstract)."""
    m = re.search(r"#(\d+)$", page["url"])
    opening = re.search(r"\babstract\b|\bbackground\b|we present|in this (study|paper)", page["content"][:4000].lower())
    return (0 if opening else 1, int(m.group(1)) if m else 1)


def merge_pages(results: list[list[dict]]) -> dict[str, dict]:
    """Pages of all queries -> papers by identifier or title, best ranked first."""
    papers, key, score = {}, {}, {}
    for pages in results:
        seen = set()
        for rank, page in enumerate(pages):
            url, ids = page["url"], page_ids(page["url"])
            if not ids and (LISTING.search(url) or not HOSTS.search(urlsplit(url).netloc)):
                continue
            page = {"title": clean_title(page.get("title")), "url": url, "content": page.get("content") or "", "summary": page.get("summary") or ""}
            keys = [k for k in (*(f"{k}:{v}" for k, v in ids.items()), url.split("#")[0], _title_key(page["title"])) if k]
            pid = next((key[k] for k in keys if k in key and not _conflict(ids, papers[key[k]]["ids"])), None) or f"p{len(papers) + 1}"
            p = papers.setdefault(pid, {"ids": {}, "parts": []})
            p["ids"] = ids | p["ids"]
            for k in keys:
                key.setdefault(k, pid)
            if all(page["content"][:300] != old["content"][:300] for old in p["parts"]):
                p["parts"].append(page)
            if pid not in seen:
                seen.add(pid)
                score[pid] = score.get(pid, 0) + 1 / (60 + rank)
    for p in papers.values():
        p["parts"].sort(key=_lead)
        p |= {"title": p["parts"][0]["title"], "url": p["parts"][0]["url"].split("#")[0], "authors": [], "year": None, "doi": None, "identified": False,
              "seen": "abstract" if all(ABSTRACT_PAGE.search(x["url"]) for x in p["parts"]) else "part"}
    return {pid: papers[pid] for pid in sorted(papers, key=lambda p: -score[p])}


def _conflict(a: dict, b: dict) -> bool:
    return any(a[k] != b[k] for k in a.keys() & b.keys())


def _excerpt(paper: dict) -> str:
    """What the model reads: from the abstract on, plus short bits of other parts."""
    first, *rest = paper["parts"]
    text, i = first["content"], first["content"].lower().find("abstract")
    text = text[i if 0 <= i < 4000 else 0:][:2600] if len(text) > 400 else first["summary"] + " " + text
    return text + "".join("\n（同一篇的另一段）" + x["summary"][:700] for x in rest[:2])


def _valid(x, papers: dict, n_spans: int) -> bool:
    if not isinstance(x, dict) or str(x.get("pid")) not in papers or x.get("seg") not in range(n_spans) or x.get("relation") not in RELATIONS:
        return False
    q, p = norm(str(x.get("quote") or "")), papers[x["pid"]]
    return len(q) >= 20 and any(q in norm(part[k]) for part in p["parts"] for k in ("title", "content", "summary"))


# ---------- identity ----------

def resolve_papers(papers: list[dict]) -> None:
    """Real title, authors, year, DOI for each paper; the ones that cannot be found stay as they are."""
    for p in papers:
        if not p["ids"] and (m := DOI.search(p["parts"][0]["content"][:8000])):  # a DOI in the text may be a reference's: see the title check below
            p["ids"], p["guessed"] = {"doi": _clean_doi(m.group(0))}, True

    with httpx.Client(timeout=6, follow_redirects=True, headers={"User-Agent": "paper-metadata-client/1.0"}) as client, ThreadPoolExecutor(4) as ex:
        def get(url: str, **params):
            for attempt in (1, 2):
                try:
                    r = client.get(url, params=params)
                    r.raise_for_status()
                    return r
                except httpx.HTTPError as exc:
                    if attempt == 2 or getattr(getattr(exc, "response", None), "status_code", 0) == 404:
                        logger.warning("paper lookup failed: %s %s", url, getattr(getattr(exc, "response", None), "status_code", type(exc).__name__))
                        return None

        # 1. a PMCID, or only a title -> PubMed id
        def by_pmcid(group: list[dict]) -> None:
            r = get(IDCONV, ids=",".join(p["ids"]["pmcid"] for p in group), format="json")
            found = {x.get("pmcid"): x for x in r.json()["records"]} if r else {}
            for p in group:
                p["ids"] |= {k: str(v).lower() for k, v in found.get(p["ids"]["pmcid"], {}).items() if k in ("doi", "pmid")}

        def by_title(p: dict) -> None:
            r = get(f"{EUTILS}/esearch.fcgi", db="pubmed", term=re.sub(r"[^\w\s-]", " ", p["title"]) + "[Title]", retmode="json")
            if r and len(found := r.json()["esearchresult"].get("idlist", [])) == 1:
                p["ids"], p["guessed"] = {"pmid": found[0]}, True

        pmc = [p for p in papers if "pmcid" in p["ids"] and not p["ids"].keys() & {"doi", "pmid"}]
        # ponytail: at most 3 title lookups (PubMed allows 3 requests a second) and PubMed only; others stay flagged.
        titled = [p for p in papers if not p["ids"] and _title_key(p["title"])][:3]
        first = ([ex.submit(by_pmcid, pmc)] if pmc else []) + [ex.submit(by_title, p) for p in titled]
        for job in first:
            job.result()

        # 2. id -> record
        def pubmed(ids: list[str]) -> list[dict]:
            r = get(f"{EUTILS}/efetch.fcgi", db="pubmed", id=",".join(ids), retmode="xml")
            return [map_pubmed_article(e) | {"title": "".join(e.find(".//ArticleTitle").itertext())} for e in ET.fromstring(r.text).findall("PubmedArticle")] if r else []

        def arxiv(ids: list[str]) -> list[dict]:
            r = get(ARXIV, id_list=",".join(ids), max_results=len(ids))
            return [map_arxiv(e) for e in ET.fromstring(r.text).findall("{http://www.w3.org/2005/Atom}entry")] if r else []

        def crossref(dois: list[str]) -> list[dict]:
            out = []
            for doi in dois:  # one by one: 0.4s each, while one query for all of them took 4 to 10s
                with CROSSREF_TURN:
                    r = get(f"{CROSSREF}/{quote(doi)}")
                if r:
                    m = map_crossref(r.json()["message"])
                    sub = (r.json()["message"].get("subtitle") or [""])[0]
                    out.append(m if norm(sub) in norm(m["title"]) else m | {"title": f"{m['title']}: {sub}"})
            return out

        pmid, arx = ({p["ids"][k] for p in papers if k in p["ids"]} for k in ("pmid", "arxiv"))
        doi = {p["ids"]["doi"] for p in papers if "doi" in p["ids"] and not p["ids"].keys() & {"pmid", "arxiv"}}
        jobs = {k: ex.submit(fn, sorted(ids)) for k, fn, ids in (("pmid", pubmed, pmid), ("arxiv", arxiv, arx), ("doi", crossref, doi)) if ids}
        table = {(k, m["doi"].lower() if k == "doi" else m["source_id"]): m for k, job in jobs.items() for m in job.result()}

    for p in papers:
        meta = next((table[k] for k in p["ids"].items() if k in table), None) or {"title": ""}
        title = re.sub(r"<[^>]+>", "", meta["title"]).strip().rstrip(".")
        if p.get("guessed") and not (title and norm(title)[:60] in norm(p["title"] + p["parts"][0]["content"][:3000])):
            p["ids"] = {}
            continue
        if not title:
            continue
        p |= {"title": title, "authors": meta["authors"], "year": meta["year"], "doi": meta["doi"] or p["ids"].get("doi"), "identified": True,
              "abstract": meta.get("abstract") or "", "venue": meta.get("venue") or ""}


def _merge_identities(papers: dict[str, dict]) -> dict[str, dict]:
    """pid -> paper, where pages that turned out to be one paper share the same dict."""
    # ponytail: exact DOI or title; a preprint whose title changed on publication stays a second paper.
    by_doi, by_title, out = {}, {}, {}
    for pid, p in papers.items():
        doi, title = (p["doi"] or "").lower(), _title_key(p["title"])
        same = by_doi.get(doi) or by_title.get(title) or p
        if not (doi and doi in by_doi) and _conflict(p["ids"], same["ids"]) and not (p["identified"] and same["identified"]):
            same = p  # only a looked-up title may outweigh different identifiers
        if same is not p and p["identified"] and not same["identified"]:
            same |= {k: p[k] for k in ("title", "authors", "year", "doi", "identified", "url")}
        if p["seen"] == "part":
            same["seen"] = "part"
        if doi:
            by_doi.setdefault(doi, same)
        if title:
            by_title.setdefault(title, same)
        out[pid] = same
    return out


# ---------- result ----------

def _result(spans: list[str], papers: dict[str, dict], items: list[dict], failures: list[dict], loose: bool = False) -> dict:
    best: dict[tuple[int, int], dict] = {}  # (paper, span) -> strongest judgment
    for x in sorted(items, key=lambda x: RELATIONS.index(x["relation"])):
        if x["pid"] in papers:
            best.setdefault((id(papers[x["pid"]]), x["seg"]), x)

    def card(x: dict) -> dict:
        p = papers[x["pid"]]
        return {k: p[k] for k in ("title", "authors", "year", "doi", "url", "identified", "seen")} | {"relation": x["relation"], "quote": plain(x["quote"]), "diff": x.get("missing") or ""}

    order = {id(p): i for i, p in reversed(list(enumerate(papers.values())))}
    rows = []
    for seg, text in enumerate(spans):
        found = sorted((x for (_, s), x in best.items() if s == seg), key=lambda x: order[id(papers[x["pid"]])])
        same, opposite, near = ([x for x in found if x["relation"] == r] for r in RELATIONS)
        if loose:
            status, show = "near", same + near
        elif same:
            status, show = "done", same[: SHOWN - 1 if opposite else SHOWN] + opposite[:1]
        elif opposite:
            status, show = "done_opposite", opposite[:SHOWN]
        elif near:
            status, show = "near", near[:SHOWN]
        else:
            status, show = "search_failed" if failures else "not_found_quick", []
        rows.append({"text": text, "status": status, "papers": [card(x) for x in show]})

    whole = []
    for pid in sorted({p for p, _ in best}, key=lambda p: order[p]):
        row = [best.get((pid, seg)) for seg in range(len(spans))]
        if all(x and x["relation"] != "near" for x in row):
            base = card(row[0])
            whole.append({k: v for k, v in base.items() if k not in ("relation", "quote", "diff")} | {"by_span": [{"relation": x["relation"], "quote": x["quote"]} for x in row]})
    return {"spans": rows, "whole": whole[:SHOWN], "all_spans_done": all(r["status"].startswith("done") for r in rows), "failures": failures}
