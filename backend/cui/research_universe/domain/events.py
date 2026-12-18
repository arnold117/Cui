"""Typed native Research Universe events and Slice 1 catalogue."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal, TypeAlias
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WorkspaceCreatedPayload(Payload):
    workspace_id: str
    initial_question_version_id: str
    initial_question_text: str
    user_position: Literal["exploring"] = "exploring"


class ExplorationNoteSavedPayload(Payload):
    note_id: str
    note_revision_id: str
    workspace_id: str
    text: str
    author: Literal["user"] = "user"


class ExplorationAnchorCreatedPayload(Payload):
    anchor_id: str
    workspace_id: str
    note_id: str
    note_revision_id: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    selected_text: str
    author: Literal["user"] = "user"


class ClaimCreatedPayload(Payload):
    claim_id: str
    origin_workspace_id: str
    claim_version_id: str
    claim_text: str
    author: Literal["user"] = "user"
    kind: Literal["consensus", "division", "vacancy"] | None = None  # 对话第 3 步的断言类型;自写=空
    origin_gap_id: str | None = None  # 由哪个已确认 gap 转出(只链接,不改 gap 状态)


class ReviewRoundStartedPayload(Payload):
    round_id: str
    workspace_id: str
    question_version_id: str
    question_text: str
    claim_id: str
    claim_version_id: str
    claim_text: str


class ChallengeCreatedPayload(Payload):
    challenge_id: str
    round_id: str
    claim_id: str
    claim_version_id: str
    claim_text: str
    attack_surface: str
    why_it_matters: str
    self_check_method: str
    generator_kind: Literal["system", "user"]
    prompt_version: str
    model_identifier: str | None
    basis_refs: list[str]
    uncertainty: str
    title: str | None = None  # #32 列表短标题(仅展示);旧事件无此键 = None,不回填


class ParkReleasedPayload(Payload):
    release_id: str
    capture_id: str
    workspace_id: str
    provisional_role: Literal["trigger_question", "exploration_context", "material_lead", "unnamed"]


class ClaimForgedFromCapturePayload(Payload):
    provenance_id: str
    claim_id: str
    capture_id: str
    release_id: str
    workspace_id: str
    author: Literal["user"] = "user"


class ChallengeAnsweredPayload(Payload):
    challenge_id: str
    round_id: str
    claim_id: str
    answer_version_id: str
    answer_text: str = Field(min_length=1)
    author: Literal["user"] = "user"
    provisional_anchor_refs: list[str] = Field(default_factory=list)


class ChallengeDeferredPayload(Payload):
    challenge_id: str
    round_id: str
    claim_id: str
    reason: str = Field(min_length=1)
    condition: str = Field(min_length=1)


class ChallengeWithdrawnPayload(Payload):
    challenge_id: str
    round_id: str
    claim_id: str
    reason: str = Field(min_length=1)


class VerdictConfirmedPayload(Payload):
    round_id: str
    workspace_id: str
    claim_id: str
    verdict_type: Literal["survived", "refuted", "not_worth", "boundary", "circumstantial"]
    user_reason: str = Field(min_length=1)
    revival_condition: str | None = None

    @model_validator(mode="after")
    def _revival_condition_rule(self) -> "VerdictConfirmedPayload":
        if self.verdict_type == "circumstantial":
            if not self.revival_condition or not self.revival_condition.strip():
                raise ValueError("circumstantial verdict requires a non-empty revival_condition")
        elif self.revival_condition is not None:
            raise ValueError("revival_condition is only valid for circumstantial verdicts")
        return self


class MaterialAddedPayload(Payload):
    material_id: str
    workspace_id: str
    excerpt: str = Field(min_length=1)
    source_locator: str | None = None
    parse_status: Literal["parsed", "failed"]
    purpose: Literal["evidence", "reference"]
    author: Literal["user"] = "user"
    content_scope: Literal["full", "abstract"] = "full"  # 外部捕获快照只有摘要


class EvidenceRelationProposedPayload(Payload):
    candidate_id: str
    round_id: str
    workspace_id: str
    claim_id: str
    claim_version_id: str
    claim_text: str
    material_id: str
    material_excerpt: str
    material_source_locator: str | None = None
    relation: Literal["supports", "contradicts", "silent", "cannot_assess"]
    uncertainty: str | None = None
    generator_kind: Literal["user", "system"] = "user"
    prompt_version: str | None = None
    model_identifier: str | None = None
    basis_refs: list[str] = Field(default_factory=list)
    # Slice 6: LLM-generated candidates carry the model's 为何 (rationale) and
    # 证据高亮 (evidence_highlight).  Optional so Slice 4 stored events (without
    # these fields) still validate; schema version is intentionally NOT bumped.
    rationale: str | None = None
    evidence_highlight: str | None = None
    author: Literal["user"] = "user"


class EvidenceRelationConfirmedPayload(Payload):
    candidate_id: str
    round_id: str
    claim_id: str
    relation: Literal["supports", "contradicts", "silent", "cannot_assess"]
    user_reason: str | None = None


class EvidenceRelationCorrectedPayload(Payload):
    candidate_id: str
    round_id: str
    claim_id: str
    prior_relation: Literal["supports", "contradicts", "silent", "cannot_assess"]
    corrected_relation: Literal["supports", "contradicts", "silent", "cannot_assess"]
    user_reason: str | None = None


class EvidenceRelationRejectedPayload(Payload):
    candidate_id: str
    round_id: str
    claim_id: str
    user_reason: str | None = None


class EvidenceRelationWithdrawnPayload(Payload):
    candidate_id: str
    round_id: str
    claim_id: str
    user_reason: str | None = None


# --- slice1 S1.2: gap candidates (workspace-scoped, S20 shape) ----------------


class GapCandidateProposedPayload(Payload):
    """S20 shape: coverage statement + reproducible search record + invitation
    to counterexamples. The search record is captured at propose time from the
    corpus search endpoint (S1.1); gaps are user-authored until further slices.
    """
    gap_candidate_id: str
    workspace_id: str
    coverage_statement: str = Field(min_length=10)
    search_query: str = Field(min_length=1)
    search_scope: Literal["active", "legacy"] = "active"
    matched_locators: list[str] = Field(default_factory=list)
    searched_at: str | None = None
    counterexample_invitation: str = Field(min_length=1)
    generator_kind: Literal["user", "system"] = "user"
    author: Literal["user"] = "user"


class GapCandidateConfirmedPayload(Payload):
    gap_candidate_id: str
    workspace_id: str
    user_reason: str | None = None


class GapCandidateCorrectedPayload(Payload):
    gap_candidate_id: str
    workspace_id: str
    corrected_coverage_statement: str = Field(min_length=10)
    user_reason: str | None = None


class GapCandidateRejectedPayload(Payload):
    gap_candidate_id: str
    workspace_id: str
    user_reason: str | None = None


class GapCandidateWithdrawnPayload(Payload):
    gap_candidate_id: str
    workspace_id: str
    user_reason: str | None = None


# --- Slice 5: workspace crystallization / direction impact --------------------

WorkspacePosition: TypeAlias = Literal["exploring", "paused", "concluded", "branched", "absorbed"]
ConclusionType: TypeAlias = Literal["tentative_answer", "negated_path", "boundary", "key_unknown", "deferred", "split_or_turn"]


class WorkspacePausedPayload(Payload):
    workspace_id: str
    user_reason: str | None = None


class WorkspaceReopenedPayload(Payload):
    workspace_id: str
    user_reason: str | None = None


class WorkspaceConcludedPayload(Payload):
    workspace_id: str
    conclusion_id: str
    conclusion_type: ConclusionType
    conclusion_text: str = Field(min_length=1)
    user_reason: str | None = None
    basis_refs: list[str] = Field(default_factory=list)
    revival_condition: str | None = None
    new_user_position: Literal["concluded"] = "concluded"

    @model_validator(mode="after")
    def _revival_condition_rule(self) -> "WorkspaceConcludedPayload":
        if self.conclusion_type == "deferred":
            if not self.revival_condition or not self.revival_condition.strip():
                raise ValueError("deferred conclusion requires a non-empty revival_condition")
        elif self.revival_condition is not None:
            raise ValueError("revival_condition is only valid for deferred conclusions")
        return self


class WorkspaceBranchedPayload(Payload):
    workspace_id: str
    successor_workspace_id: str
    user_reason: str = Field(min_length=1)
    new_user_position: Literal["branched"] = "branched"


class WorkspaceAbsorbedPayload(Payload):
    workspace_id: str
    target_workspace_id: str
    user_reason: str = Field(min_length=1)
    new_user_position: Literal["absorbed"] = "absorbed"


class DirectionCreatedPayload(Payload):
    direction_id: str
    proposition_version_id: str
    proposition_text: str = Field(min_length=1)
    declared_status: Literal["active"] = "active"
    author: Literal["user"] = "user"


class DirectionStatusDeclaredPayload(Payload):
    direction_id: str
    status: Literal["active", "on_hold", "retired"]
    user_reason: str = Field(min_length=1)


class DirectionPropositionRephrasedPayload(Payload):
    direction_id: str
    prior_proposition_version_id: str
    prior_proposition_text: str
    new_proposition_version_id: str
    new_proposition_text: str | None = None
    change_type: Literal["clarify", "narrow_or_widen", "turning", "unnamed"]
    user_reason: str = Field(min_length=1)
    source_conclusion_ref: str | None = None

    @model_validator(mode="after")
    def _unnamed_rule(self) -> "DirectionPropositionRephrasedPayload":
        if self.change_type == "unnamed":
            if self.new_proposition_text is not None:
                raise ValueError("unnamed rephrase must carry an explicit null proposition")
        elif not self.new_proposition_text or not self.new_proposition_text.strip():
            raise ValueError("non-unnamed rephrase requires a non-empty proposition")
        return self


class WorkspaceDirectionAttachedPayload(Payload):
    direction_link_id: str
    workspace_id: str
    direction_id: str
    user_reason: str | None = None


class WorkspaceDirectionDetachedPayload(Payload):
    direction_link_id: str
    workspace_id: str
    direction_id: str
    user_reason: str | None = None


class WorkspaceCrystallizationAttachedPayload(Payload):
    crystallization_id: str
    direction_id: str
    workspace_id: str
    conclusion_id: str
    conclusion_text: str
    conclusion_type: ConclusionType
    user_reason: str | None = None


# --- Flow (读一篇，记一句): reading one paper inside a workspace -----------------

class FlowAnchor(Payload):
    """A place in one stored paper text. Empty ``quote`` = the whole block."""
    paper_id: str
    block: int = Field(ge=0)
    start: int = Field(default=0, ge=0)
    end: int = Field(default=0, ge=0)
    quote: str = ""


class FlowPaperOpenedPayload(Payload):
    """Metadata only; the text lives in ``flow_papers`` under ``paper_id``."""
    workspace_id: str
    paper_id: str
    title: str
    cite: str
    byline: str
    url: str | None = None
    scope: Literal["full", "part", "abstract"]  # part: a web search's copy of its text
    missing_reason: str | None = None
    key: str = ""  # which paper of the thing; "" = the one it began with, when a thing held only one


class FlowSeenQuote(Payload):
    """A sentence from another paper that was on screen."""
    cite: str
    url: str
    quote: str


OutlineRow: TypeAlias = Literal["background", "question", "open", "plan"]


class FlowNoteWrittenPayload(Payload):
    """Full state of one note; a later event with the same ``note_id`` rewords or moves it.
    ``because``: the quotes the user was looking at when rewording it. No ``anchor`` = hangs on no passage.
    ``said_in``: the thing that was in front when this line was put into another one.
    ``row``: the row of the outline it was written into."""
    workspace_id: str
    note_id: str
    text: str = Field(min_length=1)
    anchor: FlowAnchor | None
    guessed: bool
    said_in: str | None = None
    because: list[FlowSeenQuote] = []
    row: OutlineRow | None = None
    author: Literal["user"] = "user"


class FlowQuestionAnsweredPayload(Payload):
    workspace_id: str
    answer_id: str
    question: str
    anchor: FlowAnchor
    about: Literal["term", "other"]
    term: str
    quote: FlowAnchor | None
    quote_status: Literal["found", "absent", "unverified"]
    explanation: str
    usage: str
    usage_quote: FlowAnchor | None
    partial: bool
    author: Literal["cui"] = "cui"


class FlowCheckPaper(Payload):
    title: str
    cite: str
    authors: list[str]
    year: int | None
    doi: str | None
    url: str
    identified: bool
    seen: Literal["abstract", "part"]
    this_paper: bool  # the one being read


class FlowCheckQuote(FlowCheckPaper):
    relation: Literal["done_same", "done_opposite", "near"]
    quote: str
    diff: str


class FlowCheckWhole(FlowCheckPaper):
    opposite: bool


class FlowCheckSpan(Payload):
    text: str
    status: Literal["done", "done_opposite", "near", "not_found_quick", "search_failed"]
    papers: list[FlowCheckQuote]


class FlowCheckFailure(Payload):
    stage: Literal["search", "judge"]
    query: str
    reason: str


class FlowCheck(Payload):
    """Has anyone done this already? ``skipped`` = did not read like something papers can answer."""
    skipped: bool = False
    topic: str = ""
    spans: list[FlowCheckSpan] = []
    whole: list[FlowCheckWhole] = []
    all_spans_done: bool = False
    failures: list[FlowCheckFailure] = []


class FlowNoteCheckedPayload(Payload):
    """Belongs to one wording of one note: rewording needs a new check, undoing brings the old one back."""
    workspace_id: str
    note_id: str
    text: str
    check: FlowCheck


class FlowAgainst(Payload):
    """Papers whose result goes against the sentence; ``contrary`` is the claim that was searched."""
    contrary: str
    papers: list[FlowCheckQuote]
    failures: list[FlowCheckFailure]


class FlowNoteOpposedPayload(Payload):
    """Like a check, it belongs to one wording of one note."""
    workspace_id: str
    note_id: str
    text: str
    against: FlowAgainst


class FlowProbeAskedPayload(Payload):
    """Cui's one question about one wording, resting on one quote. ``after``: the answer it follows up on."""
    workspace_id: str
    note_id: str
    text: str
    probe_id: str
    question: str
    seen: FlowSeenQuote
    after: str | None = None
    author: Literal["cui"] = "cui"


