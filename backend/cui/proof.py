"""Absence-proof ledger: the tools an agent uses to answer "has anyone done X".

The agent is strong but untrusted, so the ledger is written here, not by the
agent: searches record their own hit counts and failures, a judgment is only
accepted if its quote really is in the paper's text, and the conclusion is
derived from the ledger. Usage: ``python -m cui.proof <command>`` (see --help);
state lives in ``$CUI_PROOF_DIR`` (ledger.jsonl, papers.json, fulltext/).
"""

from __future__ import annotations

import argparse
import io
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx

from cui.legacy_archive.search.europe_pmc import map_europepmc
from cui.legacy_archive.search.openalex import map_work
from cui.legacy_archive.search.pubmed import map_pubmed_article

TIMEOUT = 30.0
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
OPENALEX = "https://api.openalex.org/works"
VERDICTS = ("covered", "not_covered")


# ---------- storage ----------

def root() -> Path:
    d = Path(os.environ.get("CUI_PROOF_DIR", "proof_run"))
    (d / "fulltext").mkdir(parents=True, exist_ok=True)
    return d


def log(event: dict) -> dict:
    event = {"at": dt.datetime.now().isoformat(timespec="seconds"), **event}
    with (root() / "ledger.jsonl").open("a") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def events(kind: str | None = None) -> list[dict]:
    path = root() / "ledger.jsonl"
    if not path.exists():
        return []
    out = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [e for e in out if kind is None or e["type"] == kind]


def load_papers() -> dict[str, dict]:
    path = root() / "papers.json"
    return json.loads(path.read_text()) if path.exists() else {}


def save_papers(papers: dict[str, dict]) -> None:
    (root() / "papers.json").write_text(json.dumps(papers, ensure_ascii=False, indent=1))


def query() -> dict:
    found = events("query")
    if not found:
        sys.exit("no query yet: run `init` first")
    return found[-1]


# ---------- pure helpers ----------

def norm(text: str) -> str:
    """Lowercase, keep only letters/digits: quote matching survives whitespace,
    hyphenation and punctuation differences between sources."""
    return re.sub(r"[\W_]+", "", text.lower())


def paper_keys(p: dict) -> list[str]:
    keys = []
    if p.get("doi"):
        keys.append("doi:" + p["doi"].lower().removeprefix("https://doi.org/"))
    if p.get("pmid"):
        keys.append("pmid:" + str(p["pmid"]))
    if p.get("title"):
        keys.append("title:" + norm(p["title"]))
    return keys


def upsert(papers: dict[str, dict], new: dict) -> str:
    """Merge ``new`` into the paper table (dedupe on DOI / PMID / title); return pid."""
    keys = set(paper_keys(new))
    for pid, old in papers.items():
        if keys & set(paper_keys(old)):
            for k, v in new.items():
                if v and not old.get(k):
                    old[k] = v
            return pid
    pid = f"p{len(papers) + 1}"
    papers[pid] = new
    return pid


def quote_level(paper: dict, fulltext: str | None, quote: str) -> str | None:
    """Where the quote is found: 'fulltext', 'abstract', or None (not found)."""
    q = norm(quote)
    if len(q) < 20:
        return None
    if fulltext and q in norm(fulltext):
        return "fulltext"
    if q in norm(paper.get("title", "") + " " + paper.get("abstract", "")):
        return "abstract"
    return None


