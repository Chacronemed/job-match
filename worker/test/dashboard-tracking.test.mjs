// The dashboard's tracking logic (src/job_match/dashboard/assets/tracking.js): what the
// "Aujourd'hui" view shows, how statuses render, what the form refuses before sending.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { describe, test } from "node:test";

const require = createRequire(import.meta.url);
const T = require("../../src/job_match/dashboard/assets/tracking.js");

const TODAY = "2026-10-20";
const job = (key, score, extra = {}) => ({ key, id: key, score, title: key, ...extra });
const JOBS = [
  job("ft:new", 60),
  job("ft:review", 90),
  job("ft:apply", 50),
  job("ft:applied", 95),
  job("ft:interview", 80),
  job("ft:rejected", 70),
  job("ft:ignored", 99),
];
const APPS = {
  "ft:review": { status: "to_review" },
  "ft:apply": { status: "to_apply", follow_up_at: "2026-10-20" },
  "ft:applied": { status: "applied", follow_up_at: "2026-10-17" },
  "ft:interview": { status: "interview", follow_up_at: "2026-10-25" },
  "ft:rejected": { status: "rejected", follow_up_at: "2026-10-01" },
  "ft:ignored": { status: "ignored" },
  "ft:gone": { status: "applied", follow_up_at: "2026-10-18" },
};

describe("Aujourd'hui", () => {
  test("queue keeps untracked, to_review and to_apply; to_apply first, then by score", () => {
    const { queue } = T.todayItems(JOBS, APPS, TODAY);
    assert.deepEqual(queue.map((j) => j.key), ["ft:apply", "ft:review", "ft:new"]);
  });

  test("handled statuses never reach the queue", () => {
    const { queue } = T.todayItems(JOBS, APPS, TODAY);
    for (const handled of ["applied", "interview", "rejected", "ignored"]) {
      assert.ok(!queue.some((j) => T.statusOf(APPS[j.key]) === handled), handled);
    }
  });

  test("follow-ups due today or overdue, oldest first, closed applications left out", () => {
    const { followups } = T.todayItems(JOBS, APPS, TODAY);
    assert.deepEqual(followups.map((f) => [f.key, f.late]), [
      ["ft:applied", 3],
      ["ft:gone", 2],
      ["ft:apply", 0],
    ]);
  });

  test("a follow-up whose offer left the snapshot is kept, without a job", () => {
    const gone = T.todayItems(JOBS, APPS, TODAY).followups.find((f) => f.key === "ft:gone");
    assert.equal(gone.job, null);
    assert.equal(T.todayItems(JOBS, APPS, TODAY).followups.find((f) => f.key === "ft:applied").job.key, "ft:applied");
  });

  test("without tracking data every job is in the queue", () => {
    const { queue, followups } = T.todayItems(JOBS, {}, TODAY);
    assert.equal(queue.length, JOBS.length);
    assert.equal(followups.length, 0);
  });
});

describe("Aujourd'hui count", () => {
  test("a queued job with a follow-up due counts once", () => {
    const items = T.todayItems(JOBS, APPS, TODAY);
    // queue: apply, review, new; follow-ups: applied, gone, apply (already queued)
    assert.equal(items.queue.length + items.followups.length, 6);
    assert.equal(T.todayCount(items), 5);
  });

  test("a group counts once and is queued while its best status is active", () => {
    const rows = T.groupJobs([
      job("ft:a", 80, { group: "acme|ingenieur devops", department: "75" }),
      job("ft:b", 90, { group: "acme|ingenieur devops", department: "69" }),
      job("ft:c", 70, { group: "acme|ingenieur devops", department: "31" }),
    ]);
    assert.equal(rows.length, 1);
    assert.equal(T.todayCount(T.todayItems(rows, {}, TODAY)), 1);
    const applied = { "ft:c": { status: "applied" } };
    assert.equal(T.todayItems(rows, applied, TODAY).queue.length, 0);
  });
});