class FlowProbeAnsweredPayload(Payload):
    """The user's reply, as typed. Not a note: never checked, never the last sentence on the home page."""
    workspace_id: str
    note_id: str
    probe_id: str
    text: str = Field(min_length=1)
    author: Literal["user"] = "user"


class FlowProbePausedPayload(Payload):
    """Set aside: no more questions about this note until the user asks for one."""
    workspace_id: str
    note_id: str
    paused: bool


class FlowStepUndonePayload(Payload):
    """Undo (or, with ``undone=False``, put back) one earlier note, answer or reply event."""
    workspace_id: str
    step_id: str
    undone: bool = True
    said_in: str | None = None  # copied from the step


class FlowSearchAskedPayload(Payload):
    """The user asked for papers. The same ``search_id`` again = three more. The first one can start a thing."""
    workspace_id: str
    search_id: str
    topic: str = Field(min_length=1)
    author: Literal["user"] = "user"


class FlowFoundPaper(Payload):
    """A real, identified paper. ``did`` rests on ``quote``, which is in the abstract (or the part that was read).
    Either may be empty: nothing is said that could not be checked."""
    key: str
    title: str
    cite: str
    byline: str
    url: str
    open_with: str  # DOI or PubMed id
    did: str
    quote: str
    seen: Literal["abstract", "part"]
    full: Literal["yes", "no", "unknown"]  # is the full text public
    note_id: str | None = None  # the user's sentence it speaks to
    note_text: str | None = None


