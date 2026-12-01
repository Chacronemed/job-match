"""The "Pourquoi cette offre ?" panel data: copied from the breakdown, never recomputed."""
from datetime import datetime

from job_match.dashboard.data import EVIDENCE_MAX, why_entry
from job_match.domain.models import (
    ContractType,
    Eligibility,
    ExperienceRequirement,
    ExperienceStatus,
    Job,
    ScoringBreakdown,
    WorkplaceType,
)


def _job(bd: ScoringBreakdown | None, **kw) -> Job:
    return Job(
        source="france_travail", source_job_id="1", title="DevOps", company="Acme",
        location="75 - Paris", workplace_type=WorkplaceType.UNKNOWN,
        contract_type=ContractType.CDI, description="never exported",
        url="https://example.test/1", collected_at=datetime(2026, 10, 20),
        eligibility=Eligibility.ELIGIBLE, scoring_breakdown=bd, **kw,
    )


def _bd(**kw) -> ScoringBreakdown:
    return ScoringBreakdown(eligible=True, experience=ExperienceStatus.ELIGIBLE, score=60, **kw)


def test_why_lists_skills_unlisted_lowered_and_experience():
    bd = _bd(
        positive_matches=("kubernetes",), negative_matches=("sap",),
        missing_preferences=("aws",),
        evidence={"kubernetes": "Cluster K8s", "sap": "Un peu de SAP"},
        weights={"kubernetes": 3, "sap": -5},
        unlisted={"kafka": "Kafka en prod", "helm": "Charts Helm"},
        experience_detail={"required_years": 3.0, "basis": "explicit",
                           "sentence": "Minimum 3 ans", "excludes_apprenticeship": True},
    )
    why = why_entry(_job(bd))
    assert why == {
        "skills": [{"name": "kubernetes", "weight": 3, "snippet": "Cluster K8s"}],
        "unlisted": [{"name": "helm", "snippet": "Charts Helm"},
                     {"name": "kafka", "snippet": "Kafka en prod"}],
        "lowered": [{"name": "sap", "weight": -5, "snippet": "Un peu de SAP"}],
        "experience": {"required_years": 3.0, "basis": "explicit",
                       "sentence": "Minimum 3 ans", "excludes_apprenticeship": True,
                       "probably_senior": False, "salary_min": None},
    }
    assert "never exported" not in str(why)


def test_an_old_row_has_no_basis_and_falls_back_on_the_parser():
    exp = ExperienceRequirement(status=ExperienceStatus.ELIGIBLE, min_years=2.0,
                                evidence="2 ans", excludes_apprenticeship=True)
    why = why_entry(_job(_bd(positive_matches=("docker",)), experience=exp))
    assert why["skills"] == [{"name": "docker", "weight": None, "snippet": None}]
    assert why["experience"] == {"required_years": 2.0, "basis": None, "sentence": None,
                                 "excludes_apprenticeship": True,
                                 "probably_senior": False, "salary_min": None}


def test_evidence_is_capped():
    bd = _bd(positive_matches=("docker",), evidence={"docker": "x" * 500})
    snippet = why_entry(_job(bd))["skills"][0]["snippet"]
    assert len(snippet) == EVIDENCE_MAX and snippet.endswith("…")


def test_no_breakdown_gives_an_empty_panel():
    assert why_entry(_job(None)) == {"skills": [], "unlisted": [], "lowered": [],
                                     "experience": None}


def test_group_key_joins_employer_and_normalized_title():
    from dataclasses import replace

    from job_match.dashboard.data import group_key

    a = _job(None)
    b = replace(a, title="DEVOPS (H/F)", location="69 - Lyon")
    assert group_key(a) == group_key(b) and group_key(a).startswith("acme|")
    assert group_key(replace(a, company="")) is None
    assert group_key(replace(a, company="Other")) != group_key(a)


def test_description_is_plain_text_with_its_lines_and_capped():
    from job_match.dashboard.data import DESCRIPTION_MAX, description_excerpt

    raw = ("<p>Rejoignez   notre <b>équipe</b> DevOps.</p><script>alert(1)</script>"
           "<img src=x onerror=alert(2)> &lt;b&gt;gras&lt;/b&gt; &amp; Kubernetes\r\n\n\n\n"
           "Missions :<ul><li>Clusters</li><li>CI/CD</li></ul>")
    out = description_excerpt(raw)
    assert "<" not in out and ">" not in out
    # block tags and list items keep their lines; runs of blank lines become one
    assert out == ("Rejoignez notre équipe DevOps.\nalert(1) gras & Kubernetes\n\n"
                   "Missions :\n- Clusters\n- CI/CD")
    # the full text fits (France Travail stops at 5000); beyond, a cut at a word
    whole = "mot " * 1200
    assert description_excerpt(whole) == whole.strip()
    long = description_excerpt("mot " * 1300)
    assert len(long) <= DESCRIPTION_MAX and long.endswith("…")
    assert description_excerpt("Court.") == "Court."
    assert description_excerpt(None) == ""


def test_the_excerpt_reaches_the_page_escaped():
    from job_match.dashboard.render import render_index

    job = {"id": 1, "key": "ft:1",
           "description_excerpt": "Missions :\n- </script><img src=x onerror=alert(1)>\n<!-- x -->"}
    html = render_index({"generated_at": "", "thresholds": {}, "jobs": [job], "tracked": [],
                         "leads": [], "runs": []})
    block = html.split('<script type="application/json" id="data">')[1].split("</script>")[0]
    assert "<" not in block and "onerror" in block


def test_scripts_never_parse_html():
    from pathlib import Path

    assets = Path(__file__).resolve().parents[3] / "src" / "job_match" / "dashboard" / "assets"
    for name in ("dashboard.js", "tracking.js", "triage.js", "lucide.js", "score.js",
                 "description.js", "ui.js", "palette.js"):
        source = (assets / name).read_text(encoding="utf-8")
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
            assert sink not in source, (name, sink)