describe("grouping", () => {
  const g = (key, score, department, extra = {}) =>
    job(key, score, { group: "acme|ingenieur devops", department, ...extra });

  test("one posting in three departments is one row led by the best score", () => {
    const rows = T.groupJobs([g("ft:a", 80, "75"), job("ft:x", 50), g("ft:b", 90, "69"), g("ft:c", 70, "31")]);
    assert.equal(rows.length, 2);
    const row = rows.find((r) => r.postings);
    assert.equal(row.key, "ft:b");
    assert.deepEqual(row.postings.map((p) => p.key), ["ft:b", "ft:a", "ft:c"]);
    assert.deepEqual(row.departments, ["31", "69", "75"]);
  });

  test("the same department twice, a single posting, or no company are never grouped", () => {
    assert.equal(T.groupJobs([g("ft:a", 80, "75"), g("ft:b", 90, "75")]).length, 2);
    assert.equal(T.groupJobs([g("ft:a", 80, "75")])[0].postings, undefined);
    const anon = [job("ft:a", 80, { group: null, department: "75" }), job("ft:b", 90, { group: null, department: "69" })];
    assert.equal(T.groupJobs(anon).length, 2);
  });

  test("the row shows the most advanced status of its postings", () => {
    const [row] = T.groupJobs([g("ft:a", 80, "75"), g("ft:b", 90, "69")]);
    assert.equal(T.rowStatus(row, {}), "to_review");
    assert.equal(T.rowStatus(row, { "ft:a": { status: "ignored" } }), "to_review");
    assert.equal(T.rowStatus(row, { "ft:a": { status: "to_apply" }, "ft:b": { status: "ignored" } }), "to_apply");
    assert.equal(T.rowStatus(row, { "ft:a": { status: "applied" }, "ft:b": { status: "interview" } }), "interview");
    assert.equal(T.rowStatus(row, { "ft:a": { status: "ignored" }, "ft:b": { status: "ignored" } }), "ignored");
  });
});

describe("statuses", () => {
  test("a job with no row, or an unknown status, shows as À examiner", () => {
    assert.equal(T.statusOf(undefined), "to_review");
    assert.equal(T.statusOf({ status: "<img src=x onerror=alert(1)>" }), "to_review");
    assert.equal(T.STATUS_TEXT[T.statusOf({ status: "interview" })], "Entretien");
  });

  test("every status has its text", () => {
    for (const s of T.STATUSES) assert.match(T.STATUS_TEXT[s], /^[A-ZÀ-Ý]/);
    for (const l of T.LABELS) assert.match(T.LABEL_TEXT[l], /^[A-ZÀ-Ý]/);
    assert.equal(T.STATUS_TEXT.to_apply, "À candidater");
  });

  test("blank fills every field for the form", () => {
    assert.deepEqual(T.blank(undefined), { status: "to_review", applied_at: "", follow_up_at: "", interview_at: "", note: "", cv_url: "" });
    assert.equal(T.blank({ status: "applied", note: null }).note, "");
  });
});

describe("form validation (same rules as the Worker)", () => {
  const ok = { status: "applied", applied_at: "2026-10-20", follow_up_at: "", note: "", cv_url: "" };
  test("a valid record has no error", () => {
    assert.deepEqual(T.validateRecord(ok), {});
  });
  const bad = {
    status: { ...ok, status: "hired" },
    applied_at: { ...ok, applied_at: "2026-02-30" },
    follow_up_at: { ...ok, follow_up_at: "tomorrow" },
    note: { ...ok, note: "x".repeat(2001) },
    cv_url: { ...ok, cv_url: "http://example.com/cv" },
  };
  for (const [field, rec] of Object.entries(bad)) {
    test(`${field} is refused`, () => {
      assert.deepEqual(Object.keys(T.validateRecord(rec)), [field]);
    });
  }
  test("only https links, no credentials, no script schemes", () => {
    assert.ok(T.isHttpsUrl("https://drive.example.com/cv.pdf"));
    for (const u of ["javascript:alert(1)", "data:text/html,x", "https://u:p@x.com", "ftp://x.com", "notaurl"]) {
      assert.ok(!T.isHttpsUrl(u), u);
    }
  });
  test("local day and day arithmetic", () => {
    assert.equal(T.localDay(new Date(2026, 0, 5, 23, 30)), "2026-01-05");
    assert.equal(T.daysBetween("2026-10-17", "2026-10-20"), 3);
  });
});