class FlowSearchFailure(Payload):
    stage: Literal["search", "identify", "judge"]
    query: str
    reason: str


class FlowPapersFoundPayload(Payload):
    """All papers one look gave, best first; the page shows three at a time."""
    workspace_id: str
    search_id: str
    queries: list[str]
    papers: list[FlowFoundPaper]
    failures: list[FlowSearchFailure]


class FlowWording(Payload):
    note_id: str
    text: str


class FlowPairsGuessedPayload(Payload):
    """Cui guesses that two of the user's sentences may belong together; it does not say how. ``seen``: what it looked at."""
    workspace_id: str
    seen: list[FlowWording]
    pairs: list[tuple[str, str]]
    author: Literal["cui"] = "cui"


class FlowPairDismissedPayload(Payload):
    """「不是一回事」: this pair is never guessed again."""
    workspace_id: str
    a: str
    b: str


class FlowLinkWrittenPayload(Payload):
    """The user's words about two of their sentences, as typed. ``a_text`` / ``b_text``: how those stood at that moment.
    The same pair again = new words on the same line."""
    workspace_id: str
    a: str
    b: str
    text: str = Field(min_length=1)
    a_text: str
    b_text: str
    author: Literal["user"] = "user"


class FlowOutlineSortedPayload(Payload):
    """Cui's sorting, as note ids only. It places sentences that have no place yet and never moves one that has."""
    workspace_id: str
    seen: list[FlowWording]
    rows: dict[OutlineRow, list[str]]
    author: Literal["cui"] = "cui"


