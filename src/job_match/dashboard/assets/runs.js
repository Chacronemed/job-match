/* Exécutions: the AI passes and the collection runs, as funnels. */
(function (JM) {
  "use strict";

  /* RejectionReason (domain/models.py) and the source keys, as the rest of the page says them. */
  var REASON_TEXT = {
    EXPERIENCE: "trop d’expérience demandée", CONTRACT: "contrat", LOCATION: "lieu", TITLE: "intitulé",
    NOT_RELEVANT: "hors sujet", RESERVED_RQTH: "réservée RQTH", ROME: "hors métier (code ROME)",
    REMOTE_UK_ONLY: "remote réservé au Royaume-Uni"
  };
  var SOURCE_TEXT = { france_travail: "France Travail", adzuna: "Adzuna", jooble: "Jooble", ats: "Pages carrière" };
  /* Coverage (ADR 0032): the markets of the run summary, and the ATS of the boards. */
  var MARKET_RUN_TEXT = { FR: "🇫🇷 France", BE: "🇧🇪 Belgique", UK: "Remote UK-EU",
    UK_EU: "Royaume-Uni / Europe", OTHER: "autre pays", UNKNOWN: "lieu illisible" };
  var ATS_RUN_TEXT = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby", workday: "Workday",
    smartrecruiters: "SmartRecruiters", talentsoft: "Talentsoft", teamtailor: "Teamtailor",
    recruitee: "Recruitee", workable: "Workable", personio: "Personio", jsonld: "JSON-LD" };
  /* The same words as adapters/jobs/workday.py STATUS_TEXT (a test keeps them equal). */
  var WORKDAY_STATUS = { ok: "OK", capped: "OK, plafond d'appels atteint", skipped: "sauté par fréquence",
    blocked: "bloqué anti-robot", error: "erreur" };

  /* Source health (pipelines/health.py STATUS_TEXT, a test keeps them equal): what each
     source and each board did at the latest collection. A dot plus a word (DESIGN.md). */
  var HEALTH_TEXT = { ok: "OK", degraded: "Dégradé", blocked: "Bloqué", limited: "Limité",
    unavailable: "Indisponible", skipped: "Sauté", unknown: "Inconnu" };
  var HEALTH_HUE = { ok: "var(--green-9)", degraded: "var(--amber-9)", limited: "var(--amber-9)",
    blocked: "var(--red-9)", unavailable: "var(--red-9)", skipped: "var(--ink-3)", unknown: "var(--ink-3)" };
  /* Worst first in a list of boards: what needs a look is on top. */
  var HEALTH_ORDER = ["unavailable", "blocked", "degraded", "limited", "unknown", "skipped", "ok"];
  var ISSUE = ["unavailable", "blocked", "degraded", "limited"];

  /* From the other files (app.js first; the screens after it): values are read once,
     functions through the namespace at call time, so the load order never matters. */
  var S = JM.S;
  var byId = function () { return JM.byId.apply(null, arguments); };
  var clear = JM.clear;
  var el = JM.el;
  var U = JM.U;
  var fmtDateTime = function () { return JM.fmtDateTime.apply(null, arguments); };
  var runs = JM.runs;
  var track = JM.track;
  /* ---------- runs ---------- */

  function seg(cls, value, total, label, inner) {
    var s = el("div", { class: "seg " + cls, role: "img", "aria-label": label + ": " + value });
    s.style.width = total > 0 ? (100 * value / total) + "%" : "0%";
    s.title = label + ": " + value;
    if (inner) s.appendChild(inner);
    return s;
  }

  function stat(label, value) {
    return el("span", null, [label + " ", el("b", { text: String(value) })]);
  }

  /* « Rerank IA » (ADR 0016): the cron passes the Worker recorded, newest first, from
     /api/applications. A stopped pass shows its HTTP status in red; nothing else is known. */
  function renderAiRuns() {
    var list = byId("ai-runs-list");
    clear(list);
    var runs = track.aiRuns || [];
    byId("ai-runs-empty").hidden = runs.length > 0;
    runs.forEach(function (r) {
      var line = S.aiRunLine(r);
      var head = el("div", { class: "run-head" }, [
        el("span", { class: "run-date", text: r.started_at ? fmtDateTime(r.started_at) : "—" }),
        el("span", { class: "badge" + (line.bad ? " badge-bad" : " badge-ok"), text: line.label }),
        r.provider ? el("span", { class: "run-fetched", text: r.provider === "workers_ai" ? "Workers AI" : "Claude" }) : null
      ]);
      var stats = el("p", { class: "run-stats" }, line.stats.map(function (s) { return stat(s.label, s.value); }));
      list.appendChild(el("article", { class: "run run-ai" }, [head, stats]));
    });
  }

  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  function healthWord(status) {
    return el("span", { class: "health-status", "data-status": status }, [
      U.dot(HEALTH_HUE[status] || "var(--ink-3)"), el("b", { text: HEALTH_TEXT[status] || status || "?" })
    ]);
  }

  /* « dernière lecture … · dernier succès … »: a date, or that none is in the window. */
  function healthDates(unit, window) {
    var none = "aucun sur les " + window + " dernières collectes";
    return el("span", { class: "health-dates" }, [
      "dernière lecture ", el("b", { text: unit.last_attempt ? fmtDateTime(unit.last_attempt) : "aucune" }),
      " · dernier succès ", el("b", { text: unit.last_success ? fmtDateTime(unit.last_success) : none })
    ]);
  }

  /* The counters a unit carries, in the page's words; a run stored before they existed has
     fewer of them and shows fewer, never a zero it did not measure. */
  function healthCounts(unit) {
    var parts = [];
    if ("listed" in unit) parts.push(plural(unit.listed || 0, "listée", "listées"));
    if ("fetched" in unit) parts.push(plural(unit.fetched || 0, "récupérée", "récupérées"));
    if ("new" in unit) parts.push(plural(unit["new"] || 0, "nouvelle", "nouvelles"));
    if ("eligible" in unit) parts.push(plural(unit.eligible || 0, "éligible", "éligibles"));
    if (unit.failed) parts.push(plural(unit.failed, "requête en échec", "requêtes en échec"));
    return parts.join(", ");
  }

  /* « Santé des sources »: one line per source, its boards folded under it, the ones that
     need a look first. Hidden when no collection is stored. */
  function renderHealth() {
    var health = (JM.data && JM.data.health) || {};
    var sources = health.sources || [];
    var box = byId("health");
    var list = byId("health-list");
    clear(list);
    box.hidden = !sources.length;
    if (!sources.length) return;
    byId("health-sub").textContent = "À la dernière collecte (" + fmtDateTime(health.latest) + "), sur " +
      plural(health.runs || 0, "collecte enregistrée", "collectes enregistrées");
    sources.forEach(function (s) {
      var row = el("article", { class: "health-row", "data-source": s.source, "data-status": s.status });
      row.appendChild(el("div", { class: "health-head" }, [
        el("span", { class: "health-name", text: s.label || s.source }),
        healthWord(s.status),
        s.reason ? el("span", { class: "health-reason", text: s.reason }) : null
      ]));
      var counts = healthCounts(s);
      row.appendChild(el("p", { class: "health-meta" }, [healthDates(s, health.runs || 0), counts ? el("span", { text: counts }) : null]));
      var boards = (s.boards || []).slice().sort(function (a, b) {
        return HEALTH_ORDER.indexOf(a.status) - HEALTH_ORDER.indexOf(b.status) ||
          String(a.label).localeCompare(String(b.label), "fr");
      });
      if (boards.length) {
        var tally = HEALTH_ORDER.map(function (status) {
          var n = boards.filter(function (b) { return b.status === status; }).length;
          if (!n) return null;
          return n + " " + (status === "ok" ? "OK" : HEALTH_TEXT[status].toLowerCase() + (n > 1 ? "s" : ""));
        }).filter(Boolean);
        var line = function (b) {
          /* Counters only where the board answered: a board that did not has none to show. */
          var answered = b.status === "ok" || b.status === "degraded" || b.status === "limited";
          var counts = answered ? healthCounts(b) : "";
          return el("li", { "data-board": b.board, "data-status": b.status }, [
            (b.label || b.board) + " : ", healthWord(b.status),
            b.reason ? " (" + b.reason + ")" : "",
            counts ? " · " + counts : "",
            b.status !== "ok" ? el("span", { class: "health-last", text: " · " + (b.last_success
              ? "dernier succès " + fmtDateTime(b.last_success)
              : "aucun succès sur les " + (health.runs || 0) + " dernières collectes") }) : null
          ]);
        };
        /* The boards that need a look stay in view; the others (read, or not due today) fold. */
        var issues = boards.filter(function (b) { return ISSUE.indexOf(b.status) !== -1; });
        if (issues.length) row.appendChild(el("ul", { class: "health-issues" }, issues.map(line)));
        var fold = el("details", { class: "run-companies health-boards" }, [
          el("summary", { text: "Par board (" + boards.length + ") : " + tally.join(", ") })
        ]);
        fold.appendChild(el("ul", null, boards.filter(function (b) { return ISSUE.indexOf(b.status) === -1; }).map(line)));
        row.appendChild(fold);
      }
      list.appendChild(row);
    });
  }

  function renderRuns() {
    renderHealth();
    var list = byId("runs-list");
    clear(list);
    byId("runs-rowcount").textContent = runs.length + " dernières exécutions · la plus récente d’abord";
    byId("runs-empty").hidden = runs.length > 0;
    runs.forEach(function (r) {
      var card = el("article", { class: "run" });
      var head = el("div", { class: "run-head" });
      head.appendChild(el("span", { class: "run-date", text: fmtDateTime(r.started_at) }));
      if (r.pipeline === "jobs_reprocess") head.appendChild(el("span", { class: "badge badge-reprocess", text: "retraitement" }));
      if (r.errors) head.appendChild(el("span", { class: "badge", text: r.errors + " erreur(s)" }));
      head.appendChild(el("span", { class: "run-fetched" }, [r.pipeline === "jobs_reprocess" ? "lues " : "récupérées ", el("b", { text: String(r.fetched) })]));
      card.appendChild(head);

      /* Source outage guard (ADR 0027): the sources (or ATS boards) the run read as down, so
         none of their offers was closed that day. One line each, the reason in full. */
      (r.outages || []).forEach(function (o) {
        var scope = (o.boards && o.boards.length) ? " (" + o.boards.length + " board(s))" : "";
        card.appendChild(el("p", { class: "run-outage", role: "status", "data-source": o.source }, [
          el("b", { text: (o.label || o.source) + scope + " indisponible — clôtures suspendues" }),
          " : " + (o.reason || "")
        ]));
      });

      var total = r.fetched || 0;
      var funnel = el("div", { class: "funnel" });
      funnel.appendChild(seg("seg-rejected", r.rejected, total, "Rejetées"));
      funnel.appendChild(seg("seg-duplicates", r.duplicates, total, r.pipeline === "jobs_reprocess" ? "Nouveaux doublons" : "Doublons"));
      var strongInner = el("i", { title: "Fortes : " + r.strong });
      strongInner.style.width = r.eligible > 0 ? (100 * r.strong / r.eligible) + "%" : "0%";
      funnel.appendChild(seg("seg-eligible", r.eligible, total, "Éligibles (" + r.strong + " fortes)", strongInner));
      funnel.appendChild(seg("seg-stretch", r.stretch, total, "À tenter"));
      card.appendChild(funnel);

      var stats = el("p", { class: "run-stats" });
      stats.appendChild(stat("rejetées", r.rejected));
      stats.appendChild(stat(r.pipeline === "jobs_reprocess" ? "nouveaux liens" : "doublons", r.duplicates));
      stats.appendChild(stat("éligibles", r.eligible));
      stats.appendChild(stat("fortes", r.strong));
      stats.appendChild(stat("à tenter", r.stretch));
      if (r.api_calls) stats.appendChild(stat("appels API", r.api_calls));
      if (r.checked) stats.appendChild(stat("vérifiées à la source", r.checked));
      if (r.closed) stats.appendChild(stat("fermées", r.closed));
      if (r.suspended) stats.appendChild(stat("clôtures suspendues", r.suspended));
      /* Auto-archived applications (ADR 0028): the day's new ones, the total in the title. */
      if (r.archived_today || r.archived) {
        var arch = stat("candidatures archivées aujourd’hui", r.archived_today || 0);
        arch.title = (r.archived || 0) + " archivée(s) au total";
        arch.className = "run-archived";
        stats.appendChild(arch);
      }
      if (r.self_links_dropped) stats.appendChild(stat("auto-liens supprimés", r.self_links_dropped));
      if (r.stale_links_dropped) stats.appendChild(stat("liens obsolètes supprimés", r.stale_links_dropped));
      card.appendChild(stats);

      /* The pipeline's codes in the page's words (IMPECCABLE_AUDIT E1); an unknown code shows as is. */
      var reasons = Object.keys(r.rejected_by_reason || {}).sort(function (a, b) {
        return r.rejected_by_reason[b] - r.rejected_by_reason[a];
      });
      if (reasons.length) {
        var p = el("p", { class: "run-reasons" }, ["Rejets par motif (une offre peut échouer à plusieurs filtres) : "]);
        reasons.forEach(function (k, i) {
          if (i) p.appendChild(document.createTextNode(" · "));
          /* label and count stay together on one line (no number alone at a line's start) */
          p.appendChild(el("span", { class: "run-reason" }, [(REASON_TEXT[k] || k.toLowerCase()) + "\u00a0", el("b", { text: String(r.rejected_by_reason[k]) })]));
        });
        card.appendChild(p);
      }

      var sources = Object.keys(r.by_source || {}).sort();
      if (sources.length > 1 || (sources.length === 1 && r.pipeline === "jobs")) {
        var sp = el("p", { class: "run-sources" });
        sources.forEach(function (name) {
          var s = r.by_source[name] || {};
          var parts = [
            (SOURCE_TEXT[name] || name) + " : ",
            el("b", { text: String(s.fetched || 0) }), " récupérées, ",
            el("b", { text: String(s.eligible || 0) }), " éligibles, ",
            el("b", { text: String(s.calls || 0) }), " appels"
          ];
          /* The closure counters per source (ADR 0027), on runs that stored them. */
          if ("checked" in s) {
            parts.push(", ", el("b", { text: String(s.checked || 0) }), " vérifiées, ",
              el("b", { text: String(s.closed || 0) }), " fermées");
            if (s.suspended) parts.push(", ", el("b", { text: String(s.suspended) }), " clôtures suspendues");
          }
          sp.appendChild(el("span", { class: "run-source", "data-source": name }, parts));
        });
        card.appendChild(sp);
      }

      /* The company boards (source ats, ADR 0020): fetched / eligible per company, the
         busiest first; a board that answered nothing is not listed. Folded: 30+ lines. */
      Object.keys(r.by_company || {}).sort().forEach(function (name) {
        var per = r.by_company[name] || {};
        var names = Object.keys(per).sort(function (a, b) {
          return (per[b].fetched || 0) - (per[a].fetched || 0) || a.localeCompare(b, "fr");
        });
        if (!names.length) return;
        var box = el("details", { class: "run-companies" }, [
          el("summary", { text: (name === "ats" ? "Pages carrière" : name) + " par entreprise (" + names.length + ")" })
        ]);
        var ul = el("ul");
        names.forEach(function (c) {
          ul.appendChild(el("li", null, [
            c + " : ",
            el("b", { text: String(per[c].fetched || 0) }), " récupérées, ",
            el("b", { text: String(per[c].eligible || 0) }), " éligibles"
          ]));
        });
        box.appendChild(ul);
        card.appendChild(box);
      });
      /* The Workday boards (ADR 0020, amendment 2026-11-20, part 2): each is read once a week,
         within a call cap, and stopped at once when the edge serves its anti-robot page.
         One line per board: OK / sauté par fréquence / bloqué anti-robot. */
      var wd = r.workday_boards || [];
      if (wd.length) {
        var count = function (statuses) {
          return wd.filter(function (b) { return statuses.indexOf(b.status) !== -1; }).length;
        };
        var blocked = count(["blocked"]), skipped = count(["skipped"]);
        var wbox = el("details", { class: "run-companies run-workday" }, [
          el("summary", { text: "Workday par board (" + wd.length + ") : " +
            count(["ok", "capped"]) + " OK, " + skipped + " sauté" + (skipped > 1 ? "s" : "") +
            " par fréquence, " + blocked + " bloqué" + (blocked > 1 ? "s" : "") + " anti-robot" })
        ]);
        var wul = el("ul");
        wd.forEach(function (b) {
          var text = WORKDAY_STATUS[b.status] || b.status || "?";
          if (b.status === "skipped" && b.due_in) text += " (prochaine lecture dans " + b.due_in + " j)";
          var parts = [(b.company || "?") + " : ", el("b", { text: text })];
          if (b.status !== "skipped") {
            parts.push(", " + (b.calls || 0) + " appel" + (b.calls === 1 ? "" : "s") +
              ", " + (b.listed || 0) + " listées, " + (b.fetched || 0) + " lues");
          }
          wul.appendChild(el("li", { "data-status": b.status || "" }, parts));
        });
        wbox.appendChild(wul);
        card.appendChild(wbox);
      }
      /* Coverage (ADR 0032): what each market gave this run, then the companies with a board
         per market and ATS. Runs stored before it have neither: nothing is shown. */
      var markets = Object.keys(r.by_market || {});
      var covered = Object.keys(r.coverage || {});
      if (markets.length || covered.length) {
        var cov = el("div", { class: "run-coverage" });
        if (markets.length) {
          var mp = el("p", { class: "run-markets" }, ["Par marché : "]);
          markets.forEach(function (m, i) {
            var c = r.by_market[m] || {};
            if (i) mp.appendChild(document.createTextNode(" · "));
            var parts = [(MARKET_RUN_TEXT[m] || m) + "\u00a0", el("b", { text: String(c.fetched || 0) }),
              " récupérées, ", el("b", { text: String(c.eligible || 0) }), " éligibles"];
            if (c.to_verify) parts.push(" dont ", el("b", { text: String(c.to_verify) }), " à vérifier");
            mp.appendChild(el("span", { class: "run-market", "data-market": m }, parts));
          });
          cov.appendChild(mp);
        }
        if (covered.length) {
          var covTotal = 0;
          covered.forEach(function (c) {
            Object.keys(r.coverage[c] || {}).forEach(function (a) { covTotal += r.coverage[c][a] || 0; });
          });
          var cbox = el("details", { class: "run-companies run-coverage-boards" }, [
            el("summary", { text: "Couverture : " + covTotal + " entreprise" + (covTotal > 1 ? "s" : "") + " avec une page carrière lue" })
          ]);
          var cul = el("ul");
          covered.forEach(function (c) {
            var per = r.coverage[c] || {};
            var ats = Object.keys(per).sort(function (a, b) { return (per[b] || 0) - (per[a] || 0) || a.localeCompare(b); });
            var n = ats.reduce(function (sum, a) { return sum + (per[a] || 0); }, 0);
            cul.appendChild(el("li", { "data-country": c }, [
              (MARKET_RUN_TEXT[c] || c) + " : ", el("b", { text: String(n) }), " — " +
              ats.map(function (a) { return (ATS_RUN_TEXT[a] || a) + " " + per[a]; }).join(", ")
            ]));
          });
          cbox.appendChild(cul);
          cov.appendChild(cbox);
        }
        card.appendChild(cov);
      }
      list.appendChild(card);
    });
  }

  /* Shared with the other files. */
  JM.HEALTH_TEXT = HEALTH_TEXT;
  JM.renderAiRuns = renderAiRuns;
  JM.renderRuns = renderRuns;
})(window.JM);
