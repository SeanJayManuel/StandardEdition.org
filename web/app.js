// The Standard Edition reader page. The rubric and settings it applies are in core.js.
(function () {
  "use strict";
  var D = window.STANDARD_EDITION;
  var R = D.rubric;
  var PARTS = [
    ["breadth", "Breadth"], ["record", "Government record"], ["coverage", "Coverage"], ["diversity", "Diversity"]
  ];
  var C = window.EditionCore.create(D);
  var SPECTRUM = window.EditionCore.SPECTRUM;
  var WEIGHT_PARTS = window.EditionCore.WEIGHT_PARTS;
  var DEFAULTS = C.DEFAULTS;
  var STORE_KEY = "standardedition.prefs.v3";
  var THRESHOLD_LABELS = { broad: "Broad", standard: "Standard", strict: "Strict" };
  var THRESHOLD_HINTS = {
    broad: "Includes stories that only one side of the spectrum covered.",
    standard: "Usually needs coverage from at least two of left, center and right.",
    strict: "Usually needs left, center and right, or two sides plus a government record."
  };
  var VIEWS = ["today", "all-stories", "outlets", "research", "how-it-works", "your-feed", "ledger", "about", "story", "blind-spots"];
  var KEY_WORDS = "Each mark represents an outlet in our feeds. Stripes mean no coverage found on that side in our collection window. A square marks a related government record. Coverage is not a measure of truth.";

  // Rubric and settings live in core.js, shared with the feed function.
  var lane = C.lane, scoreStory = C.scoreStory, select = C.select;
  var fromQuery = C.fromQuery, toQuery = C.toQuery;

  // web/sw.js marks the copy it keeps, so the page knows when it opened from one.
  var savedCopy = document.documentElement.hasAttribute("data-saved-copy");

  // What a settings link replaced, so the reader can go back to it.
  var replaced = null;

  function loadPrefs() {
    var address = new URLSearchParams(location.search), saved = null;
    // Settings saved under the site's earlier name are still read.
    try { saved = localStorage.getItem(STORE_KEY) || localStorage.getItem("boringnews.prefs.v3"); } catch (e) { /* storage unavailable */ }
    if (window.EditionCore.SETTINGS.some(function (x) { return address.has(x.name); })) {
      var linked = fromQuery(location.search);
      if (saved !== null && toQuery(fromQuery("?" + saved)) !== toQuery(linked)) replaced = saved;
      return linked;
    }
    if (saved !== null) return fromQuery("?" + saved);
    return JSON.parse(JSON.stringify(DEFAULTS));
  }
  function savePrefs(p) {
    var q = toQuery(p);
    try { localStorage.setItem(STORE_KEY, q); } catch (e) { /* storage unavailable */ }
    setAddress(location.pathname + (q ? "?" + q : "") + location.hash);
  }
  function setAddress(url) {
    if (window.self === window.top && /^https?:$/.test(location.protocol)) {
      try { history.replaceState(null, "", url); } catch (e) { /* ignore */ }
    }
  }

  // ---------- helpers
  function el(tag, attrs, children) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") n.textContent = attrs[k];
      else if (k === "className") n.className = attrs[k];
      else if (k === "style") n.setAttribute("style", attrs[k]);
      else if (attrs[k] !== null) n.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return n;
  }
  function $(id) { return document.getElementById(id); }
  function say(text) { $("announce").textContent = text; }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
  function listWords(arr) {
    return arr.length < 2 ? arr.join("") : arr.slice(0, -1).join(", ") + " and " + arr[arr.length - 1];
  }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }
  function longDate(iso) {
    return new Date(iso + "T12:00:00Z").toLocaleDateString("en-US",
      { weekday: "long", year: "numeric", month: "long", day: "numeric", timeZone: "UTC" });
  }
  function checkbox(id, label, checked, onChange) {
    var input = el("input", { type: "checkbox", id: id });
    input.checked = checked;
    input.addEventListener("change", function () { onChange(input.checked); });
    return el("label", { for: id }, [input, label]);
  }
  function toggleIn(list, value, on) {
    return on ? list.concat(value).sort() : list.filter(function (x) { return x !== value; });
  }
  function topicOrder() { return Object.keys(D.topics); }

  var prefs = loadPrefs();
  var storyPath = window.EditionCore.storyPath;

  var evidence = window.EditionEvidence.create(D, el, $, plural);
  var provenance = evidence.provenance, claimEvidence = evidence.claims, renderHealth = evidence.health;

  function partLabel(k) { return PARTS.filter(function (p) { return p[0] === k; })[0][1]; }
  function weightWords() {
    var w = C.weightsFor(prefs);
    return listWords(WEIGHT_PARTS.map(function (k) { return partLabel(k).toLowerCase() + " " + Math.round(w[k] * 100) + "%"; }));
  }
  function scoreWords(sc) { return "Score " + sc.total.toFixed(2) + (sc.custom ? " with your weights" : ""); }
  function sourceLine(articles) {
    var links = [];
    articles.forEach(function (a) {
      if (links.length) links.push(", ");
      links.push(el("a", { href: a.url, target: "_blank", rel: "noopener", text: D.sources[a.source_id] ? D.sources[a.source_id].name : a.source_id }));
    });
    return el("p", { className: "source-line" }, ["Sources: "].concat(links).concat("."));
  }

  // ---------- earlier days of a developing story
  // The index is a large file, so it's only fetched when a reader asks.
  function earlierDays(s, heading) {
    var label = "Earlier days of this story", done = false;
    var box = el("div", { className: "earlier", hidden: "", "aria-live": "polite" });
    var btn = el("button", { type: "button", className: "toggle earlier-toggle", "aria-expanded": "false", text: label });
    function say(text) { box.innerHTML = ""; box.appendChild(el("p", { className: "hint", text: text })); }
    function unavailable() {
      say(savedCopy ? "Earlier days need a connection. They aren't part of the saved copy." : "Earlier days aren't available right now. Try again later.");
    }
    function fill(idx) {
      var found = RS.earlier(idx, D.edition, s.id);
      if (!found) { unavailable(); return; }
      done = true;
      box.innerHTML = "";
      found.days.forEach(function (d) {
        box.appendChild(el("section", { className: "earlier-day" }, [
          el("p", { className: "topic", text: shortDate(d.date) + ", day " + d.day }),
          el(heading || "h4", { text: d.headline }),
          el("ul", { className: "bullets" }, d.bullets.map(function (b) { return el("li", { text: b }); })),
          sourceLine(d.articles)
        ]));
      });
      if (found.missing) box.appendChild(el("p", { className: "hint", text: plural(found.missing, "earlier day is", "earlier days are") + " older than the last 30 days of editions." }));
    }
    btn.addEventListener("click", function () {
      var open = box.hidden;
      box.hidden = !open;
      btn.setAttribute("aria-expanded", String(open));
      btn.textContent = open ? "Hide earlier days" : label;
      if (!open || done) return;
      say("Loading…");
      loadResearch().then(fill, unavailable);
    });
    return { button: btn, box: box };
  }

  // ---------- stories
  // A story appears twice (Today and All stories), so only one copy, in
  // All stories, carries the story-N id. A #story-N link opens the story page.
  // A past day's story carries its own sources and gap, from that day's edition.
  function gapOf(item) { return item.gap || C.coverageGap(item, prefs); }
  function outletsBySide(articles, sources) {
    var sides = {};
    SPECTRUM.forEach(function (l) { sides[l] = []; });
    articles.forEach(function (a) {
      var src = (sources || D.sources)[a.source_id];
      if (!src || src.type === "primary" || !sides[src.lean]) return;
      sides[src.lean].push(a);
    });
    return sides;
  }

  // What to call a side with no outlet in the story when it isn't a gap: it ran the news
  // in a separate report, or we can't tell. Empty for a real gap.
  function blank(gap, l) {
    return gap.apart.indexOf(l) >= 0 ? "separate" : gap.unreadSides.indexOf(l) >= 0 ? "unknown" : "";
  }

  // The scale: one colored segment per side, one tick per outlet. A side that ran
  // nothing is striped, so what wasn't covered is as visible as what was. A side
  // we couldn't fully read is left blank, because it may have run the story, and so
  // is one that ran it in a report outside the story.
  function scale(item, spoken) {
    var sides = outletsBySide(item.articles, item.sources), gap = gapOf(item);
    var missing = gap.missing.filter(function (l) { return gap.unreadSides.indexOf(l) < 0; });
    var words = "Covered by " + listWords(item.score.leans) +
      (gap.apart.length ? ". Covered in separate reports by " + listWords(gap.apart) : "") + (missing.length ? ". No coverage found in our feeds from " + listWords(missing) : "") +
      (gap.unreadSides.length ? ". Unknown for " + listWords(gap.unreadSides) : "");
    return el("span", { className: "scale", role: "img", "aria-label": spoken || words }, SPECTRUM.map(function (l) {
      var outlets = {};
      sides[l].forEach(function (a) { outlets[a.source_id] = true; });
      return el("span", { className: "side lean-" + l + " " + (sides[l].length ? "on" : blank(gap, l) ? "unread" : "gap") },
        Object.keys(outlets).map(function () { return el("i"); }));
    }));
  }
  // The count under each segment, so the scale says what it shows.
  function scaleCounts(item) {
    var sides = outletsBySide(item.articles, item.sources), gap = gapOf(item);
    return el("span", { className: "scale-counts", "aria-hidden": "true" }, SPECTRUM.map(function (l) {
      var outlets = {};
      sides[l].forEach(function (a) { outlets[a.source_id] = true; });
      var n = Object.keys(outlets).length;
      return el("span", { text: cap(l) + ": " + (n || blank(gap, l) || n) });
    }));
  }
  function coverage(item) {
    return el("span", { className: "coverage" }, [scale(item), scaleCounts(item)]);
  }
  // The picture beside a story, drawn from its coverage so it can't frame the
  // story: a circle per side, one ring per outlet, in the scale's order. It stays
  // ink, because the scale beside it carries the color and the words. Amber marks
  // a gap, here as everywhere.
  function plate(item) {
    var sides = outletsBySide(item.articles, item.sources), gap = gapOf(item), radius = 46;
    var marks = SPECTRUM.map(function (l, i) {
      var outlets = {}, at = 'cx="' + (62 + i * 38) + '" cy="72"';
      sides[l].forEach(function (a) { outlets[a.source_id] = true; });
      var n = Object.keys(outlets).length;
      if (!n) return "<circle class=\"plate-" + (blank(gap, l) ? "unread" : "gap") + "\" " + at + ' r="' + radius + '"/>';
      var step = radius / n;
      var out = '<circle class="plate-disc" ' + at + ' r="' + radius + '"/>';
      for (var ring = 0; ring < n; ring++) {
        out += '<circle class="plate-ring" ' + at + ' r="' + (radius - ring * step).toFixed(1) + '"/>';
      }
      return out;
    }).join("");
    var box = el("span", { className: "plate", "aria-hidden": "true" });
    box.innerHTML = '<svg viewBox="0 0 200 150"><rect class="plate-ground" width="200" height="150"/>' + marks +
      (item.score.hasRecord ? '<rect class="plate-record" x="168" y="120" width="16" height="16"/>' : "") + "</svg>";
    return box;
  }
  // The checked sentences, read in order as one short account.
  function summary(s) {
    return el("p", { className: "what", text: s.bullets.join(" ") });
  }
  function gapWords(item) {
    var gap = gapOf(item), words = gap.apart.length ? C.apartWords(gap) + ". " : "";
    if (gap.unreadSides.length) return words + C.unreadWords(gap) + ".";
    if (!gap.missing.length) return words.trim();
    return words + "No coverage found in the " + listWords(gap.missing).replace(" and ", " or ") + " feeds " + (gap.ours ? "we read." : "you kept.");
  }

  // What each side reported, for sides the reader kept. One side alone would only
  // repeat the story's summary, so it takes two.
  function sideSummaries(item) {
    var sides = outletsBySide(item.articles), written = item.story.sides || {};
    var kept = SPECTRUM.filter(function (l) { return sides[l].length && written[l]; });
    return kept.length > 1 ? written : null;
  }

  // Who ran it first among the outlets we read, and how many reports it rests on.
  function reportWords(item) {
    var news = item.articles.filter(function (a) { var s = D.sources[a.source_id]; return s && s.type !== "primary"; });
    var dated = news.filter(function (a) { return a.published_at; }).sort(function (a, b) {
      return new Date(a.published_at) - new Date(b.published_at);
    });
    var copies = news.filter(function (a) { return a.copy_of; }).length, words = [];
    if (dated.length > 1) {
      words.push(D.sources[dated[0].source_id].name + " was the first outlet we read to run this, on " +
        new Date(dated[0].published_at).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) + ".");
    }
    if (copies) words.push(plural(copies, "outlet", "outlets") + " repeated another's report, so this rests on " +
      plural(news.length - copies, "separate report", "separate reports") + ".");
    return words.join(" ");
  }

  // Who owns an outlet, linked to the page that says so. Editions from before
  // owners were recorded have none, and nothing is shown for them.
  function ownerLink(src) {
    return el("a", { href: src.owner.url, target: "_blank", rel: "noopener", text: src.owner.name });
  }
  function ownerLine(src, dated) {
    if (!src || !src.owner) return null;
    return el("span", { className: "owner" }, ["Owner: ", ownerLink(src),
      dated ? " " : null,
      dated ? el("span", { className: "when", text: "(checked " + shortDate(src.owner.checked) + ")" }) : null]);
  }
  // Two outlets with one owner aren't two independent sources, so the story says so.
  function sharedOwners(articles, sources) {
    var groups = {}, order = [];
    articles.forEach(function (a) {
      var src = sources[a.source_id];
      if (!src || src.type === "primary" || !src.owner) return;
      var key = "owner " + src.owner.name;
      if (!groups[key]) { groups[key] = []; order.push(key); }
      if (groups[key].indexOf(src) < 0) groups[key].push(src);
    });
    return order.filter(function (key) { return groups[key].length > 1; }).map(function (key) {
      var outlets = groups[key];
      return el("p", { className: "shared-owner" }, [listWords(outlets.map(function (src) { return src.name; })) +
        " have the same owner, ", ownerLink(outlets[0]), "."]);
    });
  }

  // A story's outlets, each side in its own column.
  function sideColumns(item) {
    var sides = outletsBySide(item.articles), said = sideSummaries(item);
    var gap = gapOf(item);
    function sourceName(id) { return D.sources[id] ? D.sources[id].name : id; }
    function noneWords(l, near) {
      if (gap.apart.indexOf(l) >= 0) return "Ran it in separate reports, which aren't part of this story:";
      if (gap.unreadSides.indexOf(l) < 0) return "No coverage found in the " + l + " feeds we read.";
      var failed = (D.feeds_down || []).some(function (id) { return D.sources[id] && D.sources[id].lean === l; });
      var why = D.coverage_known === false ? "we don't know which feeds could be read." : failed ? "a " + l + " feed couldn't be read." : "";
      return "Unknown: " + (!near ? why : (why ? why + " These" : "these") + " similar reports may be the same news:");
    }
    return el("div", { className: "sides" }, SPECTRUM.map(function (l) {
      var rows = sides[l], sure = gap.apart.indexOf(l) >= 0;
      // Only what the words above claim: a doubtful report isn't listed beside a sure one.
      var near = rows.length ? [] : (item.others || []).filter(function (a) { return D.sources[a.source_id].lean === l && a.sure === sure; });
      return el("div", { className: "side-col lean-" + l }, [
        el("h3", { text: cap(l) }),
        said && said[l] ? el("p", { className: "side-said", text: said[l].join(" ") }) : null,
        rows.length
          ? el("ul", {}, rows.map(function (a) {
              return el("li", {}, [el("span", { className: "who", text: D.sources[a.source_id].name +
                  (a.copy_of ? ", same report as " + sourceName(a.copy_of) : "") }),
                ownerLine(D.sources[a.source_id]),
                el("a", { href: a.url, target: "_blank", rel: "noopener", text: a.title })]);
            }))
          : el("p", { className: "none", text: noneWords(l, near.length) }),
        near.length ? el("ul", {}, near.map(function (a) {
          return el("li", {}, [el("span", { className: "who", text: sourceName(a.source_id) }), ownerLine(D.sources[a.source_id]),
            el("a", { href: a.url, target: "_blank", rel: "noopener", text: a.title })]);
        })) : null
      ]);
    }));
  }

  function topicLine(s, sc) {
    var line = el("p", { className: "topic" }, [el("span", { className: "topic-name", text: D.topics[s.topic] || s.topic })]);
    if (s.day > 1) line.appendChild(el("span", { className: "badge day", text: "Continuing story" }));
    if (sc.hasRecord) line.appendChild(el("span", { className: "badge", text: "Government record",
      title: "Backed by a law, rule, court ruling, vote or official statistics" }));
    else if (sc.hasStatement) line.appendChild(el("span", { className: "badge statement", text: "Government statement",
      title: "A government press release or announcement. It doesn't add to the score." }));
    return line;
  }
  function scoreRow(sc) {
    return el("li", { className: "score", text: scoreWords(sc) + ": " +
      PARTS.map(function (p) { return p[1].toLowerCase() + " " + sc.points[p[0]].toFixed(2); }).join(", ") +
      ". Your setting needs " + R.thresholds[prefs.threshold].toFixed(2) + "." });
  }
  function checksRow(s) {
    var ck = s.checks || {};
    if (!ck.method) return null;
    var dropped = ck.dropped || [];
    var note = el("li", { className: "checks" }, ["Verification (" + ck.method + "): " +
      plural(ck.checked || 0, "statement", "statements") + " checked. Number matching alone does not verify a claim. " +
      (dropped.length ? dropped.length + (dropped.length === 1 ? " was" : " were") + " removed:" : "Nothing removed.")]);
    if (dropped.length) {
      note.appendChild(el("ul", {}, dropped.map(function (d) {
        return el("li", {}, [el("s", { text: d.text }), " (" + d.reason + ")"]);
      })));
    }
    return note;
  }

  function storyNode(item, headlinesOnly, anchored, lead, place) {
    var s = item.story, sc = item.score, whole = place && place.whole;
    var node = el("article", { className: "story", id: anchored ? "story-" + s.id : null }, [topicLine(s, sc),
      el(lead ? "h2" : "h3", { className: "headline" }, [el("a", { href: "#story-" + s.id, text: s.headline })])]);
    var days = s.day > 1 && !lead ? earlierDays(s) : null;
    if (headlinesOnly) {
      if (days) { node.appendChild(el("div", { className: "meta" }, [days.button])); node.appendChild(days.box); }
      return node;
    }

    if (lead && sc.outlets) node.appendChild(whole ? subjectCoverage(place) : coverage(item));
    if (lead) node.appendChild(provenance(s));
    node.appendChild(lead ? summary(s) : el("ul", { className: "bullets" }, s.bullets.map(function (b) { return el("li", { text: b }); })));
    if (s.whats_next) node.appendChild(el("p", { className: "next" }, [el("b", { text: "What's next: " }), s.whats_next]));

    var meta = el("div", { className: "meta" });
    if (sc.outlets) {
      if (!lead) meta.appendChild(coverage(item));
      if (whole) meta.appendChild(el("span", { className: "coverage", text: ownCoverage(item) }));
      else if (sc.leans.length < 3) meta.appendChild(el("span", { className: "coverage", text: gapWords(item) }));
    } else {
      meta.appendChild(el("span", { text: "From " + listWords(item.articles.map(function (a) { return D.sources[a.source_id].name; })) + ". No coverage found in our feeds." }));
    }

    // The lead sends readers to the story page, which has every outlet and check.
    if (lead) {
      meta.appendChild(el("a", { href: "#story-" + s.id,
        text: sc.outlets ? "See all " + plural(sc.outlets, "outlet", "outlets") + " and their headlines" : "See the sources" }));
      node.appendChild(meta);
      return node;
    }
    var list = el("ul", { className: "sources", hidden: "" }, item.articles.map(function (a) {
      var src = D.sources[a.source_id];
      var who = src.type !== "primary" ? src.name + ", " + src.lean
        : src.name + (src.role === "record" ? ", government record" : ", government statement (doesn't add to the score)");
      return el("li", {}, [el("span", { className: "who", text: who }),
        el("a", { href: a.url, target: "_blank", rel: "noopener", text: a.title })]);
    }));
    list.appendChild(scoreRow(sc));
    var checks = checksRow(s);
    if (checks) list.appendChild(checks);

    var label = sc.outlets ? "How each outlet headlined it" : "Read the original";
    var btn = el("button", { type: "button", className: "toggle", "aria-expanded": "false", text: label });
    btn.addEventListener("click", function () {
      var open = list.hidden;
      list.hidden = !open;
      btn.setAttribute("aria-expanded", String(open));
      btn.textContent = open ? "Hide sources" : label;
    });
    meta.appendChild(btn);
    if (days) meta.appendChild(days.button);
    node.appendChild(meta);
    node.appendChild(list);
    if (days) node.appendChild(days.box);
    return node;
  }

  // A story beside the lead: its headline, its scale and at most one note. The
  // full story is a link away on its own page.
  function storyRow(place, headlinesOnly) {
    var item = place.item, whole = place.whole, s = item.story, sc = item.score;
    var text = el("div", { className: "row-text" }, [
      el("h3", { className: "headline" }, [el("a", { href: "#story-" + s.id, text: s.headline })])
    ]);
    var node = el("article", { className: "story row-story" }, [text]);
    if (headlinesOnly) return node;
    // Everything under the headline is one block, so rows side by side can start it at the same height.
    var under = text.appendChild(el("div"));
    if (sc.outlets) { node.insertBefore(plate(whole || item), text); under.appendChild(whole ? subjectCoverage(place) : coverage(item)); }
    var notes = [];
    if (s.day > 1) notes.push("Continuing story.");
    if (sc.hasRecord) notes.push("Backed by a government record.");
    else if (sc.hasStatement) notes.push("Includes a government statement.");
    if (whole) notes.push(ownCoverage(item));
    else if (sc.outlets && sc.leans.length < 3) notes.push(gapWords(item));
    if (notes.length) under.appendChild(el("p", { className: "row-note", text: notes.join(" ") }));
    under.appendChild(provenance(s));
    under.appendChild(summary(s));
    if (s.whats_next) under.appendChild(el("p", { className: "next" }, [el("b", { text: "What's next: " }), s.whats_next]));
    return node;
  }

  // One story's outlets by side, in words: "Left 1, center 3, right 3".
  function sideWords(item) {
    var sides = outletsBySide(item.articles, item.sources), gap = gapOf(item);
    return cap(SPECTRUM.map(function (l) {
      var n = sides[l].map(function (a) { return a.source_id; }).filter(function (id, i, all) { return all.indexOf(id) === i; }).length;
      return l + " " + (n || blank(gap, l) || n);
    }).join(", "));
  }
  // The scale for a story that holds a big subject's place: the whole subject's
  // coverage, labelled, because this story's own would look like all of it.
  function subjectCoverage(place) {
    return el("div", { className: "subject-coverage" }, [
      el("p", { text: "Coverage of all " + (place.more.length + 1) + " stories on " + place.subject }), coverage(place.whole)]);
  }
  function ownCoverage(item) { return "Outlets on this story alone: " + sideWords(item).toLowerCase() + "."; }

  // The rest of a big subject's stories, closed under the one that has its place.
  function moreOn(place) {
    var n = place.more.length;
    if (!n) return null;
    if (place.overview) return branchList(place.overview.branches);
    return el("details", { className: "more-on" }, [
      el("summary", { text: n + " more " + (n === 1 ? "story" : "stories") + " on " + place.subject }),
      storyLinks(place.more)
    ]);
  }
  function storyLinks(items) {
    return el("ul", {}, items.map(function (x) {
      return el("li", {}, [el("a", { href: "#story-" + x.story.id, text: x.story.headline }), el("span", { text: sideWords(x) })]);
    }));
  }
  // A subject's branches: one closed row each, with its top story and who covered it.
  // How stories were sorted decides a gap here, so it's said of the group, never of a side.
  function branchList(branches) {
    return el("div", { className: "branches" }, branches.map(function (b) {
      var gap = gapOf(b.whole), empty = gap.missing.filter(function (l) { return gap.unreadSides.indexOf(l) < 0; });
      var note = plural(b.items.length, "story", "stories") +
        (empty.length ? ". No " + listWords(empty).replace(" and ", " or ") + " outlet we read is in this group." : "");
      return el("details", { className: "more-on branch" }, [
        el("summary", {}, [
          el("span", { className: "branch-text" }, [el("span", { className: "branch-name", text: b.name }),
            el("span", { className: "branch-top", text: b.items[0].story.headline }), el("span", { className: "branch-note", text: note })]),
          el("span", { className: "coverage" }, [scale(b.whole, sideWords(b.whole)), scaleCounts(b.whole)])]),
        storyLinks(b.items)
      ]);
    }));
  }
  // The whole subject, in place of the story that scored highest: its own headline and
  // summary, everyone who covered any of it, then its branches.
  function subjectNode(place, hl, lead) {
    var o = place.overview, text = lead ? el("div") : el("div", { className: "row-text" });
    var node = el("article", { className: "story subject" + (lead ? "" : " row-story") }, [text]);
    text.appendChild(el(lead ? "h2" : "h3", { className: "headline", text: o.headline }));
    var under = text.appendChild(el("div"));
    if (!hl) {
      if (!lead) node.insertBefore(plate(place.whole), text);
      under.appendChild(subjectCoverage(place));
      under.appendChild(provenance({ written_by: o.written_by }));
      under.appendChild(summary(o));
    }
    under.appendChild(moreOn(place));
    return node;
  }

  function sheet(title, note, items, hl, id) {
    var box = el("section", { className: "sheet", "aria-label": title }, [
      el("div", { className: "sheet-head", id: id || null }, [el("h2", { text: title }), note ? el("p", { text: note }) : null])
    ]);
    items.forEach(function (x) { box.appendChild(storyNode(x, hl, !!id)); });
    return box;
  }

  function showingLine(target, res) {
    var box = $(target);
    box.innerHTML = "";
    var bits = [THRESHOLD_LABELS[prefs.threshold] + " agreement"];
    bits.push(prefs.topics.length ? plural(prefs.topics.length, "category", "categories") : "all categories");
    if (prefs.exclude.length) bits.push(plural(prefs.exclude.length, "source", "sources") + " off");
    if (prefs.weights) bits.push("your own weights");
    var text = "Showing " + listWords(bits) + ". ";
    if (res.hidden) text += plural(res.hidden, "story", "stories") + " left out by your settings. ";
    box.appendChild(document.createTextNode(text));
    box.appendChild(el("a", { href: "#your-feed", text: "Change what you see" }));
  }

  // What the settings hid, and why. These rows carry no #story-N anchor: a feed
  // link should open the story's place in All stories, not this list.
  function leftOut(target, res) {
    var box = $(target), hl = prefs.length === "headlines";
    box.innerHTML = "";
    if (!res.filtered.length) return;
    var body = el("div", { className: "left-out-body" }, [el("p", { className: "hint",
      text: "Each story your settings hid, and why. Only stories that were written up can be listed: the published rule drops the rest before any setting applies." })]);
    window.EditionCore.REASONS.forEach(function (r) {
      var rows = res.filtered.filter(function (x) { return x.reason === r.id; });
      if (!rows.length) return;
      body.appendChild(el("h3", { text: r.label + " (" + rows.length + ")" }));
      rows.forEach(function (x) {
        var s = x.story, row = el("article", { className: "left-story" }, [
          el("p", { className: "topic", text: D.topics[s.topic] || s.topic }),
          el("h4", { text: s.headline }),
          el("p", { className: "why", text: x.why })
        ]);
        if (!hl) row.appendChild(el("ul", { className: "bullets" }, s.bullets.map(function (b) { return el("li", { text: b }); })));
        if (s.articles.length) row.appendChild(sourceLine(s.articles));
        body.appendChild(row);
      });
    });
    box.appendChild(el("details", { className: "left-out sheet" }, [
      el("summary", { text: "See the " + plural(res.filtered.length, "story", "stories") + " left out, and why" }), body
    ]));
  }

  // Plain notes above the day's stories, stating what the reader should know.
  function renderNotices() {
    var box = $("notices"), sayNote = function (children) { box.appendChild(el("p", { className: "notice" }, children)); };
    box.innerHTML = "";
    var age = Math.floor((Date.now() - new Date(D.edition + "T12:00:00Z").getTime()) / 86400000);
    // A saved copy can't know whether a newer edition is out, so its own note covers this.
    if (!D.sample && !savedCopy && age >= 2) {
      // A missed run leaves the last good edition up, marked as out of date.
      box.appendChild(el("p", { className: "notice notice-stale", role: "status" },
        [el("strong", { text: "This edition is out of date." }), " It's the edition of " + longDate(D.edition) + ". A newer one hasn't been published yet."]));
    }
    var down = (D.feeds_down || []).map(function (id) { return D.sources[id] ? D.sources[id].name : id; });
    if (down.length) sayNote(["We couldn't read " + listWords(down) + " today, so some coverage may be missing."]);
    if ((D.corrections || []).some(function (c) { return c.edition === D.edition; })) {
      sayNote(["A story in this edition was corrected. ", el("a", { href: "#how-it-works", text: "See what changed" })]);
    }
    if (replaced !== null) {
      var undo = el("button", { type: "button", className: "toggle", text: "Go back to my settings" });
      undo.addEventListener("click", function () {
        restore(replaced);
        say("Your settings are back.");
        $("lede").setAttribute("tabindex", "-1");
        $("lede").focus();
      });
      sayNote(["This link replaced the settings saved in this browser. ", undo]);
    }
  }

  // Above every tab, because any of them can be opened from a saved copy.
  function renderSavedNote() {
    var box = $("saved-note");
    if (!savedCopy) return;
    var retry = el("button", { type: "button", className: "toggle", text: "Try again" });
    retry.addEventListener("click", function () { location.reload(); });
    [el("strong", { text: "This is a saved copy." }), " We couldn't reach the site, so there may be a newer edition. ", retry].forEach(function (c) { box.append(c); });
    box.hidden = false;
  }

  function renderToday(res) {
    var front = C.frontPage(res.shown), top = front.top;
    var rest = res.shown.length - top.length;
    var hl = prefs.length === "headlines", none = !D.stories.length;
    // The page leads with the stories, so its heading is only seen when there are none.
    $("lede").className = top.length ? "sr-only" : "lede";
    $("lede").textContent = top.length ? "Today’s stories" : none ? "No stories in this edition." : "Nothing matches your settings.";
    $("sublede").textContent = top.length
      ? (prefs.weights ? "Ranked by your own weights: " + weightWords() + "." : "")
      : none ? "No story met the published rule. The next edition comes out tomorrow." : "Try needing less agreement, or turn on more categories.";
    var box = $("spotlight");
    box.innerHTML = "";
    box.className = hl ? "headlines-only" : "";
    if (top.length) {
      var lead = top[0].overview ? subjectNode(top[0], hl, true) : storyNode(top[0].item, hl, false, true, top[0]);
      var leadMore = top[0].overview ? null : moreOn(top[0]);
      if (leadMore) lead.appendChild(leadMore);
      box.appendChild(el("div", { className: "lead" }, [lead, !hl && top[0].item.score.outlets ? plate(top[0].whole || top[0].item) : null]));
    }
    var restBox = $("spot-rest");
    restBox.innerHTML = "";
    restBox.className = hl ? "headlines-only" : "";
    if (top.length > 1) {
      restBox.appendChild(el("section", { className: "sheet", "aria-label": "Also today" }, [
        el("div", { className: "sheet-head" }, [el("h2", { text: "Also today" }), hl ? null : el("p", { text: KEY_WORDS })]),
        el("div", { className: "also-grid" }, top.slice(1).map(function (p) {
          if (p.overview) return subjectNode(p, hl, false);
          var row = storyRow(p, hl), more = moreOn(p);
          // Inside the row's last block, so rows side by side still line up.
          if (more) (hl ? row.querySelector(".row-text") : row.querySelector(".row-text").lastChild).appendChild(more);
          return row;
        }))
      ]));
    }
    renderOneSide(front);
    var unc = $("uncovered");
    unc.innerHTML = "";
    var records = res.shown.filter(function (x) { return x.lane === "official" && x.score.hasRecord; });
    if (records.length) {
      var sh = el("section", { className: "sheet", "aria-label": "Records with no coverage found" }, [
        el("div", { className: "sheet-head" }, [el("h2", { text: "Records with no coverage found" }),
          el("p", { text: "In the feeds we read, within this edition’s collection window" })])
      ]);
      sh.appendChild(el("ul", { className: "quick" }, records.map(function (x) {
        var a = el("a", { href: "#story-" + x.story.id, text: x.story.headline });
        return el("li", {}, [a, el("span", { text: (D.topics[x.story.topic] || x.story.topic) + ". From " +
          listWords(x.articles.map(function (r) { return D.sources[r.source_id].name; })) + "." })]);
      })));
      unc.appendChild(sh);
    }
    var more = $("see-all");
    more.innerHTML = "";
    if (rest > 0) {
      more.appendChild(el("a", { href: "#all-stories", text: "See all " + res.shown.length + " stories" }));
    }
    showingLine("showing", res);
    leftOut("left-out", res);
  }

  // Which stories only one side ran. The thesis in one list: what gets told at all.
  function renderOneSide(front) {
    var box = $("one-side");
    box.innerHTML = "";
    var rows = front.oneSided, folded = front.folded;
    if (!rows.length) return;
    var about = folded.map(function (f) { return f.subject; }).filter(function (s, i, all) { return all.indexOf(s) === i; });
    box.appendChild(el("section", { className: "sheet", "aria-label": "Only one side covered" }, [
      el("div", { className: "sheet-head" }, [el("h2", { text: "Only one side covered" }),
        el("p", { text: "A gap isn't proof of anything. It's worth a second look." })]),
      el("ul", { className: "quick" }, rows.map(function (x) {
        return el("li", {}, [plate(x), el("div", {}, [el("a", { href: "#story-" + x.story.id, text: x.story.headline }),
          coverage(x), el("span", { text: C.blindspotWords(x, prefs) })])]);
      })),
      folded.length ? el("p", { className: "row-note" }, [plural(folded.length, "more one-sided story is", "more one-sided stories are") +
        " about " + listWords(about) + ", which already " + (about.length === 1 ? "has its" : "have their") + " place on this page. ",
        el("a", { href: "#all-stories", text: "Find " + (folded.length === 1 ? "it" : "them") + " in All stories" })]) : null,
      el("p", { className: "meta" }, [el("a", { href: "#blind-spots", text: "See past days" })])
    ]));
  }

  function renderAll(res) {
    var hl = prefs.length === "headlines";
    var groups = {};
    res.shown.forEach(function (x) { (groups[x.story.topic] = groups[x.story.topic] || []).push(x); });
    // Topics ordered by their strongest story, so the day's biggest news comes first.
    var order = Object.keys(groups).sort(function (a, b) {
      return groups[b][0].score.total - groups[a][0].score.total || topicOrder().indexOf(a) - topicOrder().indexOf(b);
    });

    var official = res.shown.filter(function (x) { return x.score.hasRecord; }).length;
    $("all-summary").textContent = res.shown.length
      ? plural(res.shown.length, "story", "stories") + " in " + plural(order.length, "category", "categories") +
        ", highest score first in each. " + plural(official, "is", "are") + " backed by a government record."
      : D.stories.length ? "Nothing matches your settings." : "No stories in this edition.";
    $("all-key").hidden = hl || !res.shown.length;

    var jump = $("topic-jump");
    jump.innerHTML = "";
    order.forEach(function (t) {
      jump.appendChild(el("a", { href: "#topic-" + t }, [(D.topics[t] || t) + " ", el("span", { className: "n", text: String(groups[t].length) })]));
    });

    var box = $("all");
    box.innerHTML = "";
    box.className = "view-stack" + (hl ? " headlines-only" : "");
    order.forEach(function (t) {
      box.appendChild(sheet(D.topics[t] || t, plural(groups[t].length, "story", "stories"), groups[t], hl, "topic-" + t));
    });
    showingLine("showing-all", res);
    leftOut("left-out-all", res);
  }

  // What each outlet covered, measured against what every side covered. Stories on one big
  // subject are one entry, and an outlet's other reports were checked before it's called
  // missing (standardedition/outlets.py).
  function renderOutlets() {
    var everyone = D.stories.map(function (s) { return scoreStory(s, []); });
    // Until an outlet's other reports have been checked, what we counted is only a minimum.
    var checked = D.outlets_checked === true;
    function storiesOf(e) { return everyone.filter(function (x) { return e.stories.indexOf(x.story.id) >= 0; }); }
    var wide = (D.wide || []).filter(function (e) { return storiesOf(e).length; }).map(function (e) {
      return { subject: e.subject, ran: e.ran, elsewhere: e.elsewhere,
        name: e.subject ? "News on " + e.subject + " (" + plural(e.stories.length, "story", "stories") + ")" : storiesOf(e)[0].story.headline };
    });
    var measured = wide.some(function (e) { return e.subject; }) ? "stories and big subjects" : "stories";
    var box = $("outlet-list");
    box.innerHTML = "";
    var groups = [["Left", "left"], ["Center", "center"], ["Right", "right"], ["Unrated", "unrated"]];
    groups.forEach(function (g) {
      var ids = Object.keys(D.sources).filter(function (id) { return D.sources[id].type !== "primary" && D.sources[id].lean === g[1]; })
        .sort(function (a, b) { return D.sources[a].name.localeCompare(D.sources[b].name); });
      if (!ids.length) return;
      var rated = g[1] !== "unrated";
      var sh = el("section", { className: "sheet" + (rated ? "" : " unrated"), "aria-label": g[0] + " outlets" }, [
        el("div", { className: "sheet-head" }, [el("h2", { text: g[0] }), el("p", { text: plural(ids.length, "outlet", "outlets") +
          (rated ? "" : " we haven't placed on the left, center or right") })])
      ]);
      ids.forEach(function (id) {
        function has(x) { return x.articles.some(function (a) { return a.source_id === id; }); }
        function near(e, sure) { return e.elsewhere.filter(function (a) { return a.source_id === id && a.sure === sure; }); }
        var inside = wide.filter(function (e) { return e.ran[id]; });
        var apart = wide.filter(function (e) { return !e.ran[id] && near(e, true).length; });
        var unclear = wide.filter(function (e) { return !e.ran[id] && !near(e, true).length && near(e, false).length; });
        var missed = wide.filter(function (e) { return !e.ran[id] && !near(e, true).length && !near(e, false).length; });
        // Not finding a report means something only if the feed was read and had reports in it.
        var unread = D.coverage_known === false ? "We have no full record of which feeds we could read for this edition, so there's no count."
          : (D.quiet || []).indexOf(id) >= 0 ? "We got no reports from its feed in this edition's window, so there's no count."
          : (D.feeds_down || []).concat(D.feeds_partial || []).indexOf(id) >= 0 ? "We couldn't read all of its feed for this edition, so there's no count." : "";
        var oneSided = rated ? everyone.filter(function (x) {
          var gap = x.score.leans.length === 1 && has(x) && C.coverageGap(x, C.DEFAULTS);
          return gap && !gap.apart.length && !gap.unreadSides.length;
        }) : [];
        var total = everyone.filter(has).length;
        var covered = inside.length + apart.length;
        var pct = wide.length ? Math.round(100 * covered / wide.length) : 0;
        var row = el("div", { className: "outlet" }, [
          el("div", { className: "outlet-head" }, [el("h3", { text: D.sources[id].name }),
            el("span", { text: plural(total, "story", "stories") + " in today's edition" })]),
          ownerLine(D.sources[id], true),
          unread ? el("p", { className: "label", text: unread }) : wide.length ? el("div", { className: "ratio" }, [
            el("span", { className: "track lean-" + g[1], role: "img", "aria-label": pct + " percent" }, [el("i", { style: "width:" + pct + "%" })]),
            el("span", { text: (checked ? "Covered " : "Covered at least ") + covered + " of " + wide.length + " " + measured + " that every side covered" +
              (unclear.length ? ", and " + unclear.length + " unclear" : "") })
          ]) : el("p", { className: "label", text: "No story today was covered by every side." })
        ]);
        function linked(e, sure) {
          return el("li", {}, [e.name + ": "].concat(near(e, sure).slice(0, 1).map(function (a) {
            return el("a", { href: a.url, target: "_blank", rel: "noopener", text: a.title });
          })));
        }
        inside.filter(function (e) { return e.subject; }).forEach(function (e) {
          row.appendChild(el("p", { className: "label", text: plural(e.ran[id], "report", "reports") + " on " + e.subject }));
        });
        if (apart.length) {
          row.appendChild(el("p", { className: "label", text: "Covered in a separate report:" }));
          row.appendChild(el("ul", {}, apart.map(function (e) { return linked(e, true); })));
        }
        if (unclear.length) {
          row.appendChild(el("p", { className: "label", text: "Unclear, because a similar report may be about it:" }));
          row.appendChild(el("ul", {}, unclear.map(function (e) { return linked(e, false); })));
        }
        if (missed.length && !unread) {
          row.appendChild(el("p", { className: "label", text: checked ? "Not found in its feed:" : "Not checked yet for other reports:" }));
          row.appendChild(el("ul", {}, missed.map(function (e) { return el("li", { text: e.name }); })));
        }
        if (oneSided.length) {
          row.appendChild(el("p", { className: "label", text: "Ran, but only its side covered:" }));
          row.appendChild(el("ul", {}, oneSided.map(function (x) { return el("li", { text: x.story.headline }); })));
        }
        sh.appendChild(row);
      });
      box.appendChild(sh);
    });
    $("owner-note").hidden = !Object.keys(D.sources).some(function (id) { return D.sources[id].owner; });
  }

  function renderHow() {
    var w = $("weights");
    w.innerHTML = "";
    PARTS.forEach(function (p) {
      var v = R.weights[p[0]];
      w.appendChild(el("div", { className: "weight" }, [
        el("span", { text: p[1] }),
        el("span", { className: "bar" }, [el("i", { className: "part-" + p[0], style: "width:" + (v * 100) + "%;background:var(--c-" + p[0] + ")" })]),
        el("span", { className: "pct", text: Math.round(v * 100) + "%" })
      ]));
    });
    var yours = $("weights-yours");
    yours.hidden = !prefs.weights;
    yours.textContent = prefs.weights ? "These bars are the published rule. Your page and feed use your own weights: " + weightWords() + "." : "";
    $("chart-weights").textContent = prefs.weights
      ? " Scored with your own weights: " + weightWords() + ". The thresholds stay the same." : "";
    $("cap").textContent = R.coverage_cap + " outlets";
    $("threshold-text").textContent = "A story makes the edition when its score reaches your threshold (broad " +
      R.thresholds.broad.toFixed(2) + ", standard " + R.thresholds.standard.toFixed(2) + ", strict " +
      R.thresholds.strict.toFixed(2) + ") and at least " + R.min_outlets + " outlets covered it. A story below that which at least " + R.blindspot_outlets + " outlets ran, all on one side, is listed apart under Only one side covered. The top " + R.spotlight +
      " make Today's spotlight, with one place for each big subject: a name that at least four of the day's stories are about. The rest of its stories are listed under the one that has the place. Government records and statements that no outlet covered are listed under their category.";

    var lg = $("legend");
    lg.innerHTML = "";
    PARTS.forEach(function (p) { lg.appendChild(el("span", {}, [el("i", { className: "part-" + p[0], style: "background:var(--c-" + p[0] + ")" }), p[1]])); });

    var thr = R.thresholds[prefs.threshold];
    $("chart-threshold").textContent = THRESHOLD_LABELS[prefs.threshold].toLowerCase() + " (" + thr.toFixed(2) + ")";
    var rows = D.stories.map(function (s) { return scoreStory(s, C.excluded(prefs), C.weightsFor(prefs)); })
      .filter(function (x) { return x.articles.length; })
      .sort(function (a, b) { return b.score.total - a.score.total; });
    var keyPlate = $("key-plate"), covered = rows.filter(function (x) { return x.score.outlets; })[0];
    keyPlate.innerHTML = "";
    keyPlate.parentNode.hidden = !covered;
    if (covered) keyPlate.appendChild(plate(covered));
    var chart = $("score-chart");
    chart.innerHTML = "";
    rows.forEach(function (x) {
      var inEdition = !!lane(x.score, prefs);
      var stack = el("div", { className: "stack", role: "img",
        "aria-label": scoreWords(x.score) + ": " + PARTS.map(function (p) {
          return p[1] + " " + x.score.points[p[0]].toFixed(2); }).join(", ") });
      PARTS.forEach(function (p) {
        var v = x.score.points[p[0]];
        if (v > 0) stack.appendChild(el("i", { className: "part-" + p[0], style: "width:" + (v * 100) + "%;background:var(--c-" + p[0] + ")" }));
      });
      stack.appendChild(el("span", { className: "cut", style: "left:calc(" + (thr * 100) + "% - 1px)" }));
      chart.appendChild(el("div", { className: "row" + (inEdition ? "" : " out") }, [
        el("div", { className: "row-head" }, [el("span", { text: x.story.headline }),
          el("span", { text: x.score.total.toFixed(2) + (inEdition ? "" : ", left out") })]),
        stack
      ]));
    });

    var tb = $("source-table");
    tb.innerHTML = "";
    Object.keys(D.sources).sort(function (a, b) { return D.sources[a].name.localeCompare(D.sources[b].name); }).forEach(function (id) {
      var s = D.sources[id];
      // A rating read on its own page links there and gives the day it was checked.
      var raters = [];
      Object.keys(s.ratings || {}).forEach(function (r, i) {
        var at = (s.rating_sources || {})[r], words = r + ": " + s.ratings[r];
        if (i) raters.push("; ");
        raters.push(at ? el("a", { href: at.url, rel: "noopener", text: words }) : words);
        if (at) raters.push(" (checked " + shortDate(at.checked) + ")");
      });
      if (!raters.length && s.type !== "primary") raters.push(s.lean === "unrated" ? "No rating" : "Starting label");
      tb.appendChild(el("tr", {}, [el("td", { text: s.name }),
        el("td", { text: s.type === "primary" ? "Not rated" : cap(s.lean) }),
        el("td", {}, raters),
        el("td", { text: s.type === "primary" ? "" : (s.weight || 1).toFixed(2) + " outlets" }),
        el("td", { text: s.type !== "primary" ? cap(s.type) : (s.role === "record" ? "Government record" : "Government statement") })]));
    });
    $("rating-credit").hidden = !Object.keys(D.sources).some(function (id) { return (D.sources[id].ratings || {}).AllSides; });
    var cbox = $("corrections");
    cbox.innerHTML = "";
    if (D.corrections && D.corrections.length) {
      cbox.appendChild(el("ul", { className: "corrections" }, D.corrections.map(function (c) {
        return el("li", {}, [el("span", { className: "when", text: shortDate(c.date) + ", edition of " + shortDate(c.edition) }),
          el("b", { text: c.story }), el("span", { text: c.correction })]);
      })));
    } else {
      cbox.appendChild(el("p", { text: "No corrections yet. When a published story is wrong, the correction is listed here with the date, and the list is kept in the public code." }));
    }
    var dl = $("data-line");
    dl.innerHTML = "";
    dl.appendChild(document.createTextNode("Every edition's inputs are published: each article that was read, how they were grouped, every score and every fact-check result. "));
    if (D.data_url) dl.appendChild(el("a", { href: D.data_url, text: "Download today's edition data" }));
    else dl.appendChild(document.createTextNode("Edition files appear here once the site is live."));
    if (D.data_url) dl.appendChild(document.createTextNode("."));

    $("rubric-version").textContent = "Selection rubric version " + R.version + ". Edition of " + longDate(D.edition) + ".";
  }

  // ---------- settings + feed docs
  var settings = window.EditionSettings.create({ D: D, C: C, prefs: function () { return prefs; },
    $: $, el: el, checkbox: checkbox, toggleIn: toggleIn, update: update, updateSoon: updateSoon,
    partLabel: partLabel, weightWords: weightWords, plural: plural, labels: THRESHOLD_LABELS, hints: THRESHOLD_HINTS });
  var renderControls = settings.controls, renderDocs = settings.docs, renderSettingsSummary = settings.summary;

  // ---------- research tools
  var RS = window.EditionCore.research;
  var researchIndex = D.research || null;
  var researchLoading = null;
  var NO_RESEARCH = savedCopy ? "This needs a connection. The saved copy doesn't include the last 30 days of research data."
    : "The research data didn't load. Check your connection and try again.";

  function loadResearch() {
    if (researchIndex) return Promise.resolve(researchIndex);
    if (!D.research_url) return Promise.resolve(null);
    if (!researchLoading) {
      researchLoading = fetch(D.research_url).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      }).then(function (j) { researchIndex = j; return j; }, function (e) { researchLoading = null; throw e; });
    }
    return researchLoading;
  }

  function shortDate(iso) {
    return new Date(iso.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-US",
      { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
  }

  function citation(st) {
    var parts = st.articles.map(function (a) {
      var src = D.sources[a.source_id];
      return (src ? src.name : a.source_id) + ", \u201c" + a.title + ",\u201d " + a.url;
    });
    return "\u201c" + st.headline + ".\u201d The Standard Edition, " + shortDate(st.date) + ". Sources: " + parts.join("; ") + ".";
  }

  function copyText(text, button, fallbackBox) {
    var label = button.getAttribute("data-label") || button.textContent;
    button.setAttribute("data-label", label);
    function fallback() {
      fallbackBox.hidden = false;
      fallbackBox.textContent = text;
      button.textContent = "Select the text below to copy";
      say("Couldn't copy. Select the text below the button.");
    }
    function copied() {
      button.textContent = "Copied";
      say("Copied.");
      setTimeout(function () { button.textContent = label; }, 2000);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(copied, fallback);
    } else fallback();
  }

  function matchNode(m) {
    var st = m.story;
    var context = RS.coverageContext(researchIndex, st, D.sources);
    var historicalSources = context.sources;
    var historicalCore = window.EditionCore.create(Object.assign({}, D, { sources: historicalSources }));
    var sc = historicalCore.score(st.articles.map(function (a) { return a.source_id; }));
    var box = el("article", { className: "match" });
    box.appendChild(el("div", { className: "match-head" }, [
      el("span", { text: shortDate(st.date) + (st.day > 1 ? ", day " + st.day + " of this story" : "") }),
      el("span", { text: m.strength >= 0.75 ? "Close match" : "Possible match" })
    ]));
    box.appendChild(el("h3", { text: st.headline }));

    var meter = el("span", { className: "meter", role: "img", "aria-label": "Covered by " + (listWords(sc.leans) || "no rated outlets") },
      SPECTRUM.map(function (l) { return el("i", { className: "lean-" + l + (sc.leans.indexOf(l) >= 0 ? " on" : "") }); }));
    box.appendChild(el("div", { className: "meta" }, [el("span", { className: "coverage" }, [meter,
      el("span", { text: sc.outlets ? plural(sc.outlets, "outlet", "outlets") + " across " + listWords(sc.leans) : "No coverage found in our feeds" })])]));

    var groups = el("div", { className: "who-covered" });
    function group(title, arts, note) {
      if (!arts.length) return;
      groups.appendChild(el("div", {}, [el("h4", { text: title }), el("ul", {}, arts.map(function (a) {
        var src = historicalSources[a.source_id];
        return el("li", {}, [el("a", { href: a.url, target: "_blank", rel: "noopener", text: a.title }),
          el("span", { text: " (" + (src ? src.name : a.source_id) + (note ? note(src) : "") + ")" })]);
      }))]));
    }
    ["left", "center", "right"].forEach(function (l) {
      group(cap(l), st.articles.filter(function (a) { var s = historicalSources[a.source_id]; return s && s.type !== "primary" && s.lean === l; }));
    });
    [[true, "Separate reports, not grouped with this story"], [false, "Similar reports that may be the same news"]].forEach(function (g) {
      group(g[1], (st.elsewhere || []).filter(function (a) { return a.sure === g[0]; }));
    });
    group("Unrated outlets", st.articles.filter(function (a) { var s = historicalSources[a.source_id]; return s && s.type !== "primary" && s.lean === "unrated"; }));
    group("Government", st.articles.filter(function (a) { var s = historicalSources[a.source_id]; return s && s.type === "primary"; }),
      function (s) { return s && s.role === "record" ? ", record" : ", statement"; });
    function statusGroup(title, ids, sourceMap) {
      if (ids.length) groups.appendChild(el("div", {}, [el("h4", { text: title }),
        el("p", { className: "empty-note", text: ids.map(function (id) { return sourceMap[id].name; }).sort().join(", ") })]));
    }
    statusGroup("Not observed in the feeds read that day", context.not_observed, historicalSources);
    statusGroup("Could not read that day", context.unavailable, historicalSources);
    statusGroup("Not monitored that day", context.not_monitored, D.sources);
    if (!context.known) groups.appendChild(el("p", { className: "hint", text: "Historical collection health is unavailable; absence of coverage cannot be established." }));
    box.appendChild(groups);

    var cite = el("pre", { className: "formula", hidden: "" });
    var copy = el("button", { type: "button", text: "Copy citation" });
    copy.addEventListener("click", function () { copyText(citation(st), copy, cite); });
    var actions = el("div", { className: "actions" }, [copy]);
    actions.appendChild(el("a", { href: storyPath(st.date, st.id), text: "Read the summary" }));
    box.appendChild(actions);
    box.appendChild(cite);
    return box;
  }

  // The research tools keep their state after the #, so a search can be shared
  // and bookmarked and the server never sees what anyone looked up.
  var wantSource = "";
  function researchAddress() {
    if ($("view-research").hidden) return;  // a slow load can finish after the reader has left
    var a = new URLSearchParams();
    [["lookup", $("lookup-q").value.trim()], ["q", $("rec-q").value.trim()],
     ["source", wantSource || $("rec-source").value], ["role", $("rec-role").value],
     ["uncovered", $("rec-uncovered").checked ? "1" : ""]].forEach(function (p) { if (p[1]) a.set(p[0], p[1]); });
    var state = a.toString();
    setAddress(location.pathname + location.search + "#research" + (state ? "?" + state : ""));
  }
  function readResearch(state) {
    var a = new URLSearchParams(state);
    $("lookup-q").value = a.get("lookup") || "";
    $("rec-q").value = a.get("q") || "";
    wantSource = a.get("source") || "";
    $("rec-role").value = a.get("role") || "";
    $("rec-uncovered").checked = a.get("uncovered") === "1";
  }

  function runLookup() {
    var q = $("lookup-q").value;
    var out = $("lookup-results");
    out.innerHTML = "";
    researchAddress();
    if (!q.trim()) return;
    out.appendChild(el("p", { className: "empty-note", text: "Searching…" }));
    loadResearch().then(function (idx) {
      out.innerHTML = "";
      var res = RS.lookup(idx, q);
      if (!res.matches.length) {
        out.appendChild(el("p", { className: "empty-note", text: "No coverage found in the last 30 days. That doesn't mean it's false: it may be newer than our latest edition, or covered only by outlets we don't read." }));
        return;
      }
      if (res.how === "link") out.appendChild(el("p", { className: "hint", text: "We read this exact article. Here's the story it belongs to." }));
      res.matches.forEach(function (m) { out.appendChild(matchNode(m)); });
      out.appendChild(el("p", { className: "hint", text: "Matches are found by shared words, so check that each one is really about your claim." }));
    }, function () {
      out.innerHTML = "";
      out.appendChild(el("p", { className: "empty-note", text: NO_RESEARCH }));
    });
  }

  var RECORD_LIMIT = 100;
  function renderRecords() {
    var list = $("rec-list"), count = $("rec-count");
    loadResearch().then(function (idx) {
      if (!idx) { count.textContent = "Government records appear here once the site is live."; return; }
      var sel = $("rec-source");
      if (sel.options.length === 1) {
        var ids = {};
        idx.records.forEach(function (r) { ids[r.source_id] = true; });
        Object.keys(ids).sort(function (a, b) { return (D.sources[a] || {}).name > (D.sources[b] || {}).name ? 1 : -1; })
          .forEach(function (id) { sel.appendChild(el("option", { value: id, text: D.sources[id] ? D.sources[id].name : id })); });
      }
      if (wantSource) { sel.value = wantSource; wantSource = ""; }
      researchAddress();
      var rows = RS.searchRecords(idx, { q: $("rec-q").value, source: sel.value, role: $("rec-role").value, uncovered: $("rec-uncovered").checked });
      count.textContent = (rows.length > RECORD_LIMIT ? "The newest " + RECORD_LIMIT + " of " + rows.length + " items" : plural(rows.length, "item", "items")) +
        " from " + (idx.days.length === 1 ? "the latest edition" : "the last " + idx.days.length + " editions") + ".";
      list.innerHTML = "";
      if (!rows.length) list.appendChild(el("li", { className: "empty-note", text: "Nothing matches. Try fewer words, or clear a filter." }));
      rows.slice(0, RECORD_LIMIT).forEach(function (r) {
        var src = r.source || D.sources[r.source_id];
        var summary = r.summary.length > 240 ? r.summary.slice(0, 237).replace(/\s+\S*$/, "") + "…" : r.summary;
        list.appendChild(el("li", {}, [
          el("span", { className: "meta-line" }, [shortDate(r.published_at) + ", " + (src ? src.name : r.source_id),
            el("span", { className: "badge" + (r.role === "record" ? "" : " statement"), text: r.role === "record" ? "Government record" : "Government statement" })]),
          el("a", { className: "rec-title", href: r.url, target: "_blank", rel: "noopener", text: r.title }),
          summary ? el("p", { text: summary }) : null,
          r.outlets ? el("span", { className: "status", text: "Covered by " + plural(r.outlets, "outlet", "outlets") + (r.story_headline ? ": " + r.story_headline : " in the ingested articles") })
                    : el("span", { className: "status" }, [el("span", { className: "badge none", text: "No coverage found in our feeds" })])
        ]));
      });
    }, function () { count.textContent = savedCopy ? NO_RESEARCH : "The records didn't load. Check your connection and try again."; });
  }

  // ---------- blind spots, day by day
  var blindspots = window.EditionBlindspots.create({ D: D, $: $, el: el, plural: plural, longDate: longDate,
    load: loadResearch, plate: plate, coverage: coverage });

  // ---------- the story page
  // Today's stories come from the edition. A link from an earlier day falls back
  // to the research index, so a shared link keeps working for 30 days.
  function storyPage(item, older) {
    var s = item.story, sc = item.score, body = $("story-page");
    var when = older ? s.date : D.edition;
    $("story-title").textContent = s.headline;
    document.title = s.headline + " | The Standard Edition";
    var topic = $("story-topic");
    topic.innerHTML = "";
    Array.prototype.slice.call(topicLine(s, sc).childNodes).forEach(function (n) { topic.appendChild(n); });
    var today = select(prefs).shown;
    var shown = today.some(function (x) { return x.story.id === s.id; });
    $("story-note").textContent = older ? "From the edition of " + longDate(when) + "."
      : shown ? "" : "Your settings leave this story out of Today.";
    body.innerHTML = "";

    var main = el("div", { className: "story-main" });
    if (sc.outlets) main.appendChild(coverage(item));
    if (sc.outlets) main.appendChild(el("p", { className: "hint story-key", text: KEY_WORDS + (sc.leans.length < 3 ? " " + gapWords(item) : "") }));
    main.appendChild(provenance(s));
    main.appendChild(el("ul", { className: "bullets" }, s.bullets.map(function (b) { return el("li", { text: b }); })));
    main.appendChild(claimEvidence(s));
    if (s.whats_next) main.appendChild(el("p", { className: "next" }, [el("b", { text: "What's next: " }), s.whats_next]));

    var side = el("div", { className: "story-side" }, [sc.outlets ? plate(item) : null, el("h2", { text: "How this was selected" })]);
    if (!older) {
      var list = el("ul", { className: "sources" }, [scoreRow(sc)]);
      var checks = checksRow(s);
      if (checks) list.appendChild(checks);
      side.appendChild(list);
    } else side.appendChild(el("p", { className: "hint", text: "The score and fact check are in that day's edition file." }));
    var citeBox = el("pre", { className: "formula", hidden: "" });
    var link = D.base_url + storyPath(when, s.id);
    var copyLink = el("button", { type: "button", text: "Copy link" });
    copyLink.addEventListener("click", function () { copyText(link, copyLink, citeBox); });
    var cite = el("button", { type: "button", text: "Copy citation" });
    cite.addEventListener("click", function () { copyText(citation({ headline: s.headline, date: when, articles: item.articles }), cite, citeBox); });
    side.appendChild(el("div", { className: "story-actions" }, [copyLink, cite]));
    side.appendChild(citeBox);
    side.appendChild(el("p", { className: "story-wrong" }, [el("a", { target: "_blank", rel: "noopener",
      href: D.repo_url + "/issues/new?template=wrong-story.yml&title=" + encodeURIComponent("Wrong story: " + s.headline) +
        "&edition=" + when + "&story=" + encodeURIComponent(link), text: "Does this summary seem wrong?" })]));
    if (s.day > 1 && !older) {
      var days = earlierDays(s, "h3");
      side.appendChild(el("div", { className: "meta" }, [days.button]));
      side.appendChild(days.box);
    }
    body.appendChild(el("div", { className: "front story-top" }, [main, side]));

    var said = sideSummaries(item), lines = reportWords(item);
    var who = el("section", { className: "sheet" }, [el("div", { className: "sheet-head" }, [
      el("h2", { text: said ? "What each side reported" : "Who covered it" }),
      said ? el("p", { text: "Each summary is written only from that side's outlets and checked against them." }) : null,
      lines ? el("p", { text: lines }) : null].concat(sharedOwners(item.articles, D.sources)))]);
    if (sc.outlets) who.appendChild(sideColumns(item));
    else who.appendChild(el("p", { className: "empty", text: item.articles.length ? "No coverage found in the feeds we read." : "You turned off every source for this story." }));
    var sides = outletsBySide(item.articles), inSide = [];
    SPECTRUM.forEach(function (l) { inSide = inSide.concat(sides[l]); });
    var others = item.articles.filter(function (a) { return inSide.indexOf(a) < 0; });
    if (others.length) {
      who.appendChild(el("h3", { className: "story-others", text: "Government and other sources" }));
      who.appendChild(el("ul", { className: "sources" }, others.map(function (a) {
        var src = D.sources[a.source_id] || {};
        var what = src.type !== "primary" ? "unrated" : src.role === "record" ? "government record" : "government statement";
        return el("li", {}, [el("span", { className: "who", text: (src.name || a.source_id) + ", " + what }), ownerLine(src),
          el("a", { href: a.url, target: "_blank", rel: "noopener", text: a.title })]);
      })));
    }
    body.appendChild(who);

    // Stories about the same thing, chosen when the edition was built. With none, the
    // heading names the category, so it never claims a link that isn't there.
    var rest = older ? [] : today.filter(function (x) { return x.story.id !== s.id; });
    var linked = (s.related || []).map(function (id) { return rest.filter(function (x) { return x.story.id === id; })[0]; }).filter(Boolean);
    var related = linked.length ? linked : rest.filter(function (x) { return x.story.topic === s.topic; }).slice(0, 3);
    if (related.length) {
      body.appendChild(el("section", { className: "sheet" }, [
        el("div", { className: "sheet-head" }, [el("h2", { text: linked.length ? "Related stories" : "More in " + (D.topics[s.topic] || s.topic) })]),
        el("ul", { className: "quick related" }, related.map(function (x) {
          return el("li", {}, [el("a", { href: "#story-" + x.story.id, text: x.story.headline })]);
        }))
      ]));
    }
  }

  function renderStory(id) {
    var s = D.stories.filter(function (x) { return x.id === id; })[0];
    if (s) { storyPage(scoreStory(s, C.excluded(prefs), C.weightsFor(prefs))); return; }
    var body = $("story-page");
    // The reader may have moved on while this loaded.
    function stillHere() { return location.hash === "#story-" + id; }
    function missing(failed) {
      if (!stillHere()) return;
      $("story-title").textContent = failed ? "This story didn't load" : "This story isn't available";
      $("story-note").textContent = failed ? "It isn't part of the edition on this page. Check your connection and try again."
        : "Try Past editions to browse the available archive.";
      document.title = $("story-title").textContent + " | The Standard Edition";
      say($("story-title").textContent + ". " + $("story-note").textContent);
    }
    $("story-topic").innerHTML = "";
    $("story-title").textContent = "Loading the story…";
    $("story-note").textContent = "";
    body.innerHTML = "";
    loadResearch().then(function (idx) {
      var old = idx && idx.stories.filter(function (x) { return x.id === id; })[0];
      if (!old) {
        fetch("/story-index.json").then(function (r) { if (!r.ok) throw new Error("unavailable"); return r.json(); })
          .then(function (links) {
            var path = links[String(id)];
            if (stillHere() && typeof path === "string" && /^\/editions\/\d{4}-\d{2}-\d{2}\/stories\/\d+\/$/.test(path)) {
              location.replace(path);
            } else missing();
          }, missing);
        return;
      }
      if (!stillHere()) return;
      var context = EditionCore.research.coverageContext(idx, old, D.sources);
      $("story-title").textContent = old.headline;
      $("story-note").textContent = "From the edition of " + longDate(old.date) + ".";
      document.title = old.headline + " | The Standard Edition";
      body.appendChild(el("p", {}, [el("a", { href: EditionCore.storyPath(old.date, old.id), text: "Read the permanent story page" })]));
      body.appendChild(el("p", { className: "hint", text: "Historical sources are shown as recorded for this edition. Today's reader settings do not change this snapshot." }));
      body.appendChild(el("ul", { className: "bullets" }, old.bullets.map(function (text) { return el("li", { text: text }); })));
      body.appendChild(el("h2", { text: "Original sources" }));
      // Owners come only from that edition's own source list, never from today's.
      if (context.known) sharedOwners(old.articles, context.sources).forEach(function (note) { body.appendChild(note); });
      body.appendChild(el("ul", { className: "sources" }, old.articles.map(function (a) {
        var src = context.sources[a.source_id] || {};
        return el("li", {}, [el("span", { className: "who", text: src.name || a.source_id }), context.known ? ownerLine(src) : null,
          el("a", { href: a.url, target: "_blank", rel: "noopener", text: a.title })]);
      })));
      say(old.headline);
    }, missing);
  }

  // ---------- the ledger
  var USD = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  function dollars(n) { return USD.format(n); }
  function ledgerTable(rows, columns, label) {
    return el("div", { className: "table-wrap", tabindex: "0", role: "region", "aria-label": label }, [el("table", {}, [
      el("thead", {}, [el("tr", {}, columns.map(function (c) { return el("th", { text: c }); }))]),
      el("tbody", {}, rows.map(function (r) {
        return el("tr", {}, columns.map(function (c) {
          var when = c === "Date" && /^\d{4}-\d{2}-\d{2}$/.test(r[c] || "");
          return el("td", { className: when ? "date" : null, text: when ? shortDate(r[c]) : r[c] || "" });
        }));
      }))
    ])]);
  }
  function renderLedger() {
    var L = D.ledger;
    $("ledger-lede").textContent = dollars(L.spent) + " spent so far, and " + dollars(L.received) + " received.";
    $("ledger-gap").textContent = L.spent > L.received ? "The person running the project pays the difference personally." : "";
    var out = $("ledger-out"), into = $("ledger-in");
    out.innerHTML = "";
    into.innerHTML = "";
    if (L.money_out.length) out.appendChild(ledgerTable(L.money_out, ["Date", "What", "Amount", "Recurring", "Receipt or note"], "Money out"));
    else out.appendChild(el("p", { text: "Nothing has been spent yet." }));
    if (L.money_in.length) into.appendChild(ledgerTable(L.money_in, ["Date", "From", "Amount", "Note"], "Money in"));
    else into.appendChild(el("p", { text: "No donations are accepted yet, so nothing has come in." }));
    var costs = $("ledger-costs");
    costs.innerHTML = "";
    if (L.running_costs.length) costs.appendChild(ledgerTable(L.running_costs, ["Service", "What it's for", "Cost"], "Running costs"));
    else costs.appendChild(el("p", { text: "No running costs are listed yet." }));
    var rules = $("ledger-rules");
    rules.innerHTML = "";
    rules.parentNode.hidden = !L.rules.length;
    L.rules.forEach(function (r) { rules.appendChild(el("li", { text: r })); });
  }

  // ---------- market closes (FRED's latest values)
  function renderTicker() {
    var items = D.markets || [];
    var box = $("ticker");
    if (!items.length) { box.hidden = true; return; }
    function fmt(v, d) { return v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); }
    function monthDay(day) { return new Date(day + "T12:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" }); }
    var newest = items.map(function (m) { return m.date; }).sort().pop();
    function tick(m) {
      var dir = m.change > 0 ? "up" : m.change < 0 ? "down" : "flat";
      var arrow = dir === "up" ? "\u25B2" : dir === "down" ? "\u25BC" : "";
      var size = Math.abs(m.change);
      var change = m.kind === "rate" ? fmt(size, 2) + " pt" : fmt(size, 2) + "%";
      var sign = dir === "up" ? "+" : dir === "down" ? "\u2212" : "";
      var words = m.label + " " + m.prefix + fmt(m.value, m.decimals) + m.suffix + ", " +
        (dir === "flat" ? "unchanged" : (dir === "up" ? "up " : "down ") + change);
      // FRED posts each series on its own schedule, so one that lags says its own date.
      var late = m.date !== newest ? monthDay(m.date) : "";
      var name = words + (late ? ", as of " + late : "") + " (FRED)";
      return el("a", { className: "tick", href: m.source_url, target: "_blank", rel: "noopener", title: name, "aria-label": name }, [
        el("b", { text: m.label }),
        el("span", { text: m.prefix + fmt(m.value, m.decimals) + m.suffix }),
        el("span", { className: dir, text: dir === "flat" ? "unch" : arrow + " " + sign + change }),
        late ? el("span", { className: "tick-date", text: late }) : null
      ]);
    }
    var track = $("ticker-track");
    track.innerHTML = "";
    track.appendChild(el("span", { className: "tick-set" }, items.map(tick)));
    var copy = el("span", { className: "tick-set", "aria-hidden": "true" }, items.map(tick));
    Array.prototype.forEach.call(copy.querySelectorAll("a"), function (a) { a.setAttribute("tabindex", "-1"); });
    track.appendChild(copy);
    track.style.setProperty("--tick-duration", Math.max(30, items.length * 7) + "s");
    var label = monthDay(newest);
    $("ticker-label").textContent = (D.sample ? "Sample. " : "") + "Last close, " + label;
    $("ticker-label").setAttribute("title", "The latest end-of-day values from FRED, the St. Louis Fed's data service");
    $("ticker-label").href = "#how-it-works";
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", "Market closes for " + label);
    // The row stops moving once a link has focus, so bring the link into view after that.
    box.addEventListener("focusin", function (e) {
      if (e.target.matches(".tick:focus-visible")) e.target.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
    box.addEventListener("focusout", function () { box.querySelector(".ticker-window").scrollLeft = 0; });
    box.hidden = false;
    $("fred-notice").hidden = false;
  }

  // ---------- routing
  // Moving focus to the new view's heading tells keyboard and screen-reader users
  // the page changed. The first load keeps the browser's own starting point.
  // Back and Forward, which follow no link, return to where the reader was on that page.
  function route(moved, link) {
    var parts = (location.hash || "").replace("#", "").split("?"), h = parts[0];
    var story = /^story-(\d+)$/.exec(h), target = null, returning = moved && !link;
    if (story) h = "story";
    if (h === "contact") { target = h; h = "about"; }
    else if (/^topic-/.test(h) && $(h)) { target = h; h = "all-stories"; }
    if (VIEWS.indexOf(h) < 0) h = "today";
    var narrowed = moved && h === "blind-spots" && !$("view-blind-spots").hidden && (returning || $("blind-sides").contains(link));
    VIEWS.forEach(function (v) { $("view-" + v).hidden = v !== h; });
    if (h === "research") {
      if (parts[1]) readResearch(parts[1]);
      renderRecords();
      if (parts[1] && $("lookup-q").value) runLookup();
    }
    if (h === "blind-spots") blindspots.show(parts[1]);
    var name = document.querySelector('a[data-view="' + h + '"]');
    document.title = h === "today" || !name ? "The Standard Edition" : name.textContent + " | The Standard Edition";
    if (story) renderStory(Number(story[1]));
    Array.prototype.forEach.call(document.querySelectorAll(".tabs a"), function (a) {
      if (a.getAttribute("data-view") === h) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    // Choosing a side keeps the reader where they are, with focus on the link they used.
    if (narrowed && !returning) return;
    if (target) $(target).scrollIntoView({ block: "start" });
    else window.scrollTo(0, returning ? places[location.hash || "#"] || 0 : 0);
    if (moved && !narrowed) {
      var heading = (target ? $(target) : $("view-" + h)).querySelector("h1, h2");
      heading.setAttribute("tabindex", "-1");
      heading.focus({ preventScroll: true });
    }
  }

  // ---------- when the stories last changed, and the other published days
  // The time is the reader's own, with its zone named. The date is added when it
  // isn't the edition's, as late at night or far from UTC.
  function renderUpdated() {
    var when = D.updated_at ? new Date(D.updated_at) : null;
    if (!when || isNaN(when)) return;
    var show = { hour: "numeric", minute: "2-digit", timeZoneName: "short" };
    var local = [when.getFullYear(), when.getMonth() + 1, when.getDate()], day = D.edition.split("-").map(Number);
    if (local.join() !== day.join()) { show.month = "short"; show.day = "numeric"; }
    if (local[0] !== day[0]) show.year = "numeric";
    $("updated").appendChild(document.createTextNode("Last updated "));
    $("updated").appendChild(el("time", { datetime: D.updated_at, text: when.toLocaleString("en-US", show) }));
    $("updated").hidden = false;
  }

  function renderDays() {
    var published = D.published_days || {}, months = Object.keys(published).sort();
    if (!months.length) return;
    var button = $("choose-day"), panel = $("days"), pick = $("days-month"), grid = $("day-grid");
    var earlier = $("days-earlier"), later = $("days-later");
    function name(iso, options) {
      options.timeZone = "UTC";
      return new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", options);
    }
    function pad(n) { return (n < 10 ? "0" : "") + n; }
    // The same month grid as _month() in render.py.
    function showMonth() {
      var month = pick.value, at = month.split("-").map(Number), week;
      var blanks = new Date(Date.UTC(at[0], at[1] - 1, 1)).getUTCDay(), last = new Date(Date.UTC(at[0], at[1], 0)).getUTCDate();
      grid.innerHTML = "";
      grid.appendChild(el("caption", { className: "sr-only", text: name(month + "-01", { month: "long", year: "numeric" }) }));
      grid.appendChild(el("thead", {}, [el("tr", {}, ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"].map(function (d) {
        return el("th", { scope: "col", abbr: d, text: d.slice(0, 2) });
      }))]));
      var body = grid.appendChild(el("tbody"));
      for (var cell = 0; cell < blanks + last; cell++) {
        if (cell % 7 === 0) week = body.appendChild(el("tr"));
        var n = cell - blanks + 1, iso = month + "-" + pad(n);
        week.appendChild(n < 1 ? el("td") : el("td", {}, [published[month].indexOf(n) < 0 ? String(n) :
          el("a", { href: "/editions/" + iso + "/", "aria-current": iso === D.edition ? "date" : null, text: String(n),
            "aria-label": name(iso, { weekday: "long", month: "long", day: "numeric", year: "numeric" }) })]));
      }
      // Not `disabled`, which would drop the keyboard's place on reaching the end.
      earlier.setAttribute("aria-disabled", String(month === months[0]));
      later.setAttribute("aria-disabled", String(month === months[months.length - 1]));
    }
    function step(by) {
      var to = months[months.indexOf(pick.value) + by];
      if (to) { pick.value = to; changed(); }
    }
    function changed() {
      showMonth();
      say(pick.options[pick.selectedIndex].text + ": " + plural(published[pick.value].length, "edition", "editions") + ".");
    }
    function toggle(open) {
      panel.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
    }
    months.slice().reverse().forEach(function (m) {
      pick.appendChild(el("option", { value: m, text: name(m + "-01", { month: "long", year: "numeric" }) }));
    });
    pick.value = published[D.edition.slice(0, 7)] ? D.edition.slice(0, 7) : months[months.length - 1];
    pick.addEventListener("change", changed);
    earlier.addEventListener("click", function () { step(-1); });
    later.addEventListener("click", function () { step(1); });
    var first = months[0] + "-" + pad(Math.min.apply(null, published[months[0]]));
    $("days-note").textContent = "Shaded days have an edition. The first was " +
      name(first, { month: "long", day: "numeric", year: "numeric" }) + ".";
    button.addEventListener("click", function () { toggle(panel.hidden); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !panel.hidden) { toggle(false); button.focus(); }
    });
    // A click or the keyboard going elsewhere closes it, so it never covers what has focus.
    ["click", "focusin"].forEach(function (type) {
      document.addEventListener(type, function (e) {
        if (!panel.hidden && !panel.contains(e.target) && !button.contains(e.target)) toggle(false);
      });
    });
    showMonth();
    button.hidden = false;
  }

  // ---------- theme (light by default)
  function setTheme(dark, remember) {
    document.documentElement.classList.toggle("theme-dark", dark);
    var t = $("theme-toggle");
    t.textContent = dark ? "Light" : "Dark";
    t.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    var desk = getComputedStyle(document.documentElement).getPropertyValue("--desk").trim();
    if (desk) document.querySelector('meta[name="theme-color"]').setAttribute("content", desk);
    if (remember) { try { localStorage.setItem("standardedition.theme", dark ? "dark" : "light"); } catch (e) {} }
  }

  // Sliders and typing change settings many times a second, and every view has to
  // be rebuilt for each change, so those wait until the reader pauses.
  var updateTimer = null, renderedSelection = null;
  function updateSoon() {
    clearTimeout(updateTimer);
    updateTimer = setTimeout(update, 120);
  }
  function update() {
    clearTimeout(updateTimer);
    $("undo-reset").hidden = true;
    savePrefs(prefs);
    // Naming a recipe and changing feed spotlight do not alter page selection.
    // Keep story DOM (including open disclosures) stable for these edits.
    var selectionKey = JSON.stringify([prefs.topics, prefs.exclude, prefs.threshold, prefs.weights,
      prefs.official, prefs.blindspots, prefs.statements, prefs.length]);
    if (selectionKey !== renderedSelection) {
      var res = select(prefs);
      renderToday(res);
      renderAll(res);
      renderHow();
      renderedSelection = selectionKey;
    }
    renderSettingsSummary();
  }
  function restore(query) {
    prefs = fromQuery("?" + query);
    replaced = null;
    renderControls();
    update();
    renderNotices();
  }

  setTheme(document.documentElement.classList.contains("theme-dark"), false);
  $("theme-toggle").addEventListener("click", function () {
    setTheme(!document.documentElement.classList.contains("theme-dark"), true);
  });
  var beforeReset = "";
  $("reset").addEventListener("click", function () {
    beforeReset = toQuery(prefs);
    prefs = JSON.parse(JSON.stringify(DEFAULTS));
    renderControls();
    update();
    $("undo-reset").hidden = false;
    say("Settings reset.");
  });
  $("undo-reset").addEventListener("click", function () {
    restore(beforeReset);
    $("reset").focus();
    say("Your settings are back.");
  });
  function copyField(buttonId, inputId, statusId) {
    $(buttonId).addEventListener("click", function () {
      var input = $(inputId), status = $(statusId);
      function fallback() { input.focus(); input.select(); status.textContent = "Selected. Press Ctrl+C or Cmd+C to copy."; }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(input.value).then(function () {
          status.textContent = "Copied.";
          setTimeout(function () { status.textContent = ""; }, 3000);
        }, fallback);
      } else fallback();
    });
  }
  copyField("copy-feed", "feed-url", "copy-status");
  copyField("copy-recipe", "recipe-link", "recipe-status");
  copyField("copy-blind-feed", "blind-feed-url", "blind-copy-status");
  $("recipe-name").addEventListener("input", function () {
    prefs.recipe = C.cleanName(this.value);
    updateSoon();
  });
  var places = {}, followedLink = null;
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  document.addEventListener("click", function (e) {
    var link = e.target.closest && e.target.closest('a[href^="#"]:not(#skip)');
    if (link && link.hash !== location.hash) followedLink = link;  // the page's own address goes nowhere
  });
  window.addEventListener("hashchange", function (e) {
    places["#" + (e.oldURL.split("#")[1] || "")] = window.scrollY;
    route(true, followedLink);
    followedLink = null;
  });
  $("skip").addEventListener("click", function (e) {
    e.preventDefault();
    $("main").focus();
  });
  $("lookup-form").addEventListener("submit", function (e) { e.preventDefault(); runLookup(); });
  var recordTimer = null;
  $("rec-q").addEventListener("input", function () {
    clearTimeout(recordTimer);
    recordTimer = setTimeout(renderRecords, 150);
  });
  ["rec-source", "rec-role", "rec-uncovered"].forEach(function (id) {
    $(id).addEventListener("change", renderRecords);
  });
  if (D.research_url) $("research-file").href = D.research_url;

  $("dateline").textContent = longDate(D.edition);
  renderUpdated();
  renderDays();
  $("sample-note").hidden = !D.sample;
  if (D.contact_email) {
    var mail = $("contact-email");
    mail.appendChild(document.createTextNode("For anything private, like a takedown request, email "));
    mail.appendChild(el("a", { href: "mailto:" + D.contact_email, text: D.contact_email }));
    mail.appendChild(document.createTextNode("."));
    mail.hidden = false;
  }
  renderSavedNote();
  renderNotices();
  renderHealth();
  renderLedger();
  renderTicker();
  renderControls();
  renderDocs();
  renderOutlets();
  update();
  route();

  // Keeps the last edition readable offline (web/sw.js). The page works the same
  // without it: where it's missing or blocked, like a local preview, nothing happens.
  try {
    if (window.self === window.top && navigator.serviceWorker) {
      navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" }).catch(function () {});
    }
  } catch (e) { /* blocked by the browser */ }
  // Installing is up to the reader. This stops Chrome on Android from suggesting it.
  window.addEventListener("beforeinstallprompt", function (e) { e.preventDefault(); });
  // An installed site has no reload button, and a phone can reopen it on the page
  // from yesterday. After a few hours away, coming back loads the current edition, but
  // only once the site has answered with one: a page that can be read beats an error.
  var left = null;
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { left = Date.now(); return; }
    var away = left === null ? 0 : Date.now() - left;
    left = null;
    if (away < 4 * 3600000 || !navigator.serviceWorker || !navigator.serviceWorker.controller ||
        !window.matchMedia("(display-mode: standalone)").matches) return;
    fetch("/", { cache: "no-cache" }).then(function (r) { return r.ok ? r.text() : ""; }).then(function (page) {
      if (page.indexOf("window.STANDARD_EDITION") < 0) return;
      researchAddress();  // a search typed but not run comes back with the page
      location.reload();
    }).catch(function () {});
  });
})();
