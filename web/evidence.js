// Evidence presentation is shared by the reader views. It never infers support.
(function (root) {
  "use strict";
  root.EditionEvidence = { create: function (D, el, $, plural) {
  // A story can run under an outlet's own title, which isn't AI-generated, so say whose it is.
  function borrowedHeadline(s) {
    var headline = (s.checks || {}).headline || {}, source = (headline.sources || [])[0];
    if (headline.from !== "outlet" || !source) return "";
    return " Headline from " + ((D.sources[source.source_id] || {}).name || source.source_id) + ".";
  }
  function provenanceWords(s) {
    var writer = s.written_by || "";
    return !writer ? "Summary provenance was not recorded in this edition."
      : /mock/i.test(writer) ? "Sample summary. Invented demonstration data."
      : /fallback/i.test(writer) ? "Automated fallback summary from source material." + borrowedHeadline(s)
      : "AI-generated summary." + borrowedHeadline(s) + " Check the original reporting.";
  }
  function provenance(s) { return el("p", { className: "provenance", text: provenanceWords(s) }); }
  // Whether a summary was written the usual way, so a list can say so once instead of on every story.
  function usual(s) { return provenanceWords(s) === "AI-generated summary. Check the original reporting."; }
  function claimEvidence(s) {
    var claims = (s.checks || {}).claims || [];
    var box = el("details", { className: "claim-evidence" }, [el("summary", { text: "Sources behind each statement" })]);
    if (!claims.length) box.appendChild(el("p", { className: "hint", text: "Statement-level evidence was not recorded for this edition. The original reports are linked below." }));
    claims.forEach(function (claim) {
      var section = el("section", {}, [el("p", { text: claim.text }), el("p", { className: "hint", text:
        claim.status === "model-supported" ? "The model marked this supported. This is not an independent fact check."
        : claim.status === "numbers-only" ? "Numbers matched source text; the claim was not verified by a model." : "This statement has not been verified." })]);
      (claim.sources || []).forEach(function (source) {
        section.appendChild(el("blockquote", { text: source.quote }));
        section.appendChild(el("a", { href: source.url, target: "_blank", rel: "noopener", text: (D.sources[source.source_id] || {}).name || source.source_id }));
      });
      box.appendChild(section);
    });
    return box;
  }
  function renderHealth() {
    var box = $("coverage-health"), ids = Object.keys(D.sources), down = D.feeds_down || [];
    var windowInfo = D.collection_window || {};
    box.innerHTML = "";
    var known = D.coverage_known === true;
    box.appendChild(el("p", { text: known ? plural(ids.length - down.length, "source", "sources") + " read; " + down.length + " unavailable."
      : "Collection health was not fully recorded for this edition." }));
    if (windowInfo.start && windowInfo.end) box.appendChild(el("p", { text: "Collection window (UTC): " + windowInfo.start + " to " + windowInfo.end + "." }));
    if (down.length) box.appendChild(el("p", { text: "Could not read: " + down.map(function (id) { return (D.sources[id] || {}).name || id; }).join(", ") + "." }));
    var provisional = ids.filter(function (id) { var src = D.sources[id]; return src.type !== "primary" && src.lean !== "unrated" && (!src.ratings || !Object.keys(src.ratings).length); });
    box.appendChild(el("p", { text: (provisional.length ? plural(provisional.length, "outlet label is a provisional starting assumption", "outlet labels are provisional starting assumptions") + ". " : "") + "RSS feeds do not contain everything an outlet publishes. No match in a feed does not establish that an outlet ignored a story." }));
    box.appendChild(el("a", { href: "#how-it-works", text: "Inspect the sources and selection rules" }));
  }

    return { provenance: provenance, usual: usual, claims: claimEvidence, health: renderHealth };
  } };
})(globalThis);
