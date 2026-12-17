// The funding report outside Python: the Leads « Télécharger le rapport » Markdown
// (leadsreport.js, built in the page from data.json) and the optional, read-only
// GET /api/funding/report (off unless FUNDING_REPORT_ROUTE is "on"). Fabricated leads only.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { before, beforeEach, describe, test } from "node:test";

import { resetJwksCache } from "../src/auth.js";
import worker from "../src/index.js";
import { env, fakeD1, identityProvider, request } from "./helpers.mjs";

const require = createRequire(import.meta.url);
const R = require("../../src/job_match/dashboard/assets/leadsreport.js");

const lead = (extra) => ({
  company: "Nimbus Labs", priority: "high", amount: null, currency: null, round: null,
  investors: [], hiring: null, country: null, source: "maddyness",
  published_at: "2026-12-01T08:00:00+00:00", created_at: "2026-12-01T09:00:00+00:00",
  article_url: "https://news.example.test/nimbus", article_title: "Nimbus lève",
  evidence: {}, open_jobs: 0, sector: null, rank: 1, excluded: null, signal: "none",
  careers_url: null, ats: null, devops_jobs: [], devops_count: 0, tech_count: 0, tech_term: null,
  ...extra,
});

const LEADS = [
  lead({
    amount: 5e6, currency: "EUR", round: "seed", investors: ["Fonds Alpha"], signal: "devops",
    evidence: { amount: "Nimbus lève 5 M€ en seed.", round: "Nimbus lève 5 M€ en seed.", investors: "Mené par Fonds Alpha." },
    devops_jobs: [{ title: "Ingénieur DevOps", url: "https://jobs.example.test/1" }], devops_count: 2,
    careers_url: "https://nimbus.example.test/jobs", ats: "lever", sector: "Cloud",
  }),
  lead({
    company: "Orbit | Data [x]", rank: 2, amount: 3e6, currency: "EUR", round: "series a",
    investors: ["Fonds Beta"], evidence: { round: "Orbit boucle sa série A." }, signal: "tech",
    tech_count: 1, published_at: "2026-11-20T08:00:00+00:00",
  }),
  lead({ company: "Zephyr Ltd", rank: null, excluded: "country", amount: 2e6, currency: "GBP", evidence: { amount: "Zephyr raises £2m." } }),
  lead({ company: "Quartz <b>Bio</b>", rank: 3, signal: "none", hiring: "recruter", evidence: { hiring: "Quartz va recruter 15 commerciaux." } }),
];

