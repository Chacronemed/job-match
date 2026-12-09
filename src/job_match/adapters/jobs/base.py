from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum
from typing import Any, NamedTuple, Protocol

from job_match.domain.models import Job

RawItem = dict[str, Any]

# Adapters tag raw items with their own keys ("_jm_query", "_jm_region") to say which query
# returned them. They are ours, not the source's: the same offer found by two keywords must
# compare equal, so they are dropped before the payload is stored.
ANNOTATION_PREFIX = "_jm_"


def source_payload(raw: RawItem) -> RawItem:
    """The item as the source sent it, without the adapter's annotations."""
    if not isinstance(raw, dict):
        return raw
    return {k: v for k, v in raw.items() if not str(k).startswith(ANNOTATION_PREFIX)}


class OfferStatus(StrEnum):
    """What a source answers when asked whether a stored offer is still online.

    UNKNOWN covers every answer that is not a clear yes or no (network error, 5xx, 429
    after the retries, a refused request): the caller must change nothing on UNKNOWN.
    """

    OPEN = "OPEN"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"
    # The source chose not to ask today (a board read once a week, a call cap reached, an
    # anti-robot answer already counted once): nothing to change, and not an error.
    NOT_ASKED = "NOT_ASKED"


class HealthStatus(StrEnum):
    """What a source, or one board of it, did in one run (`pipelines/health.py`). The
    values are stored in the run summary and keyed on by the page."""

    OK = "ok"                    # answered; an empty answer is an answer
    DEGRADED = "degraded"        # answered in part: some requests or boards failed
    BLOCKED = "blocked"          # access refused: 401 / 403, an anti-robot page
    LIMITED = "limited"          # a quota or a call cap cut the read short
    UNAVAILABLE = "unavailable"  # no usable answer
    SKIPPED = "skipped"          # not read this run, on purpose (frequency, not enabled)
    UNKNOWN = "unknown"          # nothing stored says what happened


class RequestStats(NamedTuple):
    """How many HTTP requests a source made this run and how many failed.

    A failure is a request that got no usable answer: 5xx after the client's retries, a
    timeout, a transport error, a refused token. A clear negative (404 on a board, 204 on
    an offer) is an answer, not a failure. The outage guard (ADR 0027) reads the ratio.
    """

    attempted: int = 0
    failed: int = 0

    @property
    def failure_ratio(self) -> float | None:
        return self.failed / self.attempted if self.attempted else None


class QueryStat(NamedTuple):
    """One source query and how many items it returned. Aggregates only, never job content."""

    query: str        # keyword, ROME code, or "no-filter"
    area: str         # department code (France Travail) or region name (Jooble, Adzuna)
    fetched: int      # items actually yielded by this query
    available: int | None  # items the source said exist (None when unknown)
    source: str = ""  # source name, so a multi-source run can group its stats


class JobSource(Protocol):
    """A job source.

    `api_calls_count`, `query_stats`, `request_stats` and `check_offer` are optional: the
    pipeline reads them with `getattr` so a source (or a test fake) can leave them out.
    `request_stats -> RequestStats` feeds the outage guard (ADR 0027) and the health status.
    `health_note -> (HealthStatus, reason) | None` names what the counters cannot: access
    refused (`BLOCKED`), a quota reached (`LIMITED`). A source made of named boards may
    expose `board_health -> list[dict]`, one `{board, company, status, reason, listed,
    fetched}` per board (`HealthStatus`). A source without
    `check_offer(source_job_id) -> OfferStatus` never has its stored offers re-checked;
    only the posting-age cut-off hides them.
    """

    name: str

    def fetch(self, since: datetime | None = None) -> Iterable[RawItem]: ...

    def to_job(self, raw: RawItem) -> Job: ...