describe("API client", () => {
  function fakeFetch(status, body) {
    const calls = [];
    const fn = async (url, init) => {
      calls.push({ url, init });
      return new Response(JSON.stringify(body), { status });
    };
    fn.calls = calls;
    return fn;
  }

  test("PUT goes to /api/applications/<encoded key> as JSON", async () => {
    const f = fakeFetch(200, { application: { job_key: "ft:1" } });
    const res = await T.client(f).save("france_travail:1A", { status: "applied" });
    assert.equal(res.application.job_key, "ft:1");
    assert.equal(f.calls[0].url, "/api/applications/france_travail%3A1A");
    assert.equal(f.calls[0].init.method, "PUT");
    assert.equal(f.calls[0].init.headers["Content-Type"], "application/json");
    assert.equal(f.calls[0].init.credentials, "same-origin");
  });

  test("an API error carries its message and status", async () => {
    const f = fakeFetch(400, { error: "cv_url: must be an https URL" });
    await assert.rejects(T.client(f).save("ft:1", {}), (err) => {
      assert.equal(err.message, "cv_url: must be an https URL");
      assert.equal(err.status, 400);
      return true;
    });
  });

  test("a decision posts the label and the score", async () => {
    const f = fakeFetch(201, { decision: {} });
    await T.client(f).decide("ft:1", "too_senior", 64);
    assert.equal(f.calls[0].url, "/api/decisions");
    assert.deepEqual(JSON.parse(f.calls[0].init.body), { job_key: "ft:1", label: "too_senior", score_at_decision: 64 });
  });

  test("je maîtrise puts the encoded skill, Annuler deletes it, no body", async () => {
    const f = fakeFetch(200, { skill_override: {} });
    await T.client(f).overrideSkill("gitlab ci", true);
    await T.client(f).overrideSkill("c#", false);
    assert.equal(f.calls[0].url, "/api/skill-overrides/gitlab%20ci");
    assert.equal(f.calls[0].init.method, "PUT");
    assert.equal(f.calls[0].init.body, undefined);
    assert.equal(f.calls[1].url, "/api/skill-overrides/c%23");
    assert.equal(f.calls[1].init.method, "DELETE");
  });

  test("documents: list and regenerate, key encoded, no body", async () => {
    const g = fakeFetch(200, { documents: [] });
    await T.client(g).documents("france_travail:1A");
    assert.equal(g.calls[0].url, "/api/documents/france_travail%3A1A");
    assert.equal(g.calls[0].init.method, "GET");
    const f = fakeFetch(201, { document: { version: 2 } });
    const res = await T.client(f).regenerate("france_travail:1A");
    assert.equal(f.calls[0].url, "/api/documents/france_travail%3A1A/regenerate");
    assert.equal(f.calls[0].init.method, "POST");
    assert.equal(f.calls[0].init.body, undefined);
    assert.deepEqual(res, { document: { version: 2 } });
  });

  test("requestMissing posts to /api/documents/missing without a body", async () => {
    const f = fakeFetch(200, { requested: 2, skipped_budget: 0, remaining_usd: 58, documents: [] });
    const res = await T.client(f).requestMissing();
    assert.equal(f.calls[0].url, "/api/documents/missing");
    assert.equal(f.calls[0].init.method, "POST");
    assert.equal(f.calls[0].init.body, undefined);
    assert.equal(res.requested, 2);
  });
});

