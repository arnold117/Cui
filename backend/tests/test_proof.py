from cui.proof import derive, quote_level, upsert

PAPER = {"title": "Resting-state fMRI in depression", "abstract": "We trained a support-vector machine on 40 patients."}


def test_quote_must_be_in_the_text():
    full = "Methods\nPatients were scanned at rest;\n classification used a linear SVM."
    assert quote_level(PAPER, full, "scanned at rest; classification used a linear SVM") == "fulltext"
    assert quote_level(PAPER, None, "support-vector machine on 40 patients") == "abstract"
    assert quote_level(PAPER, full, "classification used a deep neural network") is None
    assert quote_level(PAPER, full, "SVM") is None  # too short to be evidence


def test_dedupe_merges_on_doi():
    papers: dict = {}
    a = upsert(papers, {"title": "A", "doi": "10.1/X", "abstract": ""})
    b = upsert(papers, {"title": "A (preprint)", "doi": "https://doi.org/10.1/x", "abstract": "text", "pmid": "7"})
    assert a == b and papers[a]["abstract"] == "text" and papers[a]["pmid"] == "7"


def test_conclusion_is_derived_from_ledger():
    q = {"dims": ["rs-fMRI", "ML", "MDD"]}
    papers = {"p1": {}, "p2": {}, "p3": {}, "p4": {}}

    def j(pid, dim, verdict, level="fulltext"):
        return {"type": "judgment", "pid": pid, "dim": dim, "verdict": verdict, "level": level}

    evts = [
        j("p1", 0, "covered"), j("p1", 1, "covered"), j("p1", 2, "not_covered"),
        j("p2", 0, "covered", "abstract"),
        {"type": "screen", "pids": ["p3"]},
        {"type": "search", "status": "failed"}, {"type": "search", "status": "ok"},
    ]
    c = derive(q, papers, evts)
    assert c["verdict"] == "not_found_within_bounds"
    assert [r["pid"] for r in c["nearest"]] == ["p1", "p2"] and c["nearest"][1]["abstract_only"]
    assert c["unreviewed"] == ["p4"] and len(c["failed_searches"]) == 1

    c = derive(q, papers, evts + [j("p1", 2, "covered")])  # a later judgment overrides
    assert c["verdict"] == "done_before" and c["full"][0]["pid"] == "p1"