def derive(q: dict, papers: dict, evts: list[dict]) -> dict:
    """The conclusion, computed from the ledger alone."""
    dims = q["dims"]
    latest: dict[tuple[str, int], dict] = {}
    for e in evts:
        if e["type"] == "judgment":
            latest[(e["pid"], e["dim"])] = e
    screened = {pid for e in evts if e["type"] == "screen" for pid in e["pids"]}
    rows = {}
    for (pid, dim), e in latest.items():
        rows.setdefault(pid, {})[dim] = e
    full, partial = [], []
    for pid, row in rows.items():
        covered = [d for d in range(len(dims)) if row.get(d, {}).get("verdict") == "covered"]
        entry = {
            "pid": pid,
            "covered": covered,
            "unjudged": [d for d in range(len(dims)) if d not in row],
            "abstract_only": any(e["level"] == "abstract" for e in row.values()),
        }
        if len(covered) == len(dims):
            full.append(entry)
        elif covered:
            partial.append(entry)
    partial.sort(key=lambda r: -len(r["covered"]))
    searches = [e for e in evts if e["type"] == "search"]
    return {
        "verdict": "done_before" if full else "not_found_within_bounds",
        "full": full,
        "nearest": partial[:10],
        "unreviewed": sorted(set(papers) - screened - set(rows), key=lambda p: int(p[1:])),
        "failed_searches": [e for e in searches if e["status"] == "failed"],
        "searches": searches,
    }


# ---------- sources (raise on failure; the caller records it) ----------

def search_pubmed(client: httpx.Client, q: str, y0: int | None, y1: int | None, limit: int):
    params = {"db": "pubmed", "term": q, "retmax": limit, "retmode": "json"}
    if y0 or y1:
        params |= {"datetype": "pdat", "mindate": y0 or 1900, "maxdate": y1 or 3000}
    if os.getenv("NCBI_API_KEY"):
        params["api_key"] = os.environ["NCBI_API_KEY"]
    r = client.get(f"{EUTILS}/esearch.fcgi", params=params)
    r.raise_for_status()
    res = r.json()["esearchresult"]
    if "ERROR" in res:
        raise ValueError(res["ERROR"])
    ids = res["idlist"]
    out = []
    if ids:
        r = client.post(f"{EUTILS}/efetch.fcgi", data={"db": "pubmed", "id": ",".join(ids), "retmode": "xml"})
        r.raise_for_status()
        for elem in ET.fromstring(r.text).findall("PubmedArticle"):
            p = map_pubmed_article(elem)
            p["pmid"] = p["source_id"]
            out.append(p)
    return int(res["count"]), out


def search_europepmc(client: httpx.Client, q: str, y0: int | None, y1: int | None, limit: int):
    if y0 or y1:
        q = f"({q}) AND PUB_YEAR:[{y0 or 1900} TO {y1 or 3000}]"
    r = client.get(f"{EPMC}/search", params={"query": q, "format": "json", "resultType": "core", "pageSize": limit})
    r.raise_for_status()
    data = r.json()
    out = []
    for hit in data["resultList"]["result"]:
        p = map_europepmc(hit)
        p["pmid"], p["pmcid"] = hit.get("pmid") or "", hit.get("pmcid") or ""
        out.append(p)
    return int(data["hitCount"]), out


def search_openalex(client: httpx.Client, q: str, y0: int | None, y1: int | None, limit: int, page: int = 1, filters: str = ""):
    params = {"per_page": min(limit, 200), "page": page}
    if q:
        params["search"] = q
    if y0 or y1:
        filters = ",".join(f for f in (filters, f"publication_year:{y0 or 1900}-{y1 or 3000}") if f)
    if filters:
        params["filter"] = filters
    r = client.get(OPENALEX, params=params)
    r.raise_for_status()
    data = r.json()
    out = []
    for work in data["results"]:
        p = map_work(work)
        ids = work.get("ids") or {}
        p["pmid"] = (ids.get("pmid") or "").rsplit("/", 1)[-1]
        pmcid = (ids.get("pmcid") or "").rsplit("/", 1)[-1]
        p["pmcid"] = pmcid if not pmcid or pmcid.startswith("PMC") else "PMC" + pmcid
        out.append(p)
    return int(data["meta"]["count"]), out


def openalex_id(client: httpx.Client, paper: dict) -> str:
    if paper.get("source") == "openalex" and paper.get("source_id"):
        return paper["source_id"]
    key = f"doi:{paper['doi']}" if paper.get("doi") else f"pmid:{paper['pmid']}" if paper.get("pmid") else None
    if not key:
        raise LookupError("no DOI/PMID to locate this paper in OpenAlex")
    r = client.get(f"{OPENALEX}/{key}", params={"select": "id"})
    if r.status_code == 404:
        raise LookupError("paper not in OpenAlex")
    r.raise_for_status()
    return r.json()["id"].rsplit("/", 1)[-1]