describe("documents badge", () => {
  test("reads the latest version's status, the error code on failure, 'Aucun' otherwise", () => {
    assert.equal(T.docText(null), "Aucun");
    assert.equal(T.docText({ status: "pending", version: 1 }), "En attente (v1)");
    assert.equal(T.docText({ status: "ready", version: 3 }), "Prêt (v3)");
    assert.equal(T.docText({ status: "failed", version: 2, error_code: "invented_skill" }), "Échec (invented_skill)");
    assert.equal(T.docText({ status: "weird" }), "Aucun");
    assert.deepEqual(T.docBadge(null), { text: "—", kind: "none", title: "Aucun document" });
    assert.deepEqual(T.docBadge({ status: "running", version: 2 }), { text: "En cours…", kind: "running", title: "En cours (v2)" });
    assert.deepEqual(T.docBadge({ status: "pending", version: 1 }), { text: "En cours…", kind: "pending", title: "En attente (v1)" });
    assert.deepEqual(T.inProgress({ a: { status: "pending" }, b: { status: "ready" }, c: { status: "running" } }, ["a", "b", "c", "d"]), ["a", "c"]);
    assert.deepEqual(T.docBadge({ status: "failed", version: 1, error_code: "invented_number" }),
      { text: "Échec", kind: "failed", title: "Refusé par le validateur (invented_number)" });
  });

  test("the « Échec » tooltip says why; the AI budget has its own badge", () => {
    assert.match(T.docBadge({ status: "failed", error_code: "timeout" }).title, /interrompue/);
    assert.match(T.docBadge({ status: "failed", error_code: "api_auth" }).title, /Clé API/);
    assert.equal(T.docBadge({ status: "failed" }).title, "Motif inconnu");
    const budget = T.docBadge({ status: "failed", error_code: "budget" });
    assert.deepEqual([budget.text, budget.kind], ["Budget IA atteint", "failed"]);
    assert.match(budget.title, /Rien n’est relancé seul/);
  });

  test("the missing documents are the kept applications without a row or with a failed one, the Worker's rule", () => {
    const apps = {
      "ft:A": { status: "to_apply" }, "ft:B": { status: "applied" }, "ft:C": { status: "interview" },
      "ft:D": { status: "rejected" }, "ft:E": { status: "ignored" }, "ft:F": { status: "to_apply" },
    };
    const documents = { "ft:F": { status: "failed", error_code: "timeout" }, "ft:B": { status: "ready" }, "ft:C": { status: "pending" } };
    assert.deepEqual(T.missingDocuments(apps, documents), ["ft:A", "ft:F"]);
    assert.deepEqual(T.missingDocuments({}, {}), []);
  });

  test("the budget summary caps the count by the remaining budget and prices it", () => {
    const budget = { monthly_usd: 60, spent_usd: 1.9, remaining_usd: 58.1, estimate_usd: 0.06 };
    assert.deepEqual(T.budgetSummary(budget, 7), { affordable: 7, estimate_usd: 0.42, text: "7 documents · ≈ 0,42 $ (reste 58,10 $ ce mois)" });
    assert.equal(T.budgetSummary(budget, 1).text, "1 document · ≈ 0,06 $ (reste 58,10 $ ce mois)");
    const tight = { monthly_usd: 60, spent_usd: 59.9, remaining_usd: 0.1, estimate_usd: 0.06 };
    assert.equal(T.budgetSummary(tight, 3).text, "1 document · ≈ 0,06 $ (reste 0,10 $ ce mois) · 2 au-delà du budget");
    assert.deepEqual(T.budgetSummary({ remaining_usd: 0, estimate_usd: 0.06 }, 2), { affordable: 0, estimate_usd: 0, text: "Budget mensuel épuisé (reste 0,00 $)" });
    assert.deepEqual(T.budgetSummary(null, 2), { affordable: 2, estimate_usd: null, text: "2 documents · coût inconnu" });
  });


  test("a ready version links to its content.json, whatever `files` says; nothing else does", () => {
    assert.equal(T.documentLinks("france_travail:1A", null), null);
    assert.equal(T.documentLinks("france_travail:1A", { status: "failed", version: 2 }), null);
    assert.equal(T.documentLinks("france_travail:1A", { status: "pending", version: 3 }), null);
    assert.deepEqual(T.documentLinks("france_travail:1A", { status: "ready", version: 2, files: false }), {
      content: "/api/documents/france_travail%3A1A/v2/content.json", version: 2,
    });
  });
});

