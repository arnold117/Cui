"""Flow, step 1: read one paper, ask about a word, write one judgment.

Pure logic only (no LLM, no HTTP): what the user's line means, where it belongs
in the paper, and the notes/answers derived from the event stream.
A block is ``{"kind": h|p|caption|table|gap, "text": str, "page"?: int}``;
every place in a paper is (block index, start, end) into ``text``.
Tables put cells on tabs and rows on newlines.
"""
from __future__ import annotations

import re

from cui.proof import norm
from cui.research_universe.domain.events import FlowAnchor, FlowStepUndonePayload

MIN_QUOTE = 20  # letters/digits; same floor as proof.quote_level

# ---------- what did the user say ----------

COMMANDS = {"撤回": "undo", "退一步": "undo", "你怎么看": "view", "你怎么看呢": "view", "哪部分有人做过": "polish", "有人反对吗": "oppose",
            "有没有人反对": "oppose", "先放着": "pause", "再问我一个": "ask_me", "回到原文": "read",
            "连起来看看": "weave", "连起来看": "weave", "连起来": "weave", "连线": "weave", "摆在一起看": "weave",
            "排成开题提纲": "outline", "排成提纲": "outline", "排提纲": "outline", "开题提纲": "outline", "提纲": "outline"}
NOT_BUILT = re.compile(r"(仔细查|回到.+那句)[。.？?！!]*")
# Only an outright request looks for papers; everything else stays the user's words.
MORE = re.compile(r"(再来|再找|再给|多来|多找)(我)?(几|两|三|一些|些|点)(篇|点|些)?(论文|文章|文献)?[。.！!]*")
_SOME = r"(几|两|三|一些|些|点|一下|一点)"
FIND = re.compile(rf"^(帮我|请|去)*(再)?(找|搜)({_SOME}|[二四五六\d]+篇|关于|讲).*(篇|论文|文章|文献|综述)"
                  rf"|[，,。；;\s？?](请|帮我)*(再)?(找|搜){_SOME}(篇|些)?(论文|文章|文献|来?看看|看)?[。.！!]*$"
                  r"|^有没有(关于|讲|研究).+的(论文|文章|文献|研究|综述)[吗呢]?[。.？?！!]*$")
_ASKING = re.compile(rf"^(请|帮我|去)*(再)?(找|搜){_SOME}?(篇|些)?(关于|讲)?|^有没有(关于|讲|研究)|[，,。；;\s？?]*(请|帮我)*(再)?(找|搜){_SOME}(篇|些)?(论文|文章|文献|来?看看|看)?[。.！!]*$|的?(论文|文章|文献)[吗呢]?[。.？?！!]*$|的研究[吗呢]?[。.？?！!]*$")
NEW_THING = re.compile(r"\s*新开一件(事)?\s*[:：]\s*(.*)", re.S)
QUESTION = re.compile(
    r"[?？]$"
    r"|(吗|呢|是什么|什么意思|指什么|是啥|啥意思|怎么算的?|怎么测的?|为什么|为何|有哪些|是多少|有多少)[。.！!]*$"
    r"|^(什么是|什么叫|为什么|请问|解释一下)"
    r"|^(what|why|how|which|who)\b", re.I)
ABOUT_A_WORD = re.compile(r"(是什么|什么意思|指什么|是啥|啥意思)[。.！!?？]*$|^(什么是|什么叫|解释一下)")  # the rest may be a reply that ends in 吗


def classify(text: str) -> tuple[str, str]:
    """(action, remainder). Anything unrecognised is the user's own words: record it."""
    t = text.strip()
    if action := COMMANDS.get(t.rstrip("。.？?！!")):
        return action, ""
    if m := re.match(r"改成\s*[:：]", t):
        return "revise", t[m.end():].strip()
    if NOT_BUILT.fullmatch(t):
        return "not_built", ""
    if MORE.fullmatch(t):
        return "more", ""
    if FIND.search(t):
        return "find", topic_of(t)
    return ("question" if QUESTION.search(t) else "note"), ""