SOURCES = {"pubmed": search_pubmed, "europepmc": search_europepmc, "openalex": search_openalex}


def fetch_fulltext(client: httpx.Client, paper: dict) -> str:
    """Open-access full text from Europe PMC. Raises LookupError when there is none."""
    pmcid = paper.get("pmcid")
    if not pmcid:
        key = f'DOI:"{paper["doi"]}"' if paper.get("doi") else f'EXT_ID:{paper["pmid"]}' if paper.get("pmid") else None
        if not key:
            return pdf_text(client, paper.get("pdf_urls", []))
        r = client.get(f"{EPMC}/search", params={"query": key, "format": "json", "resultType": "lite"})
        r.raise_for_status()
        pmcid = next((h["pmcid"] for h in r.json()["resultList"]["result"] if h.get("pmcid")), None)
        if not pmcid:
            return pdf_text(client, paper.get("pdf_urls", []))
        paper["pmcid"] = pmcid
    r = client.get(f"{EPMC}/{pmcid}/fullTextXML")
    if r.status_code == 200:
        body = ET.fromstring(r.text)
        # ponytail: flat text, one block per line; no page/section anchors yet.
        blocks = [" ".join("".join(el.itertext()).split()) for el in body.iter() if el.tag in ("title", "p", "tr")]
        return "\n".join(b for b in blocks if b)
    return pdf_text(client, [f"https://europepmc.org/articles/{pmcid}?pdf=render", *paper.get("pdf_urls", [])])


def pdf_text(client: httpx.Client, urls: list[str]) -> str:
    """Text of the first URL that really serves a readable PDF."""
    from pypdf import PdfReader

    tried = []
    for url in urls:
        try:
            r = client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(r.content)).pages)
        except Exception as exc:  # paywall pages, HTML landing pages, broken PDFs
            tried.append(f"{url} ({type(exc).__name__})")
            continue
        if len(text) > 5000:
            return text
        tried.append(f"{url} (no extractable text)")
    raise LookupError("no open PDF could be read; tried: " + "; ".join(tried or ["nothing"]))


# ---------- commands ----------

def cmd_init(a) -> None:
    log({"type": "query", "x": a.x, "dims": a.dim, "year_from": a.year_from, "year_to": a.year_to})
    print(f"query recorded; {len(a.dim)} dimensions; publication years {a.year_from or '*'}–{a.year_to or '*'}")


def cmd_search(a) -> None:
    q = query()
    papers = load_papers()
    base = {"type": "search", "source": a.source, "query": a.query, "year_from": q["year_from"], "year_to": q["year_to"]}
    try:
        with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
            if getattr(a, "cites_fn", None):
                total, hits = a.cites_fn(client)
            elif a.source == "openalex":
                total, hits = search_openalex(client, a.query, q["year_from"], q["year_to"], a.max, a.page)
            else:
                total, hits = SOURCES[a.source](client, a.query, q["year_from"], q["year_to"], a.max)
    except Exception as exc:  # failure is recorded as failure, never as zero hits
        log({**base, "status": "failed", "error": f"{type(exc).__name__}: {exc}"[:300]})
        print(f"SEARCH FAILED (recorded as failed, not as 0 hits): {exc}")
        return
    before = len(papers)
    pids = [upsert(papers, p) for p in hits]
    save_papers(papers)
    log({**base, "status": "ok", "total_hits": total, "returned": len(hits), "new": len(papers) - before, "pids": pids})
    print(f"{total} hits at source, {len(hits)} returned, {len(papers) - before} new to the ledger")
    for pid in dict.fromkeys(pids):
        p = papers[pid]
        print(f"\n[{pid}] {p.get('year')} | {p.get('title')} | {p.get('venue')}\n    {(p.get('abstract') or '(no abstract)')[:a.abstract_chars]}")


