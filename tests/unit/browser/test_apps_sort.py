"""« À postuler » order in a real browser: the offer kept last on top by default, « Trier »
switches to the AI score or the company, the choice survives a reload (localStorage), and the
select shows on « À postuler » only."""
from datetime import UTC, datetime, timedelta

HAS_ROWS = "() => document.querySelectorAll('#kb-table tbody tr').length >= 3"


def _api(keys):
    # Kept (reactivated) a few hours apart today: no archive rule applies.
    now = datetime.now(UTC)

    def at(hours):
        return (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

    apps = [{"job_key": k, "status": "to_apply", "applied_at": None, "follow_up_at": None,
             "note": None, "cv_url": None, "updated_at": at(h), "reactivated_at": at(h),
             "sent_documents_version": None}
            for k, h in ((keys[0], 5), (keys[1], 1), (keys[2], 3))]
    return {"applications": apps, "decisions": [], "skill_overrides": [], "ai_verdicts": [],
            "ai_runs": [], "documents": [], "documents_budget": None}


def _rows(page):
    page.wait_for_function(HAS_ROWS)
    return page.eval_on_selector_all("#kb-table tbody tr", "rs => rs.map(r => r.dataset.key)")


def test_the_offer_kept_last_is_on_top_and_the_sort_is_remembered(open_dashboard, job_keys):
    page, errors = open_dashboard(_api(job_keys), hash_="#candidatures?view=table")
    page.wait_for_selector("#apps-sort-field:not([hidden])")
    assert page.input_value("#apps-sort") == "recent"
    assert _rows(page) == [job_keys[1], job_keys[2], job_keys[0]]

    page.select_option("#apps-sort", "company")
    companies = page.eval_on_selector_all(
        "#kb-table tbody tr .apps-company", "cs => cs.map(c => c.textContent.trim())")
    folded = [c.casefold() for c in companies]
    assert folded == sorted(folded)
    assert page.evaluate("localStorage.getItem('jm.appsSort')") == "company"

    page.reload()
    page.wait_for_selector("#apps-sort-field:not([hidden])")
    assert page.input_value("#apps-sort") == "company"

    page.select_option("#apps-sort", "recent")
    assert _rows(page) == [job_keys[1], job_keys[2], job_keys[0]]
    # another segment has no « Trier »
    page.click('#apps-filter [data-filter="tout"]')
    assert page.locator("#apps-sort-field").is_hidden()
    assert errors == []