def topic_of(text: str) -> str:
    """The topic without 「找几篇」 and the like; empty if that was all."""
    t = text.strip()
    while (short := _ASKING.sub("", t).strip(" ，,。")) != t:
        t = short
    return "" if re.fullmatch(r"(关于)?(这|那|它)(个|些|方面|件事|篇)?", t) else t  # 「有没有关于这个的论文」: which one?


ASIDE = re.compile(r"\s*(?:对了[，,]\s*)?([\w \-]{2,12}?)(?:那边|那件事?|那头)\s*[，,：:；;]\s*\S")
# 「学校那边，数据要不到」 is about a place or people, whatever the other thing is called
# ponytail: a short list; a name that slips through is still said out loud and can be taken back
SOMEWHERE = re.compile(r".*(学校|医院|公司|单位|家里?|老师|导师|同学|学生|病人|患者|医生|护士|实验室|课题组|组里|这|那|他们?|她们?|它们?|我们?|你们?|别人|国内|国外|美国|中国|左|右|上|下|前|后|里)")


def other_thing(text: str, here: str, others: dict[str, str]) -> tuple[str, str] | None:
    """(thing, the name used) when the line opens by addressing exactly one other thing: 「睡眠那边，……」.
    ``here`` / ``others``: the words each thing goes by. Meaning is never guessed: a wrong move is worse than none."""
    if not (m := ASIDE.match(text)):
        return None
    name = m[1].strip()
    if SOMEWHERE.fullmatch(name):
        return None
    called = re.compile(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])")
    hits = [k for k, words in others.items() if called.search(words.lower())]
    return (hits[0], name) if len(hits) == 1 and not called.search(here.lower()) else None


def address(text: str) -> str:
    """「睡眠那边，」 at the start of a line that was put into another thing: not part of what it claims."""
    m = ASIDE.match(text)
    return text[: m.end() - 1] if m else ""


def _numbers(text: str) -> set[tuple[str, bool]]:
    """(number, is a percentage), written one way: 5,262 -> 5262, .58 -> 0.58"""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    return {(("0" + n if n[0] == "." else n), bool(pct)) for n, pct in re.findall(r"(\d+(?:\.\d+)?|(?<!\d)\.\d+)\s*(%|％|per ?cent)?", text)}


def made_up(text: str, *sources: str) -> list[str]:
    """Numbers in ``text`` that none of the sources contains. A percentage has to be one there too."""
    have = set().union(*map(_numbers, sources))
    bare = {n for n, _ in have}
    return [n for n, pct in _numbers(text) if ((n, True) not in have if pct else n not in bare)]


# ---------- places in the paper ----------

def locate(blocks: list[dict], quote: str) -> tuple[int, int, int] | None:
    """Where ``quote`` really is, ignoring case, spacing, hyphens and punctuation
    (same comparison as ``proof.norm``). Models join passages with "…": the first
    long enough piece counts. None = not in the paper, so it must not be shown."""
    for piece in re.split(r"\.{3,}|…+", quote):
        q = "".join(c for c in piece.lower() if c.isalnum())
        if len(q) < MIN_QUOTE:
            continue
        for i, b in enumerate(blocks):
            chars = [(low, at) for at, c in enumerate(b["text"]) for low in c.lower() if low.isalnum()]
            k = "".join(low for low, _ in chars).find(q)
            if k < 0:
                continue
            start, end = chars[k][1], chars[k + len(q) - 1][1] + 1
            while end < len(b["text"]) and b["text"][end] in ".。!！?？%)）]”\"":  # keep closing punctuation
                end += 1
            return i, start, end
    return None


def anchor(paper_id: str, blocks: list[dict], place: tuple[int, int, int] | None) -> FlowAnchor | None:
    if place is None:
        return None
    i, start, end = place
    return FlowAnchor(paper_id=paper_id, block=i, start=start, end=end, quote=blocks[i]["text"][start:end])


