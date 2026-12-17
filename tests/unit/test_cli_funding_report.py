"""`job-match funding-report [--since 30d] [--format md|html] [--out PATH]`: reads the local DB,
writes into data/reports/, prints counts only (never a company name)."""
import argparse
from datetime import UTC, date, datetime

import pytest

from job_match.cli import _cmd_funding_report, main, parse_since
from job_match.domain.models import Article, Company, FundingEvent, Lead
from job_match.persistence.db import Database
from job_match.persistence.repositories import (
    ArticleRepository,
    CompanyRepository,
    FundingEventRepository,
    LeadRepository,
)

TODAY = datetime.now(UTC).replace(hour=6, minute=0, second=0, microsecond=0)


@pytest.fixture
def project(tmp_path, monkeypatch):
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "settings.yaml").write_text("dedup_window_days: 30\n", encoding="utf-8")
    (cfg / "companies.yaml").write_text(
        "companies:\n  - name: Nimbus Labs\n    careers_url: https://nimbus.example.test/jobs\n"
        "    sector: Cloud\n",
        encoding="utf-8",
    )
    (tmp_path / "data").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("JOB_MATCH_CONFIG_DIR", raising=False)
    monkeypatch.delenv("JOB_MATCH_DATA_DIR", raising=False)
    return tmp_path


def _seed(path) -> None:
    with Database(path=str(path)) as db:
        c = CompanyRepository(db.conn).upsert(Company(name="Nimbus Labs",
                                                      normalized_name="nimbus labs"))
        a = ArticleRepository(db.conn).save(Article(
            source="maddyness", url="https://news.example.test/nimbus", title="Nimbus lève",
            collected_at=TODAY, published_at=TODAY))
        e = FundingEventRepository(db.conn).upsert(FundingEvent(
            company_id=c.id, source="maddyness", article_url=a.url, article_id=a.id,
            collected_at=TODAY, amount=4e6, currency="EUR", round="seed",
            date=TODAY.date().isoformat(),
            evidence={"amount": "Nimbus Labs lève 4 M€.", "round": "en seed"}))
        LeadRepository(db.conn).upsert(Lead(company_id=c.id, funding_event_id=e.id,
                                            reason="fabricated", created_at=TODAY))


def _args(**kw):
    return argparse.Namespace(**{"since": None, "format": "md", "out": None, **kw})


def test_parse_since_accepts_days_and_dates_only():
    today = date(2026, 12, 17)
    assert parse_since(None, 30, today) == date(2026, 11, 17)
    assert parse_since("7d", 30, today) == date(2026, 12, 10)
    assert parse_since("2026-10-01", 30, today) == date(2026, 10, 1)
    for bad in ("0d", "-3d", "30", "hier"):
        with pytest.raises(ValueError):
            parse_since(bad, 30, today)


def test_writes_markdown_into_data_reports_and_prints_counts_only(project, capsys):
    _seed(project / "data" / "jobs.sqlite")
    _cmd_funding_report(_args())
    out = capsys.readouterr().out
    assert "1 raises, 1 leads (top 1, 0 to contact)" in out and "Nimbus" not in out
    files = list((project / "data" / "reports").glob("funding-report-*.md"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert "Montant : 4 M€ · Tour : Seed" in text
    assert "Secteur : Cloud" in text and "https://nimbus.example.test/jobs" in text


def test_html_format_and_explicit_out(project):
    _seed(project / "data" / "jobs.sqlite")
    _cmd_funding_report(_args(format="html", out="r/report.html", since="90d"))
    assert (project / "r" / "report.html").read_text(encoding="utf-8").startswith("<!DOCTYPE")


def test_a_bad_since_or_no_database_exits_1(project, capsys):
    with pytest.raises(SystemExit) as exc:
        _cmd_funding_report(_args(since="last week"))
    assert exc.value.code == 1 and "--since" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        _cmd_funding_report(_args())
    assert exc.value.code == 1 and "No database" in capsys.readouterr().err
    assert not (project / "data" / "jobs.sqlite").exists()


def test_the_subcommand_is_registered(project, monkeypatch):
    _seed(project / "data" / "jobs.sqlite")
    monkeypatch.setattr("sys.argv", ["job-match", "funding-report", "--since", "30d"])
    main()
    assert list((project / "data" / "reports").glob("*.md"))
