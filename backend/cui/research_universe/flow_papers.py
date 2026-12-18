"""Get one paper as blocks: by identifier (open full text) or from an uploaded PDF.

Only DOI / PubMed / PMC / arXiv identifiers are taken from the user's text; the
user's own URL is never fetched. Pages fetched are the ones OpenAlex and PMC list for
that paper. A failure is raised or returned with its reason, never passed off as "no
such paper". Only open copies: no shadow libraries.
"""
from __future__ import annotations

import html
import io
import os
import re
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree as ET

import httpx

from cui.legacy_archive.search.openalex import map_work
from cui.proof import EPMC, EUTILS, OPENALEX, norm, pdf_text, search_europepmc

TIMEOUT = 20.0


class PaperError(Exception):
    """Shown to the user as is. ``final``: trying again would not help."""
    def __init__(self, message: str, final: bool = False) -> None:
        super().__init__(message)
        self.final = final


# ---------- identifiers ----------

def parse_identifier(text: str) -> tuple[str, str] | None:
    t = unquote(text.strip())
    for kind, pat in (
        ("arxiv", r"(?:arxiv\.org/(?:abs|pdf|html)/|arxiv[:：]\s*|10\.48550/arxiv\.)(\d{4}\.\d{4,5}|[a-z\-]+/\d{7})"),
        ("pmcid", r"\b(PMC\d+)\b"),
        ("pmid", r"(?:pubmed\.ncbi\.nlm\.nih\.gov/|ncbi\.nlm\.nih\.gov/pubmed/|pmid\s*[:：]?\s*)(\d{1,9})\b"),
        ("doi", r"(?<![\d.])(10\.\d{4,9}/[^\s\"'<>?#&|,，。；、]+)"),
    ):
        if m := re.search(pat, t, re.I):
            value = m[1].rstrip(".;:)]）】")
            return kind, value.upper() if kind == "pmcid" else value.lower()
    return None


# ---------- metadata ----------

def lookup(client: httpx.Client, kind: str, value: str) -> dict:
    """OpenAlex first, Europe PMC second. Not found ≠ could not ask."""
    oa = {"arxiv": f"doi:10.48550/arxiv.{value}"}.get(kind, f"{kind}:{value}")
    epmc = {"doi": f'DOI:"{value}"', "pmid": f"EXT_ID:{value} AND SRC:MED", "pmcid": f"PMCID:{value}"}.get(kind)
    failed = []
    for name, ask in (("OpenAlex", lambda: _openalex(client, oa)),
                      ("Europe PMC", lambda: search_europepmc(client, epmc, None, None, 1) if epmc else (0, []))):
        try:
            hits = ask()[1]
        except Exception as exc:
            failed.append(f"{name}（{_why(exc)}）")
            continue
        if hits and hits[0].get("title"):
            arxiv = value if kind == "arxiv" else (hits[0].get("doi") or "").lower().removeprefix("10.48550/arxiv.") if "10.48550/arxiv." in (hits[0].get("doi") or "").lower() else ""
            return hits[0] | ({"arxiv": arxiv} if arxiv else {})
    if failed:
        raise PaperError("没查成：" + "、".join(failed) + "。这不等于没有这篇，可以再试一次。")
    raise PaperError("OpenAlex 和 Europe PMC 里都没有这个编号。检查一下有没有打错，或者把 PDF 拖进来。", final=True)


def _openalex(client: httpx.Client, filters: str) -> tuple[int, list[dict]]:
    """Like proof.search_openalex for one work, keeping where its open copies are: ``pdf_urls`` (open ones first) and ``pages``."""
    r = client.get(OPENALEX, params={"filter": filters, "per_page": 1})
    r.raise_for_status()
    out = []
    for w in r.json()["results"]:
        p, ids, open_ = map_work(w), w.get("ids") or {}, [x for x in w.get("locations") or [] if x.get("is_oa")]
        pmcid = (ids.get("pmcid") or "").rsplit("/", 1)[-1]
        p |= {"pmid": (ids.get("pmid") or "").rsplit("/", 1)[-1], "pmcid": pmcid if not pmcid or pmcid.startswith("PMC") else "PMC" + pmcid,
              "pdf_urls": list(dict.fromkeys([x["pdf_url"] for x in open_ if x.get("pdf_url")] + p["pdf_urls"])),
              "pages": [x["landing_page_url"] for x in open_ if x.get("landing_page_url")]}
        out.append(p)
    return len(out), out