def uses(blocks: list[dict], term: str) -> list[tuple[int, int, int]]:
    """Every occurrence of ``term`` (any case, plural, line-break or hyphen between words)."""
    words = re.findall(r"\w+", term)
    if not words:
        return []
    pat = re.compile(r"(?<![A-Za-z0-9])" + r"[\s\-‐‑–]*".join(map(re.escape, words)) + r"(?:e?s)?(?![A-Za-z0-9])", re.I)
    return [(i, m.start(), m.end()) for i, b in enumerate(blocks) for m in pat.finditer(b["text"])]


def sentences(text: str) -> list[tuple[int, int]]:
    cuts = [0, *(m.end() for m in re.finditer(r"[.!?][)\]”\"]?\s+(?=[A-Z0-9(\[“\"])|[。！？]", text)), len(text)]
    return [(a, b - (len(text[a:b]) - len(text[a:b].rstrip()))) for a, b in zip(cuts, cuts[1:]) if text[a:b].strip()]


NEARBY = 8  # blocks; about one screen past what is visible


def guess(blocks: list[dict], text: str, first: int, last: int, focus: int) -> tuple[int, int, int]:
    """Best sentence on screen (else just off it) for an unanchored note: most shared numbers /
    Latin words, ties go to what the note mentions first. Nothing shared = the paragraph being read.
    ponytail: no meaning match, so a Chinese-only note lands on the current paragraph."""
    tokens = list(dict.fromkeys(re.findall(r"\d+(?:\.\d+)?%?|[A-Za-z][A-Za-z\-]{2,}", re.sub(r"https?://\S+", "", text))))
    for margin in (0, NEARBY):
        best, best_score = (focus, 0, 0), (0, 0)
        for i in range(max(first - margin, 0), min(last + margin, len(blocks) - 1) + 1):
            for a, b in sentences(blocks[i]["text"]) if blocks[i]["kind"] in ("p", "caption") else []:
                hits = [k for k, tok in enumerate(tokens)
                        if re.search(rf"(?<![\w.]){re.escape(tok)}(?![\w]|\.\d)", blocks[i]["text"][a:b], re.I)]
                score = (len(hits), -hits[0]) if hits else (0, 0)
                if score > best_score:
                    best, best_score = (i, a, b), score
        if best_score > (0, 0):
            break
    return best


# ---------- state from events ----------

UNDOABLE = ("flow_note_written", "flow_question_answered", "flow_probe_answered")


def _place(a: dict | None, paper_id: str, blocks: list[dict]) -> tuple[dict | None, bool]:
    """Anchor against the text now shown; (anchor, lost). The text changes when a PDF replaces an abstract."""
    if a is None or a["paper_id"] == paper_id:
        return a, False
    label = re.sub(r"^\s*[A-Z][A-Za-z ]{2,30}[:：]\s*", "", a["quote"])  # abstracts from indexes carry "OBJECTIVES:"; a paper's text has it as a heading
    hit = anchor(paper_id, blocks, locate(blocks, a["quote"]) or locate(blocks, label))
    return (hit.model_dump(), False) if hit else ({**a, "paper_id": paper_id, "block": 0, "start": 0, "end": 0}, True)


def flow_events(events: list, workspace_id: str) -> list:
    """This thing's events, and the lines said here that were put into another thing."""
    return [e for e in events if e.event_type.startswith("flow_") and workspace_id in (e.payload["workspace_id"], e.payload.get("said_in"))]


def things(events: list) -> dict[str, list]:
    """Every thing that has a paper or a search, with its events."""
    out: dict[str, list] = {}
    for e in events:
        if e.event_type.startswith("flow_"):
            for w in dict.fromkeys((e.payload["workspace_id"], e.payload.get("said_in") or e.payload["workspace_id"])):
                out.setdefault(w, []).append(e)
    return {w: mine for w, mine in out.items() if any(e.event_type in ("flow_paper_opened", "flow_search_asked") for e in mine)}


def topic(mine: list) -> str | None:
    """What the user first said they wanted to read about; None when the thing began with a paper."""
    return next((e.payload["topic"] for e in mine if e.event_type == "flow_search_asked"), None)