describe("Offres search", () => {
  const row = { title: "Ingénieur plateforme Kubernetes", company: "Orbital Data", location: "Nantes 44" };
  const find = (q, r = row) => T.matchesWords(r, T.queryWords(q));

  test("words are folded: case and accents never matter", () => {
    assert.equal(T.fold("Ingénieur Élève ÇA"), "ingenieur eleve ca");
    assert.deepEqual(T.queryWords("  Orbital   KUBERNETES "), ["orbital", "kubernetes"]);
    assert.deepEqual(T.queryWords(""), []);
  });

  test("every word must match, in any order, across title, company and location", () => {
    assert.ok(find("orbital kubernetes"));
    assert.ok(find("kubernetes orbital"));
    assert.ok(find("ingenieur"));
    assert.ok(find("INGÉNIEUR nantes"));
    assert.ok(find("plateforme kube"));
    assert.ok(!find("orbital azure"));
    assert.ok(find("")); // no words: everything
  });

  test("a group matches on any of its postings' locations", () => {
    const grouped = T.groupJobs([
      { key: "ft:a", id: "ft:a", score: 80, title: "DevOps", company: "Nordwind", location: "Paris 75", group: "nordwind|devops", department: "75" },
      { key: "ft:b", id: "ft:b", score: 70, title: "DevOps", company: "Nordwind", location: "Lyon 69", group: "nordwind|devops", department: "69" },
    ]);
    assert.equal(grouped.length, 1);
    assert.ok(find("nordwind lyon", grouped[0]));
    assert.ok(find("paris devops", grouped[0]));
    assert.ok(!find("nordwind lille", grouped[0]));
  });
});

describe("run now", () => {
  test("Lancer maintenant posts to the two run routes, no body", async () => {
    const calls = [];
    const f = async (url, init) => { calls.push({ url, init }); return new Response(JSON.stringify({ started: true }), { status: 202 }); };
    f.calls = calls;
    await T.client(f).runAi();
    await T.client(f).runDocuments();
    assert.deepEqual(f.calls.map((c) => [c.init.method, c.url, c.init.body]),
      [["POST", "/api/ai/run", undefined], ["POST", "/api/documents/run", undefined]]);
  });
});

describe("recruiter replies (ADR 0018)", () => {
  const postings = { "ft:1": { key: "ft:1", title: "Ingénieur DevOps", company: "Acme" }, "ft:2": { key: "ft:2", title: "SRE" } };
  test("kind and confidence text", () => {
    assert.equal(T.inboxKindText("entretien"), "Entretien");
    assert.equal(T.inboxKindText(null), "Non classée");
    assert.equal(T.confidenceText(0.924), "92 %");
    assert.equal(T.confidenceText(null), "");
    for (const k of T.INBOX_KINDS) assert.match(T.INBOX_KIND_TEXT[k], /^[A-ZÀ-Ý]/);
  });
  test("inboxSummary names the proposed offer, or says it is unknown", () => {
    assert.deepEqual(T.inboxSummary({ proposed_key: "ft:1" }, postings), { key: "ft:1", text: "Ingénieur DevOps · Acme" });
    assert.deepEqual(T.inboxSummary({ proposed_key: "ft:2" }, postings), { key: "ft:2", text: "SRE" });
    assert.deepEqual(T.inboxSummary({ proposed_key: "ft:9" }, postings), { key: "ft:9", text: "ft:9" });
    assert.deepEqual(T.inboxSummary({ proposed_key: null }, postings), { key: null, text: "Candidature inconnue" });
  });
  test("inboxHistoryFor keeps the replies of one offer, newest first", () => {
    const items = [
      { message_id: "a", applied_key: "ft:1", state: "applied", received_at: "2026-10-01T00:00:00Z" },
      { message_id: "b", applied_key: null, proposed_key: "ft:1", state: "to_confirm", received_at: "2026-10-03T00:00:00Z" },
      { message_id: "c", applied_key: null, proposed_key: "ft:1", state: "ignored", received_at: "2026-10-02T00:00:00Z" },
      { message_id: "d", applied_key: "ft:2", state: "applied", received_at: "2026-10-04T00:00:00Z" },
    ];
    assert.deepEqual(T.inboxHistoryFor("ft:1", items).map((i) => i.message_id), ["b", "a"]);
  });
  test("inboxTargets lists sent applications first, never ignored or untouched ones", () => {
    const apps = { "ft:1": { status: "interview" }, "ft:2": { status: "applied" }, "ft:3": { status: "ignored" }, "ft:4": { status: "to_review" } };
    assert.deepEqual(T.inboxTargets(apps, postings), ["ft:2", "ft:1"]);
  });
  test("validateRecord checks the interview date", () => {
    assert.equal(T.validateRecord({ status: "interview", interview_at: "2026-13-01" }).interview_at, "Indique une vraie date.");
    assert.deepEqual(T.validateRecord({ status: "interview", interview_at: "2026-11-12" }), {});
  });
});

