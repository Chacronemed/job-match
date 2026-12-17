"""The funding report (funding/report.py): verified fields only, one raise per company, the
hiring signal from collected offers or the article's own words, never invented. Fabricated
companies and articles only."""
from datetime import UTC, date, datetime, timedelta

import pytest

from job_match.config.schema import (
    AtsBoard,
    FundingConfig,
    FundingReportConfig,
    LeadFilterConfig,
    RelevanceConfig,
    Settings,
    TargetCompany,
    TitleRelevanceConfig,
)
from job_match.domain.models import (
    Article,
    Company,
    ContractType,
    Eligibility,
    FundingEvent,
    Job,
    Lead,
    OpenJobTitle,
    WorkplaceType,
)
from job_match.funding.report import (
    DEVOPS,
    NONE,
    TECH,
    UNKNOWN,
    Careers,
    careers_index,
    format_html,
    format_markdown,
    hiring_signal,
    job_kind,
    load_report,
    round_label,
    verified_amount,
)
from job_match.normalization.company import normalize_company
from job_match.persistence.db import Database
from job_match.persistence.repositories import (
    ArticleRepository,
    CompanyRepository,
    FundingEventRepository,
    JobDuplicateRepository,
    JobRepository,
    LeadRepository,
)

NOW = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)
SINCE = date(2026, 11, 14)


def settings(top: int = 20) -> Settings:
    return Settings(
        title_relevance=TitleRelevanceConfig(
            core=["devops", "sre", "cloud", "platform"],
            near=["administrateur système", "data engineer"],
            off_domain=["commercial"],
        ),
        relevance=RelevanceConfig(dev_titles=["développeur", "developer", "fullstack"]),
        funding=FundingConfig(
            lead_filters=LeadFilterConfig(countries=["France"]),
            report=FundingReportConfig(top=top, tech_hiring_terms=["ingénieurs", "tech", "R&D"]),
        ),
    )


# -- pure rules ------------------------------------------------------------------------------


@pytest.mark.parametrize("title, kind", [
    ("Ingénieur DevOps (H/F)", DEVOPS),
    ("SRE confirmé", DEVOPS),
    ("Développeur React", TECH),
    ("Administrateur système Linux", TECH),
    ("Commercial grands comptes", None),
    ("Office manager", None),
])
def test_job_kind_reads_the_configured_title_families(title, kind):
    assert job_kind(title, settings()) == kind


def test_a_hiring_sentence_without_a_tech_word_is_no_signal():
    s = settings()
    assert hiring_signal("Quartz va recruter 15 commerciaux.", [], None, s).status == NONE
    tech = hiring_signal("Elle renforcera son équipe tech et R&D.", [], None, s)
    assert tech.status == TECH and tech.article_term == "tech"
    assert hiring_signal(None, [], None, s).status == NONE


def test_a_devops_offer_wins_and_a_careers_page_alone_is_no_signal():
    s = settings()
    jobs = [OpenJobTitle(1, "Développeur Python"), OpenJobTitle(1, "Ingénieur Cloud")]
    sig = hiring_signal(None, jobs, None, s)
    assert sig.status == DEVOPS and [j.title for j in sig.devops_jobs] == ["Ingénieur Cloud"]
    assert len(sig.tech_jobs) == 1
    only_page = hiring_signal(None, [], Careers("https://jobs.example.test", "lever"), s)
    assert only_page.status == NONE and only_page.ats == "lever"
    assert hiring_signal(None, [], Careers("javascript:alert(1)"), s).careers_url is None


def test_careers_index_reads_known_ats_only():
    targets = [
        TargetCompany("Orbit Data", "https://orbit.example.test/jobs", "lever",
                      ats_verified=False, sector="Data / IA"),
        TargetCompany("Kappa SAS", "https://kappa.example.test/careers", "teamtailor",
                      ats_verified=True),
    ]
    boards = [AtsBoard(company="Orbit Data", ats="ashby", slug="orbit")]
    idx = careers_index(targets, boards)
    assert idx[normalize_company("Orbit Data")] == Careers(
        "https://orbit.example.test/jobs", "ashby", "Data / IA")
    assert idx[normalize_company("Kappa")].ats == "teamtailor"  # « SAS » folded away