class FlowOutlineMovedPayload(Payload):
    """The user put a sentence into a row, before another one or at the end; no row = taken out."""
    workspace_id: str
    note_id: str
    row: OutlineRow | None
    before: str | None = None


Slice1Payload: TypeAlias = Annotated[
    WorkspaceCreatedPayload
    | ExplorationNoteSavedPayload
    | ExplorationAnchorCreatedPayload
    | ClaimCreatedPayload
    | ReviewRoundStartedPayload
    | ChallengeCreatedPayload
    | ParkReleasedPayload
    | ClaimForgedFromCapturePayload,
    Field(discriminator=None),
]

EVENT_PAYLOAD_TYPES: dict[tuple[str, int], type[Payload]] = {
    ("workspace_created", 1): WorkspaceCreatedPayload,
    ("exploration_note_saved", 1): ExplorationNoteSavedPayload,
    ("exploration_anchor_created", 1): ExplorationAnchorCreatedPayload,
    ("claim_created", 1): ClaimCreatedPayload,
    ("review_round_started", 1): ReviewRoundStartedPayload,
    ("challenge_created", 1): ChallengeCreatedPayload,
    ("park_released", 1): ParkReleasedPayload,
    ("claim_forged_from_capture", 1): ClaimForgedFromCapturePayload,
    ("challenge_answered", 1): ChallengeAnsweredPayload,
    ("challenge_deferred", 1): ChallengeDeferredPayload,
    ("challenge_withdrawn", 1): ChallengeWithdrawnPayload,
    ("verdict_confirmed", 1): VerdictConfirmedPayload,
    ("material_added", 1): MaterialAddedPayload,
    ("evidence_relation_proposed", 1): EvidenceRelationProposedPayload,
    ("evidence_relation_confirmed", 1): EvidenceRelationConfirmedPayload,
    ("evidence_relation_corrected", 1): EvidenceRelationCorrectedPayload,
    ("evidence_relation_rejected", 1): EvidenceRelationRejectedPayload,
    ("evidence_relation_withdrawn", 1): EvidenceRelationWithdrawnPayload,
    ("gap_candidate_proposed", 1): GapCandidateProposedPayload,
    ("gap_candidate_confirmed", 1): GapCandidateConfirmedPayload,
    ("gap_candidate_corrected", 1): GapCandidateCorrectedPayload,
    ("gap_candidate_rejected", 1): GapCandidateRejectedPayload,
    ("gap_candidate_withdrawn", 1): GapCandidateWithdrawnPayload,
    ("workspace_paused", 1): WorkspacePausedPayload,
    ("workspace_reopened", 1): WorkspaceReopenedPayload,
    ("workspace_concluded", 1): WorkspaceConcludedPayload,
    ("workspace_branched", 1): WorkspaceBranchedPayload,
    ("workspace_absorbed", 1): WorkspaceAbsorbedPayload,
    ("direction_created", 1): DirectionCreatedPayload,
    ("direction_status_declared", 1): DirectionStatusDeclaredPayload,
    ("direction_proposition_rephrased", 1): DirectionPropositionRephrasedPayload,
    ("workspace_direction_attached", 1): WorkspaceDirectionAttachedPayload,
    ("workspace_direction_detached", 1): WorkspaceDirectionDetachedPayload,
    ("workspace_crystallization_attached", 1): WorkspaceCrystallizationAttachedPayload,
    ("flow_paper_opened", 1): FlowPaperOpenedPayload,
    ("flow_note_written", 1): FlowNoteWrittenPayload,
    ("flow_question_answered", 1): FlowQuestionAnsweredPayload,
    ("flow_note_checked", 1): FlowNoteCheckedPayload,
    ("flow_note_opposed", 1): FlowNoteOpposedPayload,
    ("flow_probe_asked", 1): FlowProbeAskedPayload,
    ("flow_probe_answered", 1): FlowProbeAnsweredPayload,
    ("flow_probe_paused", 1): FlowProbePausedPayload,
    ("flow_step_undone", 1): FlowStepUndonePayload,
    ("flow_search_asked", 1): FlowSearchAskedPayload,
    ("flow_papers_found", 1): FlowPapersFoundPayload,
    ("flow_pairs_guessed", 1): FlowPairsGuessedPayload,
    ("flow_pair_dismissed", 1): FlowPairDismissedPayload,
    ("flow_link_written", 1): FlowLinkWrittenPayload,
    ("flow_outline_sorted", 1): FlowOutlineSortedPayload,
    ("flow_outline_moved", 1): FlowOutlineMovedPayload,
}