describe("expired applications and the apply list (ADR 0024)", () => {
  const app = (status, updated_at) => ({ status, updated_at });
  const apps = {
    "ats:lever:b:2": app("to_apply", "2026-11-03T08:00:00Z"),
    "ats:greenhouse:a:1": app("to_apply", "2026-11-01T08:00:00Z"),
    "ats:smartrecruiters:d:3": app("to_apply", "2026-11-01T08:00:00Z"),
    "ats:greenhouse:a:9": app("to_apply", "2026-10-01T08:00:00Z"),
    "ats:ashby:c:4": app("applied", "2026-10-01T08:00:00Z"),
  };
  const postings = {
    "ats:lever:b:2": { apply_form: "lever", closed: false },
    "ats:greenhouse:a:1": { apply_form: "greenhouse", closed: false },
    "ats:smartrecruiters:d:3": { apply_form: null, closed: false },
    "ats:greenhouse:a:9": { apply_form: "greenhouse", closed: true },
    "ats:ashby:c:4": { apply_form: "ashby", closed: true },
  };

  test("a kept application on a closed offer is expired; any other status is not", () => {
    assert.equal(T.isExpired(apps["ats:greenhouse:a:9"], postings["ats:greenhouse:a:9"]), true);
    assert.equal(T.isExpired(apps["ats:ashby:c:4"], postings["ats:ashby:c:4"]), false);
    assert.equal(T.isExpired(apps["ats:lever:b:2"], postings["ats:lever:b:2"]), false);
    assert.equal(T.isExpired(apps["ats:lever:b:2"], undefined), false);
  });

  test("the apply list: kept, open, supported form, oldest first (picker.py's rule)", () => {
    assert.deepEqual(T.applyList(apps, postings), ["ats:greenhouse:a:1", "ats:lever:b:2"]);
    assert.equal(T.canPrefill(postings["ats:smartrecruiters:d:3"]), false);
  });

  test("an expired application needs no documents", () => {
    assert.deepEqual(T.missingDocuments(apps, {}, postings),
      ["ats:ashby:c:4", "ats:greenhouse:a:1", "ats:lever:b:2", "ats:smartrecruiters:d:3"]);
    assert.ok(T.missingDocuments(apps, {}).includes("ats:greenhouse:a:9"), "without postings: unchanged");
  });
});