def cmd_cites(a) -> None:
    """Citation chasing: what a paper cites (refs) or what cites it (citedby)."""
    q, papers = query(), load_papers()
    if a.pid not in papers:
        sys.exit(f"unknown paper id: {a.pid}")
    p = papers[a.pid]

    def run(client):
        wid = openalex_id(client, p)
        # references ignore the year bound's lower edge only by being old; both directions keep the bound
        return search_openalex(client, "", q["year_from"], q["year_to"], 200, a.page, f"{'cited_by' if a.direction == 'refs' else 'cites'}:{wid}")

    a.source, a.query, a.cites_fn = "openalex-citations", f"{a.direction} of [{a.pid}] {p.get('title', '')[:80]}", run
    cmd_search(a)


def cmd_show(a) -> None:
    papers = load_papers()
    for pid in a.pid:
        p = papers[pid]
        print(f"[{pid}] {p.get('year')} | {p.get('title')} | {p.get('venue')} | doi:{p.get('doi')} pmid:{p.get('pmid')}\n{p.get('abstract') or '(no abstract)'}\n")


def cmd_fulltext(a) -> None:
    papers = load_papers()
    paper = papers[a.pid]
    path = root() / "fulltext" / f"{a.pid}.txt"
    try:
        if a.file:
            text, src = Path(a.file).read_text(), f"file:{a.file}"
        else:
            with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
                text, src = fetch_fulltext(client, paper), "europepmc"
    except LookupError as exc:
        log({"type": "fulltext", "pid": a.pid, "status": "unavailable", "reason": str(exc)})
        print(f"NO FULL TEXT: {exc}. Judgments on {a.pid} will be abstract-level.")
        return
    except Exception as exc:
        log({"type": "fulltext", "pid": a.pid, "status": "failed", "error": f"{type(exc).__name__}: {exc}"[:300]})
        print(f"FULL TEXT FETCH FAILED (recorded): {exc}")
        return
    path.write_text(text)
    save_papers(papers)
    log({"type": "fulltext", "pid": a.pid, "status": "ok", "source": src, "chars": len(text)})
    print(f"full text saved: {path.resolve()} ({len(text)} chars). Read it before judging.")


def cmd_screen(a) -> None:
    papers = load_papers()
    unknown = [p for p in a.pid if p not in papers]
    if unknown:
        sys.exit(f"unknown paper ids: {unknown}")
    log({"type": "screen", "pids": a.pid, "reason": a.reason})
    print(f"screened out {len(a.pid)} papers (title/abstract level)")


def cmd_judge(a) -> None:
    q, papers = query(), load_papers()
    if a.pid not in papers:
        sys.exit(f"unknown paper id: {a.pid}")
    if not 0 <= a.dim < len(q["dims"]):
        sys.exit(f"dimension must be 0..{len(q['dims']) - 1}")
    path = root() / "fulltext" / f"{a.pid}.txt"
    level = quote_level(papers[a.pid], path.read_text() if path.exists() else None, a.quote)
    if level is None:
        log({"type": "judgment_rejected", "pid": a.pid, "dim": a.dim, "verdict": a.verdict, "quote": a.quote})
        sys.exit("REJECTED: quote not found verbatim in this paper's text (or shorter than 20 characters). Copy it exactly.")
    log({"type": "judgment", "pid": a.pid, "dim": a.dim, "verdict": a.verdict, "quote": a.quote, "level": level, "note": a.note})
    print(f"recorded: {a.pid} × dim {a.dim} = {a.verdict} ({level}-level)")