def validate_payload(event_type: str, schema_version: int, payload: dict[str, object]) -> Payload:
    """Validate an admitted event against its explicit catalogue version."""
    try:
        payload_type = EVENT_PAYLOAD_TYPES[(event_type, schema_version)]
    except KeyError as exc:
        raise ValueError(f"event type/version is not in the native catalogue: {event_type}@v{schema_version}") from exc
    return payload_type.model_validate(payload)


class NativeEvent(BaseModel):
    """Fully-addressed, replay-orderable native event envelope."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(default_factory=lambda: str(uuid4()))
    universe_id: str
    aggregate_type: str
    aggregate_id: str
    stream_id: str
    sequence: int
    commit_position: int
    commit_index: int
    event_type: str
    actor_kind: Literal["user", "system"]
    actor_id: str | None
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    payload: dict[str, object]
    causation_id: str | None = None
    correlation_id: str | None = None
    schema_version: int = 1

    def validated_payload(self) -> BaseModel:
        return validate_payload(self.event_type, self.schema_version, self.payload)


class PendingNativeEvent(BaseModel):
    """An event before stream and durable commit coordinates are assigned."""

    model_config = ConfigDict(frozen=True)

    event_type: str
    payload: dict[str, object]
    aggregate_type: str
    aggregate_id: str
    causation_id: str | None = None
    correlation_id: str | None = None
    schema_version: int = 1

    def validated_payload(self) -> BaseModel:
        return validate_payload(self.event_type, self.schema_version, self.payload)