def called(mine: list) -> str:
    """The words a thing goes by: what was searched for and its papers' titles, never the user's sentences."""
    return "\n".join(e.payload["topic"] if e.event_type == "flow_search_asked" else e.payload["title"]
                     for e in mine if e.event_type in ("flow_search_asked", "flow_paper_opened"))


def taken_back(mine: list, step_id: str, undone: bool = True) -> FlowStepUndonePayload | None:
    """Undoing a step belongs to the thing the step belongs to, and shows in the one it was said in."""
    step = next((e for e in mine if e.id == step_id and e.event_type in (*UNDOABLE, "flow_search_asked", "flow_link_written", "flow_pair_dismissed", "flow_outline_moved")), None)
    return step and FlowStepUndonePayload(workspace_id=step.payload["workspace_id"], step_id=step_id, undone=undone, said_in=step.payload.get("said_in"))


FIRST = "first"  # the paper of a thing from when a thing held only one


def papers_in(mine: list) -> dict[str, dict]:
    """ref -> that paper as last opened, in the order they came in. ``ids``: every text it had (a PDF replaces an abstract)."""
    out: dict[str, dict] = {}
    for e in mine:
        if e.event_type == "flow_paper_opened":
            ref = e.payload.get("key") or FIRST
            out[ref] = {"missing_reason": None, **e.payload, "ref": ref, "ids": out.get(ref, {}).get("ids", set()) | {e.payload["paper_id"]}}
    return out


def last_opened(mine: list) -> str | None:
    return next((e.payload.get("key") or FIRST for e in reversed(mine) if e.event_type == "flow_paper_opened"), None)


def same_paper(papers: dict[str, dict], key: str, title: str) -> dict | None:
    """The paper of this thing that this is, however it was opened. Things from before have no key, so titles count too."""
    return papers.get(key) or next((p for p in papers.values() if len(norm(title)) >= 15 and norm(p["title"]) == norm(title)), None)


def undone_steps(mine: list) -> set[str]:
    state = {e.payload["step_id"]: e.payload["undone"] for e in mine if e.event_type == "flow_step_undone"}
    return {step for step, undone in state.items() if undone}


SHOWN = 3


def searches(mine: list) -> list[dict]:
    """Every search with the papers offered so far: three for each time of asking. ``pending`` = still to be looked for."""
    undone, out, offered = undone_steps(mine), {}, set()
    opened: dict[str, dict] = {}

    def fill(s: dict) -> None:
        while len(s["papers"]) < s["want"] and s["pool"]:
            p = s["pool"].pop(0)
            if p["key"] not in offered and not same_paper(opened, p["key"], p["title"]):
                offered.add(p["key"]); s["papers"].append(p)

    for i, e in enumerate(mine):
        p = e.payload
        if e.event_type == "flow_paper_opened":
            opened = papers_in(mine[: i + 1])
        elif e.event_type == "flow_search_asked" and e.id not in undone:
            s = out.pop(p["search_id"], None) or {"id": p["search_id"], "topic": p["topic"], "want": 0, "papers": [], "pool": [], "queries": [], "failures": []}
            out[s["id"]] = s  # last asked goes last
            s["want"] += SHOWN; s["looked"] = False
            fill(s)
        elif e.event_type == "flow_papers_found" and p["search_id"] in out:
            s = out[p["search_id"]]
            s["pool"] += p["papers"]; s["queries"] += p["queries"]; s["failures"] = p["failures"]; s["looked"] = True
            fill(s)
    for s in out.values():
        few = len(s["papers"]) < s["want"]
        s |= {"pending": few and not s["looked"], "short": few and s["looked"]}
    return list(out.values())