def cmd_batch(a) -> None:
    """Many judgments at once: JSON lines on stdin, each {"pid", "dim", "verdict", "quote", "note"?}."""
    q, papers = query(), load_papers()
    texts: dict[str, str | None] = {}
    ok = bad = 0
    for n, line in enumerate(filter(str.strip, sys.stdin), 1):
        try:
            j = json.loads(line)
            pid, dim, verdict, quote = j["pid"], int(j["dim"]), j["verdict"], j["quote"]
            if pid not in papers or not 0 <= dim < len(q["dims"]) or verdict not in VERDICTS:
                raise ValueError("unknown pid, dimension out of range, or bad verdict")
        except (ValueError, KeyError, TypeError) as exc:
            bad += 1
            print(f"line {n}: INVALID ({exc})")
            continue
        if pid not in texts:
            path = root() / "fulltext" / f"{pid}.txt"
            texts[pid] = path.read_text() if path.exists() else None
        level = quote_level(papers[pid], texts[pid], quote)
        if level is None:
            bad += 1
            log({"type": "judgment_rejected", "pid": pid, "dim": dim, "verdict": verdict, "quote": quote})
            print(f"line {n}: REJECTED {pid} × dim {dim}: quote not found verbatim in the paper's text")
            continue
        ok += 1
        log({"type": "judgment", "pid": pid, "dim": dim, "verdict": verdict, "quote": quote, "level": level, "note": j.get("note", "")})
    print(f"{ok} recorded, {bad} rejected or invalid")


def cmd_conclude(a) -> None:
    q, papers, evts = query(), load_papers(), events()
    c = derive(q, papers, evts)
    judged = {(e["pid"], e["dim"]): e for e in evts if e["type"] == "judgment"}
    ok = [s for s in c["searches"] if s["status"] == "ok"]

    def cite(pid: str) -> str:
        p = papers[pid]
        return f"{(p.get('authors') or ['?'])[0]} {p.get('year')}. {p.get('title')}. {p.get('venue')}. doi:{p.get('doi') or '—'}"

    def detail(row: dict) -> list[str]:
        out = [f"- **[{row['pid']}]** {cite(row['pid'])}" + ("（摘要级）" if row["abstract_only"] else "")]
        for d, name in enumerate(q["dims"]):
            e = judged.get((row["pid"], d))
            mark = "未判" if e is None else ("覆盖" if e["verdict"] == "covered" else "不覆盖")
            out.append(f"  - {name}：{mark}" + (f"（{e['level']}）「{e['quote']}」" if e else ""))
        return out

    lines = [f"# 缺席证明（自助查新，不具正式查新效力）", "", f"**X**：{q['x']}", "", "**维度**：" + "；".join(f"{i}. {d}" for i, d in enumerate(q["dims"])), ""]
    if c["verdict"] == "done_before":
        lines += [f"## 结论：有人做过（{len(c['full'])} 篇同时覆盖全部维度）", ""]
        for row in c["full"]:
            lines += detail(row)
    else:
        lines += ["## 结论：在以下范围内没找到同时覆盖全部维度的论文", ""]
    lines += ["", "## 边界", f"- 出版年限：{q['year_from'] or '不限'}–{q['year_to'] or '不限'}",
              f"- 检索 {len(c['searches'])} 次：成功 {len(ok)}，**失败 {len(c['failed_searches'])}**（失败的源不算已检）",
              f"- 候选 {len(papers)} 篇；按题目/摘要排除 {len(papers) - len(c['unreviewed']) - len({p for p, _ in judged})}；逐维判断 {len({p for p, _ in judged})}；**未看 {len(c['unreviewed'])}**",
              f"- 取到全文 {sum(1 for e in evts if e['type'] == 'fulltext' and e['status'] == 'ok')} 篇；被拒收的判断（引句对不上原文）{sum(1 for e in evts if e['type'] == 'judgment_rejected')} 条", ""]
    if c["nearest"]:
        lines += ["## 最接近的论文（部分覆盖）", ""]
        for row in c["nearest"]:
            lines += detail(row)
    lines += ["", "## 检索记录", "", "| 源 | 检索式 | 状态 | 源端命中 | 取回 | 日期 |", "|---|---|---|---|---|---|"]
    for s in c["searches"]:
        lines.append(f"| {s['source']} | `{s['query']}` | {'成功' if s['status'] == 'ok' else '失败：' + s['error']} | {s.get('total_hits', '—')} | {s.get('returned', '—')} | {s['at'][:10]} |")
    (root() / "report.md").write_text("\n".join(lines) + "\n")
    log({"type": "conclusion", "verdict": c["verdict"], "full": [r["pid"] for r in c["full"]], "unreviewed": len(c["unreviewed"])})
    print(f"{c['verdict']}: {len(c['full'])} fully covering, {len(c['nearest'])} nearest, {len(c['unreviewed'])} candidates never reviewed, {len(c['failed_searches'])} failed searches\nreport: {(root() / 'report.md').resolve()}")