describe("auto-archive (ADR 0028)", () => {
  const TODAY = "2026-11-06";
  const ago = (days) => new Date(Date.parse(TODAY + "T09:00:00Z") - days * 86400000).toISOString();
  const apps = {
    "ft:old": { status: "to_apply", updated_at: ago(20) },
    "ft:fresh": { status: "to_apply", updated_at: ago(2) },
    "ft:sent": { status: "applied", updated_at: ago(20) },
  };
  const decisions = {
    "ft:old": { label: "good_fit", created_at: ago(20) },
    "ft:fresh": { label: "good_fit", created_at: ago(2) },
    "ft:sent": { label: "good_fit", created_at: ago(20) },
  };
  const postings = {
    "ft:old": { key: "ft:old", apply_form: "lever", closed: false },
    "ft:fresh": { key: "ft:fresh", apply_form: "lever", closed: false },
    "ft:sent": { key: "ft:sent", apply_form: "lever", closed: false },
  };

  test("an archived application gets no documents and no « Postuler »", () => {
    assert.deepEqual(T.missingDocuments(apps, {}, postings, decisions, TODAY), ["ft:fresh", "ft:sent"]);
    assert.deepEqual(T.missingDocuments(apps, {}, postings), ["ft:fresh", "ft:old", "ft:sent"], "without a clock: unchanged");
    assert.deepEqual(T.applyList(apps, postings, decisions, TODAY), ["ft:fresh"]);
    assert.deepEqual(T.applyList(apps, postings), ["ft:old", "ft:fresh"]);
  });

  test("the client calls the reactivate route", async () => {
    const calls = [];
    const c = T.client(async (url, init) => { calls.push([init.method, url]); return { ok: true, json: async () => ({ application: { job_key: "ft:old" } }) }; });
    const res = await c.reactivate("ft:old");
    assert.deepEqual(calls, [["POST", "/api/applications/ft%3Aold/reactivate"]]);
    assert.equal(res.application.job_key, "ft:old");
  });
});