def fold(mine: list, workspace_id: str) -> tuple[list[dict], list[dict], list[tuple[str, str | None]]]:
    """(notes, answers, steps) of the whole thing, places as they were written. A step = (event, the note or answer it changed)."""
    undone = undone_steps(mine)
    found: dict[str, dict] = {"check": {}, "against": {}}  # by note and wording
    paused = {e.payload["note_id"]: e.payload["paused"] for e in mine if e.event_type == "flow_probe_paused"}
    probes: dict[str, dict] = {}
    notes: dict[str, dict] = {}
    answers: list[dict] = []
    steps: list[tuple[str, str | None]] = []
    for e in mine:
        p = e.payload
        for kind, event_type in (("check", "flow_note_checked"), ("against", "flow_note_opposed")):
            if e.event_type == event_type:
                found[kind][p["note_id"], p["text"]] = p[kind]
        if e.event_type == "flow_probe_asked":
            probes[p["probe_id"]] = {"id": p["probe_id"], "note_id": p["note_id"], "text": p["text"], "question": p["question"], "seen": p["seen"],
                                     "answer": None, "answer_step": None, "after": p["after"]}
        if e.event_type not in UNDOABLE or e.id in undone:
            continue
        if p["workspace_id"] != workspace_id:  # said here, kept in another thing
            steps.append((e.id, None))
            continue
        steps.append((e.id, p.get("note_id") or p.get("answer_id")))
        if e.event_type == "flow_probe_answered":
            probes[p["probe_id"]] |= {"answer": p["text"], "answer_step": e.id}
        elif e.event_type == "flow_note_written":
            old = notes.pop(p["note_id"], None)  # re-insert: dict order = last touched
            reworded = old is not None and old["text"] != p["text"]
            history = [] if old is None else old["history"] + ([{"text": old["text"], "seen": [s["cite"] for s in p.get("because", [])]}] if reworded else [])
            notes[p["note_id"]] = {"id": p["note_id"], "text": p["text"], "anchor": p["anchor"], "guessed": p["guessed"], "lost": False,
                                   "history": history, "reworded_step": e.id if reworded else old and old["reworded_step"],
                                   "at": e.occurred_at, "cited": p["anchor"]["quote"] if p["anchor"] else ""}
        else:
            answers.append({**p, "id": p["answer_id"], "at": e.occurred_at})
    for n in notes.values():
        results = lambda text: {kind: by.get((n["id"], text)) for kind, by in found.items()}
        n |= results(n["text"]) | {"paused": paused.get(n["id"], False), "before": None}
        # a question that followed up on a reply goes when that reply is taken back
        n["probes"] = [p for p in probes.values() if p["note_id"] == n["id"] and (p["answer_step"] or p["after"] not in undone)]
        if n["check"] is None:  # the new wording is still being checked: what the old one had stays on screen
            n["before"] = next((r | {"text": h["text"]} for h in reversed(n["history"]) if (r := results(h["text"]))["check"]), None)
    return list(notes.values()), answers, steps


def thread(mine: list, workspace_id: str, paper: dict | None, blocks: list[dict]) -> dict:
    """What belongs on screen with ``paper``: its own notes and answers, and the notes that hang on no paper.
    ``written``: how many sentences the user has in the whole thing.
    ``last_step``: the last thing done here that can be undone; never one on a paper out of sight."""
    notes, answers, steps = fold(mine, workspace_id)
    written = len(notes)
    ids, pid = (paper["ids"], paper["paper_id"]) if paper else (set(), "")
    notes = [n for n in notes if n["anchor"] is None or n["anchor"]["paper_id"] in ids]
    answers = [a for a in answers if a["anchor"]["paper_id"] in ids]
    for n in notes:
        n["anchor"], n["lost"] = _place(n["anchor"], pid, blocks)
    for a in answers:
        quote, lost = _place(a["quote"], pid, blocks)
        usage_quote, usage_lost = _place(a["usage_quote"], pid, blocks)
        a |= {"uses": uses(blocks, a["term"]), "anchor": _place(a["anchor"], pid, blocks)[0], "quote": None if lost else quote,
              "quote_status": "unverified" if lost else a["quote_status"], "usage_quote": None if usage_lost else usage_quote}
    here = {x["id"] for x in (*notes, *answers)} | {None}
    return {"notes": notes, "answers": answers, "written": written, "last_step": next((step for step, item in reversed(steps) if item in here), None)}