def cmd_score(a) -> None:
    """Recall against a gold list: [{"label", "doi"?, "pmid"?, "title"?}, ...]."""
    gold = json.loads(Path(a.gold).read_text())
    papers = load_papers()
    index = {k: pid for pid, p in papers.items() for k in paper_keys(p)}
    covered = {r["pid"] for r in derive(query(), papers, events())["full"]}
    found = hit = 0
    for g in gold:
        pid = next((index[k] for k in paper_keys(g) if k in index), None)
        found += pid is not None
        hit += pid in covered
        print(f"{'COVERED' if pid in covered else 'found  ' if pid else 'MISSED '} {pid or '-':>5}  {g['label']}")
    print(f"\nretrieved {found}/{len(gold)} ({found / len(gold):.0%}); judged fully covering {hit}/{len(gold)} ({hit / len(gold):.0%})")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="proof", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(required=True)

    p = sub.add_parser("init", help="record X, its dimensions and the publication-year bounds")
    p.add_argument("x"); p.add_argument("--dim", action="append", required=True)
    p.add_argument("--year-from", type=int); p.add_argument("--year-to", type=int); p.set_defaults(fn=cmd_init)

    p = sub.add_parser("search", help="run one query against one source; hits and failures are recorded")
    p.add_argument("source", choices=SOURCES); p.add_argument("query")
    p.add_argument("--max", type=int, default=100); p.add_argument("--page", type=int, default=1, help="openalex only")
    p.add_argument("--abstract-chars", type=int, default=350); p.set_defaults(fn=cmd_search)

    p = sub.add_parser("cites", help="citation chasing via OpenAlex: a paper's references, or the papers citing it")
    p.add_argument("pid"); p.add_argument("direction", choices=("refs", "citedby")); p.add_argument("--page", type=int, default=1)
    p.add_argument("--abstract-chars", type=int, default=200); p.set_defaults(fn=cmd_cites, max=200)

    p = sub.add_parser("batch", help="many judgments from stdin, one JSON object per line (use a quoted heredoc)")
    p.set_defaults(fn=cmd_batch)

    p = sub.add_parser("show", help="print full abstracts"); p.add_argument("pid", nargs="+"); p.set_defaults(fn=cmd_show)

    p = sub.add_parser("fulltext", help="fetch open-access full text (or register a local text file)")
    p.add_argument("pid"); p.add_argument("--file"); p.set_defaults(fn=cmd_fulltext)

    p = sub.add_parser("screen", help="exclude clearly irrelevant papers on title/abstract, with one reason")
    p.add_argument("pid", nargs="+"); p.add_argument("--reason", required=True); p.set_defaults(fn=cmd_screen)

    p = sub.add_parser("judge", help="one paper × one dimension, backed by a verbatim quote")
    p.add_argument("pid"); p.add_argument("dim", type=int); p.add_argument("verdict", choices=VERDICTS)
    p.add_argument("--quote", required=True); p.add_argument("--note", default=""); p.set_defaults(fn=cmd_judge)

    p = sub.add_parser("conclude", help="derive the conclusion and write report.md"); p.set_defaults(fn=cmd_conclude)
    p = sub.add_parser("score", help="recall against a gold list (evaluation only)"); p.add_argument("gold"); p.set_defaults(fn=cmd_score)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