describe("Candidatures filters and hidden applications", () => {
  const apps = {
    a: { status: "to_apply" }, b: { status: "to_apply" }, c: { status: "to_apply" },
    s: { status: "applied" }, i: { status: "interview" }, r: { status: "rejected" },
  };
  const decisions = {
    a: { label: "good_fit", created_at: "2026-10-10T08:00:00Z" },
    b: { label: "good_fit", created_at: "2026-10-18T08:00:00Z" },
    c: { label: "good_fit", created_at: "2026-10-19T08:00:00Z" },
  };
  test("counts per segment, « Tout » is every status on the board", () => {
    assert.deepEqual(T.appsFilterCounts(apps, Object.keys(apps)),
      { postuler: 3, envoyees: 1, entretiens: 1, refus: 1, tout: 6 });
  });
  test("« À postuler »: the latest kept on top by default; score and company on demand", () => {
    const scores = { a: 80, b: 70, c: null };
    const companies = { a: "zenika", b: "Algolia", c: "" };
    const all = Object.keys(apps);
    // default: kept 10-19 (c), 10-18 (b), 10-10 (a)
    assert.deepEqual(T.appsFilterKeys(apps, all, "postuler", (k) => scores[k], decisions), ["c", "b", "a"]);
    assert.deepEqual(T.appsFilterKeys(apps, all, "postuler", (k) => scores[k], decisions, "recent"), ["c", "b", "a"]);
    assert.deepEqual(T.appsFilterKeys(apps, all, "postuler", (k) => scores[k], decisions, "score"), ["a", "b", "c"]);
    assert.deepEqual(T.appsFilterKeys(apps, all, "postuler", (k) => scores[k], decisions, "company", (k) => companies[k]),
      ["b", "a", "c"], "A to Z, case-insensitive, no name last");
    assert.equal(T.appsSortOf("nope"), "recent");
    assert.equal(T.appsFilterOf("nope"), "postuler");
    assert.deepEqual(T.appsFilterKeys(apps, Object.keys(apps), "refus"), ["r"]);
  });
  test("kept at: to the second, the reactivation first, then « Garder », then the last change", () => {
    // two offers kept the same day: the one kept last comes first
    const sameDay = { x: { status: "to_apply" }, y: { status: "to_apply" } };
    const d = { x: { label: "good_fit", created_at: "2026-10-19T08:00:00Z" }, y: { label: "good_fit", created_at: "2026-10-19T17:30:00Z" } };
    assert.deepEqual(T.appsFilterKeys(sameDay, ["x", "y"], "postuler", null, d), ["y", "x"]);
    assert.equal(T.keptAt({ reactivated_at: "2026-10-20T09:00:00Z" }, d.x), "2026-10-20T09:00:00Z");
    assert.equal(T.keptAt({ updated_at: "2026-10-21T09:00:00Z" }, { label: "bad_fit", created_at: "2026-10-01T00:00:00Z" }), "2026-10-21T09:00:00Z");
    assert.equal(T.keptAt({}, null), "");
  });
  test("an application's day: sent, else kept (or reactivated), else last changed", () => {
    assert.equal(T.appDay({ applied_at: "2026-10-15", updated_at: "2026-10-20T08:00:00Z" },
      { label: "good_fit", created_at: "2026-10-01T08:00:00Z" }), "2026-10-15");
    assert.equal(T.appDay({ updated_at: "2026-10-20T08:00:00Z" },
      { label: "good_fit", created_at: "2026-10-01T08:00:00Z" }), "2026-10-01");
    assert.equal(T.appDay({ reactivated_at: "2026-10-12T09:00:00Z" },
      { label: "good_fit", created_at: "2026-10-01T08:00:00Z" }), "2026-10-12");
    assert.equal(T.appDay({ updated_at: "2026-10-20T08:00:00Z" }, null), "2026-10-20");
    assert.equal(T.appDay({}, null), null);
  });
  test("narrowed to one company and one period, both optional", () => {
    const day = (n) => new Date(Date.parse(TODAY + "T12:00:00Z") - n * 86400000).toISOString().slice(0, 10);
    const dated = {
      a: { status: "to_apply", updated_at: day(2) + "T08:00:00Z" },   // 2 days ago
      b: { status: "applied", applied_at: day(20) },                   // 20 days ago
      c: { status: "rejected", applied_at: day(45) },                  // 45 days ago
      n: { status: "to_apply" },                                       // no date at all
    };
    const postings = { a: { company: "Acme" }, b: { company: "Zeta" }, c: { company: "Acme" },
                       n: { company: null } };
    const keys = Object.keys(dated);
    const narrow = (opts) => T.appsNarrow(dated, keys, opts, postings, {}, TODAY);
    assert.deepEqual(narrow({}), keys);
    assert.deepEqual(narrow({ company: "Acme" }), ["a", "c"]);
    assert.deepEqual(narrow({ period: "7" }), ["a"]);
    assert.deepEqual(narrow({ period: "30" }), ["a", "b"]);
    assert.deepEqual(narrow({ period: "old" }), ["c"]);
    assert.deepEqual(narrow({ company: "Acme", period: "old" }), ["c"]);
    assert.deepEqual(narrow({ period: "nope" }), keys);  // an unknown period filters nothing
    assert.deepEqual(narrow({ company: "Nobody" }), []);
    // the segments count what is left: counts = rows
    assert.deepEqual(T.appsFilterCounts(dated, narrow({ company: "Acme" })),
      { postuler: 1, envoyees: 0, entretiens: 0, refus: 1, tout: 2 });
  });
  test("the companies of the applications on screen, sorted, each once", () => {
    const postings = { a: { company: "Zeta" }, b: { company: "acme" }, c: { company: "Zeta" },
                       d: { company: "" }, e: { company: "Élan" } };
    assert.deepEqual(T.appsCompanies(["a", "b", "c", "d", "e", "gone"], postings),
      ["acme", "Élan", "Zeta"]);
    assert.equal(T.appsPeriodOf("30"), "30");
    assert.equal(T.appsPeriodOf("365"), "");
  });
  test("an expired application is hidden with its reason, and comes back when the offer does", () => {
    const app = { status: "to_apply" };
    const state = T.hiddenState(app, { closed: true }, null, TODAY);
    assert.deepEqual(state, { reason: "expired", days: 0 });
    assert.equal(T.archiveReason(state), "offre expirée");
    assert.equal(T.hiddenState(app, { closed: false }, null, TODAY), null);
    // a sent application is never hidden by a closed offer
    assert.equal(T.hiddenState({ status: "applied" }, { closed: true }, null, TODAY), null);
  });
});