def test_amount_and_round_need_their_sentence():
    assert verified_amount(5e6, "EUR", {}) is None
    assert verified_amount(5e6, "EUR", {"amount": "lève 5 M€"}) == "5 M€"
    no_currency = verified_amount(5e6, None, {"amount": "lève 5 millions"})
    assert no_currency == "5 M (devise non communiquée)"
    assert round_label("series b") == "Série B" and round_label("pre-seed") == "Pre-seed"


# -- the whole report, from a fabricated DB --------------------------------------------------


def _job(sid, title, company, company_id, collected=NOW - timedelta(days=3)):
    return Job(
        source="ats", source_job_id=sid, title=title, company=company, location="Paris",
        workplace_type=WorkplaceType.HYBRID, contract_type=ContractType.CDI,
        description="fabricated", url=f"https://jobs.example.test/{sid}",
        collected_at=collected, company_id=company_id, eligibility=Eligibility.ELIGIBLE,
    )


def _seed(db: Database) -> None:
    conn = db.conn
    companies = CompanyRepository(conn)
    articles = ArticleRepository(conn)
    events = FundingEventRepository(conn)
    leads = LeadRepository(conn)
    jobs = JobRepository(conn)

    def company(name):
        return companies.upsert(Company(name=name, normalized_name=normalize_company(name)))

    def raise_(c, slug, day, *, lead=None, **kw):
        when = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
        a = articles.save(Article(source="maddyness", url=f"https://news.example.test/{slug}",
                                  title=kw.pop("title", f"{c.name} lève des fonds"),
                                  collected_at=when, published_at=when))
        e = events.upsert(FundingEvent(company_id=c.id, source="maddyness", article_url=a.url,
                                       article_id=a.id, collected_at=when,
                                       date=day.isoformat(), **kw))
        if lead:
            leads.upsert(Lead(company_id=c.id, funding_event_id=e.id, reason="fabricated",
                              created_at=when, priority=lead))
        return e

    nimbus = company("Nimbus Labs")
    raise_(nimbus, "nimbus", date(2026, 12, 1), lead="high", amount=5e6, currency="EUR",
           round="seed", investors=("Fonds Alpha",), recruiting_signal="recruter 20 ingénieurs",
           title="Nimbus [lève] | 5 M€",
           evidence={"amount": "Nimbus Labs lève 5 millions d'euros en seed.",
                     "round": "Nimbus Labs lève 5 millions d'euros en seed.",
                     "investors": "Le tour est mené par Fonds Alpha.",
                     "hiring": "Nimbus Labs veut recruter 20 ingénieurs."})
    # The same raise seen by a second feed: one raise, no second lead.
    raise_(nimbus, "nimbus-bis", date(2026, 12, 2), amount=5e6, currency="EUR",
           evidence={"company": "Nimbus Labs annonce un tour."})
    jobs.save(_job("n1", "Ingénieur DevOps", "Nimbus Labs", nimbus.id))
    jobs.save(_job("n2", "Développeur Python", "Nimbus Labs", nimbus.id))

    orbit = company("Orbit Data")
    raise_(orbit, "orbit", date(2026, 11, 20), lead="normal", amount=3e6, currency="EUR",
           round="series a", investors=("Fonds Beta",),
           evidence={"round": "Orbit Data boucle sa série A.",
                     "company": "Orbit Data boucle sa série A."})
    jobs.save(_job("o1", "Développeur backend", "Orbit Data", orbit.id))
    dup = jobs.save(_job("o2", "Ingénieur DevOps", "Orbit Data", orbit.id))
    first = jobs.save(_job("o3", "Ingénieur DevOps senior", "Orbit Data", orbit.id))
    JobDuplicateRepository(conn).save_link(first.id, dup.id, "exact")
    jobs.mark_closed([first.id], NOW)  # gone: the DevOps offer no longer counts

    quartz = company("Quartz Bio")
    raise_(quartz, "quartz", date(2026, 12, 10), lead="high", recruiting_signal="recruter",
           evidence={"company": "Quartz Bio <script>alert(1)</script> lève des fonds.",
                     "hiring": "Quartz Bio va recruter 15 commerciaux."})

    zephyr = company("Zephyr Ltd")
    raise_(zephyr, "zephyr", date(2026, 12, 5), lead="high", amount=2e6, currency="GBP",
           country="Royaume-Uni", evidence={"amount": "Zephyr raises £2m."})

    old = company("Vieux Corp")
    raise_(old, "old", date(2026, 9, 1), lead="high", amount=9e6, currency="EUR",
           evidence={"amount": "Vieux Corp lève 9 M€."})


