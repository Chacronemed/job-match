/* Leads « Télécharger le rapport »: the Markdown report of the leads the view shows, built in
   the page from data.json alone. Everything was decided in Python (funding/report.py): the
   hiring signal, the digest's rank and its filters. This file only counts and formats.
   Amount, round and investors appear only when their evidence sentence is there; anything
   else is « non communiqué ». Pure functions, no DOM: shared by the page and the Node tests. */
(function (root) {
  "use strict";

  var UNKNOWN = "non communiqué";
  var LABEL = { devops: "recrute DevOps", tech: "recrute tech", none: "aucun signal" };
  var EXCLUDED = { country: "pays", amount: "montant", sector: "secteur" };
  var SYMBOL = { EUR: "€", USD: "$", GBP: "£" };

  /* External text in Markdown: one line, no markup it could inject. */
  function md(text) {
    return String(text === null || text === undefined ? "" : text)
      .replace(/\s+/g, " ").trim().replace(/[\\`*_[\]<>|#]/g, "\\$&");
  }

  function mdLink(text, url) {
    if (!/^https?:\/\/[^/\s]/i.test(url || "")) return md(text);
    return "[" + md(text) + "](<" + String(url).replace(/ /g, "%20").replace(/</g, "%3C").replace(/>/g, "%3E") + ">)";
  }

  /* « 12 M€ », « 1,5 Md€ », « 300 k$ »: the page's own style (app.js fmtAmount). */
  function formatAmount(amount, currency) {
    var n = amount, unit = "";
    if (n >= 1e9) { n /= 1e9; unit = " Md"; }
    else if (n >= 1e6) { n /= 1e6; unit = " M"; }
    else if (n >= 1e3) { n /= 1e3; unit = " k"; }
    var num = String(Math.round(n * 10) / 10).replace(".", ",");
    if (!currency) return num + unit + " (devise non communiquée)";
    var sym = SYMBOL[currency];
    return num + unit + (sym ? (unit ? "" : " ") + sym : " " + currency);
  }

  function ev(l) { return l.evidence || {}; }

  function amountOf(l) {
    return l.amount !== null && l.amount !== undefined && ev(l).amount ? formatAmount(l.amount, l.currency) : null;
  }

  function roundLabel(r) {
    if (!r) return null;
    if (r.indexOf("series ") === 0) return "Série " + r.slice(7).toUpperCase();
    return r.charAt(0).toUpperCase() + r.slice(1);
  }

  function roundOf(l) { return l.round && ev(l).round ? roundLabel(l.round) : null; }

  function investorsOf(l) { return l.investors && l.investors.length && ev(l).investors ? l.investors : []; }

  function proofOf(l) {
    var e = ev(l);
    return e.amount || e.round || e.company || Object.keys(e).map(function (k) { return e[k]; })[0] || null;
  }

  function dayOf(l) { return String(l.published_at || l.created_at || "").slice(0, 10); }

  /* Most frequent first, « non communiqué » last. */
  function ranked(values) {
    var counts = {};
    values.forEach(function (v) { counts[v] = (counts[v] || 0) + 1; });
    return Object.keys(counts).sort(function (a, b) {
      return (a === UNKNOWN) - (b === UNKNOWN) || counts[b] - counts[a] || (a < b ? -1 : a > b ? 1 : 0);
    }).map(function (k) { return [k, counts[k]]; });
  }

  function table(title, head, rows) {
    var out = ["### " + title, ""];
    if (!rows.length) return out.concat(["Aucun lead.", ""]);
    out.push("| " + head + " | Leads |", "|---|---:|");
    rows.forEach(function (r) { out.push("| " + md(r[0]) + " | " + r[1] + " |"); });
    return out.concat([""]);
  }

  function careers(l) {
    var parts = [];
    if (l.careers_url) parts.push(mdLink("page carrière", l.careers_url));
    if (l.ats) parts.push("ATS " + md(l.ats));
    return parts.join(" · ") || "aucune connue";
  }

  function devopsJobs(l) {
    var n = l.devops_count || 0;
    if (!n) return "0";
    var shown = (l.devops_jobs || []).map(function (j) { return mdLink(j.title, j.url); }).join(", ");
    var more = n > (l.devops_jobs || []).length ? " (+" + (n - l.devops_jobs.length) + ")" : "";
    return n + " : " + shown + more;
  }

  function whyTech(l) {
    var parts = [];
    if (l.tech_count) parts.push(l.tech_count + " offre(s) tech collectée(s)");
    if (l.tech_term) parts.push("l'article annonce des recrutements (« " + l.tech_term + " »)");
    return parts.join(" ; ");
  }

  /* `leads`: data.json's leads; `opts`: {generatedAt, top}. */
  function buildMarkdown(leads, opts) {
    opts = opts || {};
    var top = opts.top || 20;
    var day = String(opts.generatedAt || "").slice(0, 10);
    var totals = {}, verified = 0, unverified = 0, excluded = {}, signals = { devops: 0, tech: 0, none: 0 };
    leads.forEach(function (l) {
      if (l.amount !== null && l.amount !== undefined) {
        if (ev(l).amount) { var c = l.currency || ""; totals[c] = (totals[c] || 0) + l.amount; verified += 1; }
        else unverified += 1;
      }
      if (l.excluded) excluded[l.excluded] = (excluded[l.excluded] || 0) + 1;
      else signals[l.signal in signals ? l.signal : "none"] += 1;
    });
    var kept = leads.filter(function (l) { return !l.excluded && typeof l.rank === "number"; })
      .sort(function (a, b) { return a.rank - b.rank; });
    var totalText = Object.keys(totals).sort(function (a, b) { return (a !== "EUR") - (b !== "EUR") || (a < b ? -1 : 1); })
      .map(function (c) { return formatAmount(totals[c], c || null); }).join(" + ");
    var excludedText = Object.keys(excluded).sort().map(function (k) { return (EXCLUDED[k] || k) + " " + excluded[k]; }).join(", ");
    var out = [
      "# Leads de financement" + (day ? " — rapport du " + day : ""),
      "",
      "> Calculé dans le navigateur à partir des " + leads.length + " leads affichés. Une levée n'est pas une offre d'emploi. Montant, tour et investisseurs ne sont donnés que lorsque l'article contient la phrase qui les dit ; sinon « " + UNKNOWN + " ».",
      "",
      "## Résumé",
      "",
      "- Leads : **" + leads.length + "**" + (excludedText ? " (exclus par les filtres du digest : " + excludedText + ")" : ""),
      "- Montant total vérifié : **" + (totalText ? totalText + " (" + verified + " levée(s) avec phrase de preuve)" : UNKNOWN) + "**",
    ];
    if (unverified) out.push("- Montants sans phrase de preuve, hors total : " + unverified);
    out.push("- Signal de recrutement : " + ["devops", "tech", "none"].map(function (s) { return LABEL[s] + " " + signals[s]; }).join(" · "), "");
    out = out.concat(
      table("Par tour", "Tour", ranked(leads.map(function (l) { return roundOf(l) || UNKNOWN; }))),
      table("Par secteur", "Secteur", ranked(leads.map(function (l) { return l.sector || UNKNOWN; }))),
      table("Par mois", "Mois", ranked(leads.map(function (l) { return dayOf(l).slice(0, 7) || UNKNOWN; }))
        .sort(function (a, b) { return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0; }))
    );
    var shown = kept.slice(0, top);
    out.push("## Top " + shown.length + " des leads priorisés", "");
    if (!shown.length) out.push("Aucun lead.", "");
    shown.forEach(function (l, i) {
      var inv = investorsOf(l), proof = proofOf(l), hiring = ev(l).hiring || l.hiring;
      out.push(
        "### " + (i + 1) + ". " + md(l.company) + " — " + (LABEL[l.signal] || LABEL.none),
        "",
        "- Date : " + (dayOf(l) || UNKNOWN) + " · Montant : " + md(amountOf(l) || UNKNOWN) + " · Tour : " + md(roundOf(l) || UNKNOWN),
        "- Investisseurs : " + (inv.length ? md(inv.join(", ")) : UNKNOWN),
        "- Secteur : " + md(l.sector || UNKNOWN),
        "- Preuve : " + (proof ? "« " + md(proof) + " »" : "aucune phrase enregistrée")
      );
      if (hiring) out.push("- Recrutement annoncé : « " + md(hiring) + " »");
      out.push(
        "- Page carrière / ATS : " + careers(l),
        "- Offres DevOps/Cloud collectées : " + devopsJobs(l),
        "- Autres offres tech collectées : " + (l.tech_count || 0),
        "- Article : " + mdLink(l.article_title || "lien", l.article_url),
        ""
      );
    });
    var contact = kept.filter(function (l) { return l.signal === "tech"; });
    out.push("## À contacter", "", "Signal de recrutement tech, aucune offre DevOps/Cloud collectée : une candidature spontanée est possible.", "");
    if (!contact.length) out.push("Aucun lead dans ce cas.", "");
    else {
      out.push("| Entreprise | Pourquoi | Page carrière / ATS | Article |", "|---|---|---|---|");
      contact.forEach(function (l) {
        out.push("| " + md(l.company) + " | " + md(whyTech(l)) + " | " + careers(l) + " | " + mdLink("article", l.article_url) + " |");
      });
      out.push("");
    }
    return out.join("\n");
  }

  function fileName(generatedAt) {
    var day = String(generatedAt || "").slice(0, 10);
    return "leads-rapport" + (/^\d{4}-\d{2}-\d{2}$/.test(day) ? "-" + day : "") + ".md";
  }

  var api = { buildMarkdown: buildMarkdown, fileName: fileName, formatAmount: formatAmount, md: md, mdLink: mdLink };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.JMLeadsReport = api;
})(this);
