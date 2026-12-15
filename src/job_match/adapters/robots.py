"""robots.txt, read once per host and obeyed (ADR 0032).

The JSON-LD reader and `discover-ats` fetch pages a site serves to people (a sitemap, an
offer page, a careers page), so each host's robots.txt decides first: a path it disallows
for this client is never fetched, and its `Crawl-delay` slows the calls to that host.

Python's own reading of the file is used (`urllib.robotparser`), fed by the caller's
client, so the project's User-Agent, timeouts and request counting apply. The answer for a
robots.txt that cannot be read follows the same rule as `RobotFileParser.read`: 401 / 403
disallow everything; another 4xx (no file) allows everything; a network error or a 5xx
disallows everything for the run (the site is not answering: nothing to fetch anyway).
"""
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from job_match.adapters.http import DEFAULT_USER_AGENT

# (status, body): status None on a network error, body None when there is none.
Fetch = Callable[[str], tuple[int | None, str | None]]
AGENT = DEFAULT_USER_AGENT.split("/", 1)[0]  # "job-match": the product token robots.txt names


class Robots:
    def __init__(self, fetch: Fetch, user_agent: str = AGENT) -> None:
        self._fetch = fetch
        self._agent = user_agent
        self._parsers: dict[str, RobotFileParser] = {}

    def _parser(self, url: str) -> RobotFileParser:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        parser = self._parsers.get(origin)
        if parser is None:
            parser = RobotFileParser(origin + "/robots.txt")
            status, body = self._fetch(origin + "/robots.txt")
            if status == 200 and body is not None:
                parser.parse(body.splitlines())
            elif status in (401, 403) or status is None or status >= 500:
                parser.disallow_all = True
            else:
                parser.allow_all = True
            self._parsers[origin] = parser
        return parser

    def allowed(self, url: str) -> bool:
        return self._parser(url).can_fetch(self._agent, url)

    def crawl_delay(self, url: str) -> float | None:
        delay = self._parser(url).crawl_delay(self._agent)
        return float(delay) if delay is not None else None

    def sitemaps(self, url: str) -> list[str]:
        return list(self._parser(url).site_maps() or [])


__all__ = ["AGENT", "Robots"]