describe("leadsreport.js", () => {
  const md = R.buildMarkdown(LEADS, { generatedAt: "2026-12-14T08:00:00+00:00", top: 20 });

  test("summary: verified totals per currency, unverified amounts left out, digest filters named", () => {
    assert.match(md, /^# Leads de financement — rapport du 2026-12-14/);
    assert.ok(md.includes("- Leads : **4** (exclus par les filtres du digest : pays 1)"));
    assert.ok(md.includes("- Montant total vérifié : **5 M€ + 2 M£ (2 levée(s) avec phrase de preuve)**"));
    assert.ok(md.includes("- Montants sans phrase de preuve, hors total : 1"));
    assert.ok(md.includes("recrute DevOps 1 · recrute tech 1 · aucun signal 1"));
    assert.ok(md.includes("| Seed | 1 |") && md.includes("| Série A | 1 |") && md.includes("| non communiqué | 2 |"));
    assert.ok(md.indexOf("| 2026-11 | 1 |") < md.indexOf("| 2026-12 | 3 |"));
  });

  test("top in the digest's rank, excluded leads out, unknowns said, external text escaped", () => {
    assert.ok(md.includes("## Top 3 des leads priorisés"));
    assert.ok(md.indexOf("1. Nimbus Labs — recrute DevOps") < md.indexOf("2. Orbit \\| Data \\[x\\] — recrute tech"));
    assert.ok(!md.includes("Zephyr"));
    assert.ok(md.includes("Montant : non communiqué · Tour : Série A"));
    assert.ok(!md.includes("3 M"));
    assert.ok(md.includes("- Investisseurs : Fonds Alpha") && md.includes("- Investisseurs : non communiqué"));
    assert.ok(md.includes("- Offres DevOps/Cloud collectées : 2 : [Ingénieur DevOps](<https://jobs.example.test/1>) (+1)"));
    assert.ok(md.includes("[page carrière](<https://nimbus.example.test/jobs>) · ATS lever"));
    assert.ok(md.includes("Quartz \\<b\\>Bio\\</b\\> — aucun signal") && !md.includes("<b>"));
  });

  test("« À contacter » lists the tech signals without a DevOps offer only", () => {
    const part = md.slice(md.indexOf("## À contacter"));
    assert.ok(part.includes("| Orbit \\| Data \\[x\\] | 1 offre(s) tech collectée(s) | aucune connue |"));
    assert.ok(!part.includes("Nimbus") && !part.includes("Quartz"));
  });

  test("no lead, no link that is not http(s), a dated file name", () => {
    const empty = R.buildMarkdown([], {});
    assert.ok(empty.includes("Montant total vérifié : **non communiqué**") && empty.includes("Aucun lead dans ce cas."));
    assert.equal(R.mdLink("x", "javascript:alert(1)"), "x");
    assert.equal(R.fileName("2026-12-14T08:00:00Z"), "leads-rapport-2026-12-14.md");
    assert.equal(R.fileName(undefined), "leads-rapport.md");
    assert.equal(R.formatAmount(1.5e6, "EUR"), "1,5 M€");
    assert.equal(R.formatAmount(2e6, null), "2 M (devise non communiquée)");
  });
});

const CN = "3f2a9c0e1b4d5e6f7a8b9c0d1e2f3a4b.access";
const REPORT = "# Levées de fonds — du 2026-11-14 au 2026-12-14\n";

describe("GET /api/funding/report", () => {
  let idp, db, userToken, serviceToken;
  before(async () => { idp = await identityProvider(); });
  beforeEach(async () => {
    resetJwksCache();
    idp.hosts = {};
    db = fakeD1();
    userToken = await idp.sign();
    serviceToken = await idp.sign({ common_name: CN, email: undefined, sub: "" });
  });

  const assets = (files) => ({
    fetch: async (req) => {
      const path = new URL(req.url).pathname;
      return path in files ? new Response(files[path], { status: 200 }) : new Response("not found", { status: 404 });
    },
  });
  const reportEnv = (overrides = {}) => env(db, { ASSETS: assets({ "/funding-report.md": REPORT }), ACCESS_SERVICE_CN: CN, ...overrides });

  test("off by default: 404 for me, 403 for the service token", async () => {
    let res = await worker.fetch(request("/api/funding/report", { token: userToken }), reportEnv());
    assert.equal(res.status, 404);
    res = await worker.fetch(request("/api/funding/report", { token: serviceToken }), reportEnv());
    assert.equal(res.status, 403);
  });

  test("on: the build's Markdown as is, to me and to n8n's token; read only", async () => {
    const on = reportEnv({ FUNDING_REPORT_ROUTE: "on" });
    for (const token of [userToken, serviceToken]) {
      const res = await worker.fetch(request("/api/funding/report", { token }), on);
      assert.equal(res.status, 200);
      assert.match(res.headers.get("Content-Type"), /^text\/markdown/);
      assert.equal(res.headers.get("Cache-Control"), "no-store");
      assert.equal(await res.text(), REPORT);
    }
    const post = await worker.fetch(request("/api/funding/report", { method: "POST", token: userToken, body: {} }), on);
    assert.equal(post.status, 405);
    // The service token still reaches nothing else.
    const other = await worker.fetch(request("/api/applications", { token: serviceToken }), on);
    assert.equal(other.status, 403);
  });

  test("on, but no report in the site yet: 404 that says why; no token: 401", async () => {
    const on = reportEnv({ FUNDING_REPORT_ROUTE: "on", ASSETS: assets({}) });
    const res = await worker.fetch(request("/api/funding/report", { token: userToken }), on);
    assert.equal(res.status, 404);
    assert.deepEqual(await res.json(), { error: "no funding report: rebuild the dashboard" });
    assert.equal((await worker.fetch(request("/api/funding/report"), on)).status, 401);
  });
});