@pytest.fixture
def report():
    s = settings()
    idx = careers_index(
        [TargetCompany("Orbit Data", "https://orbit.example.test/jobs", None, sector="Data / IA")],
        [AtsBoard(company="Orbit Data", ats="lever", slug="orbit")],
    )
    with Database(path=":memory:") as db:
        _seed(db)
        return load_report(db.conn, s, idx, SINCE, NOW)


def test_summary_counts_one_raise_per_company_and_verified_amounts_only(report):
    assert (report.events, report.raises) == (5, 4)  # Vieux Corp is out of the window
    assert report.verified_totals == {"EUR": 5e6, "GBP": 2e6}
    assert report.verified_count == 2
    assert report.unverified_amounts == 1  # Orbit's 3 M€ has no sentence
    assert report.by_round == {"Seed": 1, "Série A": 1, UNKNOWN: 2}
    assert report.by_sector == {"Data / IA": 1, UNKNOWN: 3}
    assert report.by_month == {"2026-11": 1, "2026-12": 3}


def test_leads_are_ranked_like_the_digest_and_filtered_like_it(report):
    assert report.leads == 4 and report.excluded == {"country": 1}
    assert [lead.company for lead in report.top] == ["Nimbus Labs", "Quartz Bio", "Orbit Data"]
    nimbus, quartz, orbit = report.top
    assert nimbus.signal.status == DEVOPS and nimbus.amount == "5 M€" and nimbus.round == "Seed"
    assert nimbus.investors == ("Fonds Alpha",)
    assert quartz.signal.status == NONE  # « commerciaux » is not a tech signal
    assert (orbit.amount, orbit.round, orbit.investors) == (None, "Série A", ())
    assert orbit.signal.status == TECH and orbit.signal.ats == "lever"
    assert [lead.company for lead in report.to_contact] == ["Orbit Data"]
    assert report.signals == {DEVOPS: 1, TECH: 1, NONE: 1}


def test_top_is_capped_by_config():
    with Database(path=":memory:") as db:
        _seed(db)
        r = load_report(db.conn, settings(top=1), {}, SINCE, NOW)
    assert [lead.company for lead in r.top] == ["Nimbus Labs"] and len(r.to_contact) == 1


def test_markdown_says_unknown_and_escapes_external_text(report):
    md = format_markdown(report)
    assert "## Top 3 des leads priorisés" in md and "## À contacter" in md
    assert "Montant : non communiqué · Tour : Série A" in md
    assert "3 M" not in md  # an amount without its sentence never shows
    assert "5 M€ + 2 M£ (2 levée(s) avec phrase de preuve)" in md
    assert "Nimbus \\[lève\\] \\| 5 M€" in md and "Nimbus [lève]" not in md
    assert "\\<script\\>" in md and "<script>" not in md
    assert "[Ingénieur DevOps](<https://jobs.example.test/n1>)" in md
    assert "| Orbit Data | 1 offre(s) tech collectée(s) |" in md
    assert "exclus par les filtres du digest : pays 1" in md


def test_html_is_standalone_and_escaped(report):
    page = format_html(report)
    assert page.startswith("<!DOCTYPE html>") and "<script" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert 'href="https://orbit.example.test/jobs"' in page
    assert "default-src 'none'" in page


def test_an_empty_window_still_renders():
    with Database(path=":memory:") as db:
        r = load_report(db.conn, settings(), {}, SINCE, NOW)
    md = format_markdown(r)
    assert r.raises == 0 and f"Montant total vérifié : **{UNKNOWN}**" in md
    assert "Aucun lead dans la fenêtre." in md and "Aucun lead dans ce cas." in md
    assert "<h1>" in format_html(r)