def _why(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"对方返回 {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "等太久没有回应"
    return "连不上" if isinstance(exc, httpx.TransportError) else type(exc).__name__


def describe(meta: dict) -> dict:
    """title / cite / byline / url for display."""
    epmc = meta.get("source") == "europepmc"  # "Saeb S"; OpenAlex gives "Sohrab Saeb"
    names = [(a.rsplit(" ", 1)[0] if epmc else a.rsplit(" ", 1)[-1]) for a in meta.get("authors") or []]
    year = str(meta["year"]) if meta.get("year") else ""
    etc = " 等" if len(names) > 1 else ""
    doi = (meta.get("doi") or "").removeprefix("https://doi.org/")
    url = (f"https://arxiv.org/abs/{meta['arxiv']}" if meta.get("arxiv") else f"https://doi.org/{doi}" if doi
           else f"https://pmc.ncbi.nlm.nih.gov/articles/{meta['pmcid']}/" if meta.get("pmcid")
           else f"https://pubmed.ncbi.nlm.nih.gov/{meta['pmid']}/" if meta.get("pmid") else None)
    title = html.unescape(re.sub(r"<[^>]+>", "", meta["title"])).strip().rstrip(".")
    return {"title": title, "url": url,
            "cite": f"{names[0]}{etc} {year}".strip() if names else title[:24].strip(" |"),
            "byline": " · ".join(x for x in (html.unescape(meta.get("venue") or ""), year, "、".join(names[:3]) + (" 等" if len(names) > 3 else "")) if x)}


def paper_key(meta: dict) -> str:
    """One paper = one thing, whichever identifier it was opened with."""
    doi = (meta.get("doi") or "").lower().removeprefix("https://doi.org/")
    return f"doi:{doi}" if doi else f"pmid:{meta['pmid']}" if meta.get("pmid") else f"title:{norm(meta['title'])}"


# ---------- text ----------

PART = "只拿到网页上的一部分"


def fetch_blocks(client: httpx.Client, meta: dict, search=None) -> tuple[list[dict], str | None, str]:
    """(blocks, what could not be had, "full" | "part" | "abstract"). In order: PMC's XML, open PDFs, the article's own
    web pages, then pages a web search has of this very paper (``search(query) -> [{title, url, content}]``), then the abstract."""
    tried = []
    abstract = " ".join(re.sub(r"<[^>]+>", " ", meta.get("abstract") or "").split())
    if pmcid := meta.get("pmcid"):
        key = {"api_key": os.environ["NCBI_API_KEY"]} if os.getenv("NCBI_API_KEY") else {}
        for name, url, params in (("PMC", f"{EUTILS}/efetch.fcgi", {"db": "pmc", "id": pmcid.removeprefix("PMC"), "retmode": "xml", **key}),
                                  ("Europe PMC", f"{EPMC}/{pmcid}/fullTextXML", {})):
            for again in (False, True):
                try:
                    r = client.get(url, params=params)
                    r.raise_for_status()
                    blocks, has_body = xml_blocks(r.text)
                except Exception as exc:
                    busy = isinstance(exc, httpx.TimeoutException) or isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code >= 500
                    if busy and not again:
                        continue
                    tried.append(f"{name} 没取成：{_why(exc)}" + ("，试了两次" if again else ""))
                    break
                if has_body:
                    return blocks, None, "full"
                tried.append(f"{name} 不让下载全文")
                break
    urls = list(dict.fromkeys(([f"https://arxiv.org/pdf/{meta['arxiv']}"] if meta.get("arxiv") else []) + list(meta.get("pdf_urls") or [])))
    try:
        # ponytail: proof.pdf_text returns flat text, so no page numbers here; uploads have them.
        return text_blocks([pdf_text(client, urls)]), None, "full"
    except LookupError:
        tried.append("公开的 PDF 读不出来" if urls else "没有找到公开的 PDF")
    pages = list(dict.fromkeys(([f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/"] if pmcid else []) + list(meta.get("pages") or [])))
    for url in pages:
        try:
            r = client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
        except Exception as exc:
            tried.append(f"{_site(url)} 的网页打不开：{_why(exc)}")
            continue
        if blocks := article_blocks(r.text, meta["title"], abstract):
            return blocks, None, "full"
        tried.append(f"{_site(url)} 的网页上没有正文")
    if search and (blocks := _searched(search, meta, abstract, tried)):
        return blocks, f"{PART}（网页搜索里存的这篇的文字，不一定完整）；{'；'.join(tried)}", "part"
    if not abstract:
        raise PaperError(f"找到了《{meta['title']}》，但全文和摘要都拿不到（{'；'.join(tried)}）。把 PDF 拖进来就能读。")
    return [{"kind": "h", "text": "Abstract"}, {"kind": "p", "text": abstract}], "；".join(tried), "abstract"


def _site(url: str) -> str:
    return re.sub(r"^www\.", "", httpx.URL(url).host)


def _searched(search, meta: dict, abstract: str, tried: list[str]) -> list[dict] | None:
    """Text a web search keeps of this paper: pages whose address carries its DOI or whose title is exactly its title.
    Pieces of one page (``#1``, ``#2``) are put back together; the longest page wins if it is clearly more than the abstract."""
    from cui.quick_check import clean_title, page_ids

    doi, title = (meta.get("doi") or "").lower().removeprefix("https://doi.org/"), norm(meta["title"])
    try:
        found = search(meta["title"])
    except Exception as exc:
        tried.append(f"网页搜索没查成：{_why(exc)}")
        return None
    whole: dict[str, list[tuple[int, str]]] = {}
    for page in found:
        url = page.get("url") or ""
        if (doi and page_ids(url).get("doi", "").lower() == doi) or norm(clean_title(page.get("title")) or "") == title:
            m = re.search(r"#(\d+)$", url)
            whole.setdefault(url.split("#")[0], []).append((int(m[1]) if m else 0, page.get("content") or ""))
    text = max(("\n".join(c for _, c in sorted(parts)) for parts in whole.values()), key=len, default="")
    if len(norm(text)) < len(norm(abstract)) + 1500:
        tried.append("网页搜索里也没有这篇的正文")
        return None
    return text_blocks([re.sub(r"(?m)^#+\s*", "", text).replace("\\*", "*")])  # the search keeps pages as Markdown


SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "button", "svg", "select", "template"}
ARTICLE = re.compile(r"main-article-body|c-article-body|article-body|articlebody|article__body|fulltext|full-text|html-body|arttext|article-section__content|journalfulltext", re.I)
LEAVE = re.compile(r"ref-list|references|bibliography|citation-list|footnotes|related|recommend|cookie|modal", re.I)
END = re.compile(r"(\d+\.?\s*)?(references|bibliography|literature cited|works cited|参考文献)", re.I)


class _Page(HTMLParser):
    """Headings, paragraphs, captions and tables of a page, each marked whether it sits inside the article body."""
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.stack: list[tuple[str, bool, int]] = []  # tag, skipped, how surely it is the article body: 2 its class says so, 1 <article> or <main>
        self.buf: list[str] | None = None
        self.kind = ""
        self.rows: list[list[str]] | None = None
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "meta" and a.get("name"):
            self.meta.setdefault(a["name"].lower(), a.get("content", ""))
        if tag in ("meta", "br", "img", "hr", "input", "link", "wbr", "source"):
            return
        skip, body = self.stack[-1][1:] if self.stack else (False, 0)
        mark = f"{a.get('class', '')} {a.get('id', '')}"
        self.stack.append((tag, skip or tag in SKIP or bool(LEAVE.search(mark)) or a.get("aria-hidden") == "true", max(body, 2 if ARTICLE.search(mark) else 1 if tag in ("article", "main") else 0)))
        if skip:
            return
        if tag == "table":
            self.rows = []
        elif tag == "tr" and self.rows is not None:
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self.rows[-1].append("")
        elif self.rows is None and tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "figcaption", "caption", "dd", "blockquote"):
            self.flush()
            self.buf, self.kind = [], "h" if tag[0] == "h" and tag[1:].isdigit() else "caption" if "caption" in tag else "p"

    def handle_endtag(self, tag: str) -> None:
        if not any(t == tag for t, _, _ in self.stack):
            return
        while self.stack:
            t, skip, body = self.stack.pop()
            if not skip and t == "table" and self.rows is not None:
                if text := "\n".join("\t".join(" ".join(c.split()) for c in r) for r in self.rows if any(c.strip() for c in r)):
                    self.blocks.append({"kind": "table", "text": text, "body": body})
                self.rows = None
            elif not skip and self.buf is not None and t in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "figcaption", "caption", "dd", "blockquote"):
                self.flush(body)
            if t == tag:
                break

    def handle_data(self, data: str) -> None:
        if self.stack and self.stack[-1][1]:
            return
        if self.rows:
            if self.rows[-1]:
                self.rows[-1][-1] += data
        elif self.buf is not None:
            self.buf.append(data)

    def flush(self, body: int | None = None) -> None:
        if self.buf is not None and (text := " ".join("".join(self.buf).split())):
            self.blocks.append({"kind": self.kind, "text": text, "body": self.stack[-1][2] if body is None and self.stack else body or 0})
        self.buf = None


def article_blocks(page: str, title: str, abstract: str) -> list[dict] | None:
    """The article's own text from its web page; None when the page is not this paper, or shows little more than its abstract.
    ponytail: tags and class names, no layout; a site that builds its text with scripts gives None and falls through to the next way."""
    p = _Page()
    try:
        p.feed(page)
        p.close()
    except Exception:  # broken markup: not worth a guess
        return None
    heads = [p.meta.get("citation_title", ""), p.meta.get("dc.title", ""), *[b["text"] for b in p.blocks if b["kind"] == "h"][:3]]
    if not any(norm(h) and norm(title)[:60] in norm(h) for h in heads):
        return None
    sure = max((b["body"] for b in p.blocks), default=0)
    blocks = [b for b in p.blocks if b["body"] == sure]
    out = []
    for b in blocks:
        if b["kind"] == "h" and END.fullmatch(b["text"]):
            break
        if not (b["kind"] == "h" and norm(b["text"]) == norm(title)):
            out.append({"kind": b["kind"], "text": b["text"]})
    words = sum(len(norm(b["text"])) for b in out if b["kind"] == "p")
    return out if words > max(4000, 2 * len(norm(abstract))) else None


NESTED = {"table-wrap", "fig", "fig-group", "disp-formula", "list", "def-list", "disp-quote", "boxed-text"}
DROP = {"tex-math", "ref-list", "fn-group", "object-id", "permissions", "supplementary-material", "label"}


def _tag(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _text(el: ET.Element, skip: set[str]) -> str:
    parts = [el.text or ""]
    for c in el:
        parts += [_text(c, skip) if _tag(c) and _tag(c) not in skip else "", c.tail or ""]
    return "".join(parts)


def xml_blocks(xml: str) -> tuple[list[dict], bool]:
    """JATS → blocks in reading order (abstract, body, abbreviations); (blocks, has a body)."""
    root = ET.fromstring(xml)
    blocks: list[dict] = []

    def add(kind: str, text: str) -> None:
        if text := " ".join(text.split()):
            blocks.append({"kind": kind, "text": text})

    def table(el: ET.Element, row: str, cells: tuple[str, ...]) -> None:
        rows: list[list[str]] = []
        below: dict[int, int] = {}  # column → rows still covered by a cell above; keeps numbers under their own heading
        for r in (r for r in el.iter() if _tag(r) == row):
            out: list[str] = []

            def covered() -> None:
                while below.get(len(out), 0) > 0:
                    below[len(out)] -= 1
                    out.append("")

            for c in (c for c in r if _tag(c) in cells):
                covered()
                wide, tall = (min(int(v), 50) if (v := c.get(a, "")).isdigit() else 1 for a in ("colspan", "rowspan"))
                for k in range(max(wide, 1)):
                    below[len(out)] = tall - 1
                    out.append("" if k else " ".join(_text(c, {"tex-math"}).split()))
            covered()
            rows.append(out)
        if text := "\n".join("\t".join(r) for r in rows if any(r)):
            blocks.append({"kind": "table", "text": text})

    def walk(el: ET.Element) -> None:
        for c in el:
            tag = _tag(c)
            if tag in DROP:
                continue
            if tag == "title":
                add("h", _text(c, {"tex-math"}))
            elif tag == "p":
                before = len(blocks)
                add("p", _text(c, NESTED | {"tex-math"}))
                if len(blocks) == before and any("graphic" in _tag(x) for x in c.iter()):
                    blocks.append({"kind": "gap", "text": ""})  # a formula published as a picture
                walk_nested(c)
            elif tag in ("fig", "table-wrap"):
                label = next((_text(x, set()) for x in c if _tag(x) == "label"), "")
                add("caption", f"{label} " + " ".join(_text(x, {"tex-math"}) for x in c if _tag(x) == "caption"))
                table(c, "tr", ("td", "th"))
            elif tag == "def-list":
                table(c, "def-item", ("term", "def"))
            elif tag == "disp-formula":
                blocks.append({"kind": "gap", "text": ""})
            else:
                walk(c)

    def walk_nested(p: ET.Element) -> None:
        for c in p:
            if _tag(c) in NESTED:
                walk([c])  # type: ignore[arg-type]

    for a in root.iter("abstract"):
        if a.get("abstract-type") in (None, "summary"):
            blocks.append({"kind": "h", "text": "Abstract"})
            walk(a)
    body = next(root.iter("body"), None)
    if body is not None:
        walk(body)
    for g in root.iter("glossary"):
        walk(g)
    return blocks, body is not None


def text_blocks(pages: list[str]) -> list[dict]:
    """PDF text → paragraphs. Lines that repeat on most pages (running heads, page
    numbers) go; a line ending a sentence clearly short of full width ends a paragraph.
    ponytail: works on line lengths, so tables come out as loose lines; a layout-aware
    extractor is the upgrade if real papers read badly."""
    shape = lambda line: re.sub(r"\d+", "#", line.strip())
    seen = Counter(s for page in pages for s in {shape(x) for x in page.splitlines()})
    lines = [(n, x.strip()) for n, page in enumerate(pages, 1) for x in page.splitlines()
             if x.strip() and not (shape(x) == "#" and len(pages) > 1) and not (len(pages) > 3 and seen[shape(x)] > max(2, len(pages) * .3))]
    widths = sorted(len(x) for _, x in lines)
    full = widths[int(len(widths) * .7)] if widths else 0
    heading = re.compile(r"(\d+(\.\d+)*\.?\s+)?[A-Z一-鿿][^.。!?]{2,70}")
    section = {"abstract", "summary", "introduction", "background", "methods", "materials and methods", "results", "discussion",
               "conclusion", "conclusions", "references", "摘要", "引言", "方法", "结果", "讨论", "结论", "参考文献"}
    blocks: list[dict] = []
    buf, page, ended = "", 1, True
    multi = len(pages) > 1
    whole = " ".join(pages).lower()

    def flush(kind: str = "p") -> None:
        nonlocal buf
        if buf:
            blocks.append({"kind": kind, "text": buf, **({"page": page} if multi else {})})
        buf = ""

    for i, (n, line) in enumerate(lines):
        nxt = lines[i + 1][1] if i + 1 < len(lines) else ""
        if re.sub(r"^[\d.\s]+", "", line).lower() in section and not line[0].islower():
            flush(); page, buf, ended = n, line, True; flush("h")
            continue
        if re.match(r"(Fig|Figure|Table)\.? ?\d+[.:] ", line):
            flush()
        if ended and len(line) < full * .7 and heading.fullmatch(line) and nxt[:1].isupper() and len(nxt) > full * .6 and not line.endswith((",", ";", "-")):
            flush(); page, buf = n, line; flush("h")
            continue
        if not buf:
            page = n
        elif re.search(r"[A-Za-z]-$", buf) and line[:1].islower():
            first, rest = re.findall(r"[A-Za-z-]+", buf)[-1], re.findall(r"[a-z]+", line)[0]
            if "-" not in first[:-1] and (first + rest).lower() not in whole:  # a real hyphen shows up unbroken elsewhere
                buf = buf[:-1]
        else:
            buf += " "
        buf += line
        ended = bool(re.search(r"[.!?。！？:：][\d,\]\[)”\"]*$", line)) and len(line) < full * .9
        if ended:
            flush()
    flush()
    return blocks


# ---------- uploaded PDF ----------

def read_pdf(client: httpx.Client, data: bytes, name: str) -> tuple[list[dict], dict | None, str]:
    """(blocks, metadata if its DOI resolves to this very paper, fallback title)."""
    from pypdf import PdfReader

    if b"%PDF-" not in data[:1024]:
        raise PaperError("这不是 PDF 文件。")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PaperError("这个 PDF 加了密码，打不开。")
        pages = [p.extract_text() or "" for p in reader.pages]
        title = str((reader.metadata and reader.metadata.title) or "").strip()
    except PaperError:
        raise
    except Exception as exc:  # pypdf raises many types on broken files
        raise PaperError(f"这个 PDF 读不出来，文件可能坏了（{type(exc).__name__}）。") from exc
    if sum(map(len, pages)) < 500:
        raise PaperError("这个 PDF 里没有能读的文字，可能是扫描的图片。")
    opening = norm(" ".join(pages[:2]))
    if len(norm(title)) < 15 or norm(title) not in opening:
        title = re.sub(r"\.pdf$", "", name, flags=re.I).strip() or "没有题目的 PDF"
    meta = None
    if found := parse_identifier(" ".join(" ".join(pages[:2]).split())):
        try:
            hit = lookup(client, *found)
            if norm(re.sub(r"<[^>]+>", "", hit["title"]))[:60] in opening:  # the first DOI may be a cited paper's
                meta = hit
        except PaperError:
            pass  # the text is what matters; the title falls back to the file's own
    return text_blocks(pages), meta, title
