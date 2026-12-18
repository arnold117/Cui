"""Paper text and uploaded PDFs, addressed by content. Events hold only the id."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import Engine, insert, select, update

from cui.research_universe.store.schema import flow_papers as t


class PaperStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save(self, blocks: list[dict], pdf: bytes | None = None) -> str:
        pid = hashlib.sha256(json.dumps(blocks, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        with self._engine.begin() as conn:
            if conn.execute(select(t.c.id).where(t.c.id == pid)).first() is None:
                conn.execute(insert(t).values(id=pid, blocks=blocks, pdf=pdf, created_at=datetime.now(timezone.utc)))
            elif pdf:
                conn.execute(update(t).where(t.c.id == pid).values(pdf=pdf))
        return pid

    def blocks(self, paper_id: str) -> list[dict]:
        with self._engine.connect() as conn:
            return conn.execute(select(t.c.blocks).where(t.c.id == paper_id)).scalar_one()

    def has_pdf(self, paper_id: str) -> bool:
        with self._engine.connect() as conn:
            return conn.execute(select(t.c.id).where(t.c.id == paper_id, t.c.pdf.is_not(None))).first() is not None

    def pdf(self, paper_id: str) -> bytes | None:
        with self._engine.connect() as conn:
            return conn.execute(select(t.c.pdf).where(t.c.id == paper_id)).scalar_one_or_none()
