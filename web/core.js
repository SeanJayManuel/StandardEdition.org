// The Standard Edition core: the selection rubric, reader settings and RSS output.
// One copy, used by the reader page (inlined before app.js) and by the
// Cloudflare Pages function that serves custom feeds (functions/feed.xml.js).
// Python uses it too, for ready-made feeds (standardedition/reader.py). The only rules
// that also exist in Python are the score and lane (standardedition/rubric.py), because
// the pipeline needs them; tests/test_parity.py checks that both agree.
(function (root) {
  "use strict";
  var SPECTRUM = ["left", "center", "right"];
  var OUTLET_TYPES = ["wire", "national", "regional", "international"];
  var FALSE = ["0", "false", "no"];
  // The four parts of the score, in the order the weights setting lists them.
  var WEIGHT_PARTS = ["breadth", "coverage", "diversity", "record"];
  var NAME_LENGTH = 60;
  var BLINDSPOT_FEED = "/feeds/blind-spots.xml";
  // Why a story isn't shown, each named for the setting that would bring it back.
  var REASONS = [
    { id: "topic", label: "Outside your categories" },
    { id: "sources", label: "All its sources are off" },
    { id: "threshold", label: "Below your threshold" },
    { id: "blindspot", label: "One-sided stories you turned off" },
    { id: "official", label: "Government items you turned off" }
  ];
  // Example recipes. Plain settings links: they change how much is shown or what
  // ranks first, and never single out an outlet or a side of the spectrum.
  var RECIPES = [
    { name: "Every side covered it", query: "threshold=strict", note: "The most agreement: usually left, center and right." },
    { name: "Paper trail", query: "weights=20,20,10,50", note: "Stories backed by a law, rule or ruling come first." },
    { name: "No press releases", query: "statements=0", note: "Records stay. Government statements go." },
    { name: "Money and the world", query: "topics=economy,world", note: "Two categories, nothing else." }
  ];

  // Every reader setting, once. Reading and writing the address, the defaults
  // and the page's check for settings in its address all come from this list.
  var SETTINGS = [
    { name: "topics", kind: "list", value: [], allowed: function (D) { return Object.keys(D.topics); },
      aliases: function (D) { return D.topic_aliases; } },
    { name: "exclude", kind: "list", value: [] },
    { name: "threshold", kind: "choice", value: "standard", allowed: function (D) { return Object.keys(D.rubric.thresholds); } },
    // Null means the published weights, which come with the edition.
    { name: "weights", kind: "weights", value: null },
    { name: "official", kind: "flag", value: true },
    { name: "blindspots", kind: "flag", value: true },
    { name: "statements", kind: "flag", value: true },
    { name: "spotlight", kind: "flag", value: false },
    { name: "length", kind: "choice", value: "full", allowed: function () { return ["full", "headlines"]; } },
    { name: "recipe", kind: "text", value: "" }
  ];
  var DEFAULTS = {};
  SETTINGS.forEach(function (x) { DEFAULTS[x.name] = x.value; });

  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  // A recipe's name comes from whoever made the link, so it's cut down to plain
  // text: no line breaks, invisible characters or text-direction tricks.
  function cleanName(v) {
    return String(v).replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]/g, "")
      .replace(/\s+/g, " ").trim().slice(0, NAME_LENGTH).replace(/[\ud800-\udbff]$/, "").trim();
  }

  function create(D) {
    var R = D.rubric;

    function isStatement(s) { return s.type === "primary" && s.role !== "record"; }

    // ---------- rubric (score matches rubric.py)
    function score(sourceIds, weights) {
      var w = weights || R.weights;
      var seen = {}, outlets = [], hasRecord = false, hasStatement = false;
      sourceIds.forEach(function (id) {
        var s = D.sources[id];
        if (!s || seen[id]) return;
        seen[id] = true;
        if (s.type !== "primary") outlets.push(s);
        else if (s.role === "record") hasRecord = true;
        else hasStatement = true;
      });
      var leans = SPECTRUM.filter(function (l) { return outlets.some(function (s) { return s.lean === l; }); });
      var types = OUTLET_TYPES.filter(function (t) { return outlets.some(function (s) { return s.type === t; }); });
      var parts = {
        breadth: leans.length / 3,
        coverage: Math.min(Math.log2(1 + outlets.reduce(function (n, s) { return n + (s.weight || 1); }, 0)) / Math.log2(1 + R.coverage_cap), 1),
        diversity: Math.min(types.length / 3, 1),
        record: hasRecord ? 1 : 0
      };
      var total = 0, points = {};
      WEIGHT_PARTS.forEach(function (k) { points[k] = w[k] * parts[k]; total += points[k]; });
      return {
        total: Math.round(total * 1000) / 1000, parts: parts, points: points, custom: w !== R.weights,
        outlets: outlets.length, leans: leans,
        ratedOutlets: outlets.filter(function (s) { return SPECTRUM.indexOf(s.lean) >= 0; }).length,
        hasPrimary: hasRecord || hasStatement, hasRecord: hasRecord, hasStatement: hasStatement
      };
    }
    // A reader's weights are four whole numbers from 0 to 100, in WEIGHT_PARTS order.
    // Only their shares matter, so a score still runs from 0 to 1 and the thresholds
    // still apply. Anything invalid, or the published weights at any scale, is null.
    function cleanWeights(v) {
      if (!v || v.length !== WEIGHT_PARTS.length) return null;
      if (!v.every(function (n) { return n === Math.floor(n) && n >= 0 && n <= 100; })) return null;
      var sum = v.reduce(function (a, b) { return a + b; }, 0);
      if (!sum) return null;
      var same = WEIGHT_PARTS.every(function (k, i) { return Math.abs(v[i] / sum - R.weights[k]) < 1e-9; });
      return same ? null : v;
    }
    function weightsFor(p) {
      if (!p.weights) return R.weights;
      var sum = p.weights.reduce(function (a, b) { return a + b; }, 0), w = {};
      WEIGHT_PARTS.forEach(function (k, i) { w[k] = p.weights[i] / sum; });
      return w;
    }
    function isBlindspot(sc) { return sc.leans.length === 1 && sc.ratedOutlets >= R.blindspot_outlets; }
    function lane(sc, p) {
      if (sc.outlets >= R.min_outlets && sc.total >= R.thresholds[p.threshold]) return "main";
      if (p.blindspots !== false && isBlindspot(sc)) return "blindspot";
      if (sc.hasPrimary && p.official) return "official";
      return null;
    }
    // What a story's coverage shows and can't show. A side with an unread feed
    // can't be called absent, and leaving out a source changes what "only" means.
    // With no record of which feeds failed, no side can be called absent.
    // Nor can a side that ran it in a report grouping left out of the story
    // (standardedition/elsewhere.py): that side is in `apart`, not `missing`. If such a
    // report only may be the same news, its side is unknown, like an unread one.
    function coverageGap(x, p) {
      var none = SPECTRUM.filter(function (l) { return x.score.leans.indexOf(l) < 0; });
      function lean(id) { return D.sources[id].lean; }
      function names(ids) {
        return ids.filter(function (id, i) { return ids.indexOf(id) === i; }).map(function (id) { return D.sources[id].name; });
      }
      function others(sure) {
        return (x.others || []).filter(function (a) { return a.sure === sure && none.indexOf(lean(a.source_id)) >= 0; })
          .map(function (a) { return a.source_id; });
      }
      var ran = others(true), apart = none.filter(function (l) { return ran.some(function (id) { return lean(id) === l; }); });
      var missing = none.filter(function (l) { return apart.indexOf(l) < 0; });
      var similar = others(false).filter(function (id) { return apart.indexOf(lean(id)) < 0; });
      var off = excluded(p), down = D.feeds_down || [];
      var unread = down.filter(function (id) {
        var s = D.sources[id];
        return s && missing.indexOf(s.lean) >= 0 && off.indexOf(id) < 0;
      });
      return {
        apart: apart, ranApart: names(ran), similar: names(similar),
        missing: missing,
        unreadSides: missing.filter(function (l) {
          return D.coverage_known === false || unread.concat(similar).some(function (id) { return lean(id) === l; });
        }),
        unread: names(unread),
        ours: keptAll(p)
      };
    }
    // Whether the reader kept every rated outlet. With one turned off, a side can look
    // empty because of their settings, so nothing may say we found no coverage there.
    function keptAll(p) {
      return !excluded(p).some(function (id) { return D.sources[id] && SPECTRUM.indexOf(D.sources[id].lean) >= 0; });
    }
    function few(names) {
      if (names.length > 3) names = names.slice(0, 2).concat((names.length - 2) + " others");
      return names.length > 1 ? names.slice(0, -1).join(", ") + " and " + names[names.length - 1] : names[0];
    }
    function unreadWords(g) {
      if (D.coverage_known === false) return "We don't have a full record of which feeds we could read for this edition";
      var why = g.unread.length ? ["we couldn't read " + g.unread.join(" or ") + " today"] : [];
      if (g.similar.length) {
        why.push(few(g.similar) + " ran " + (g.similar.length === 1 ? "a similar report" : "similar reports") + " that may be the same news");
      }
      return why.join(", and ").replace(/^w/, "W");
    }
    function apartWords(g) {
      return few(g.ranApart) + " also ran this, in " + (g.ranApart.length === 1 ? "a separate report" : "separate reports");
    }
    // Two outlets on one side ran it, and so did another side, outside this story's reports.
    function ranApart(x) { return isBlindspot(x.score) && coverageGap(x, DEFAULTS).apart.length > 0; }
    function blindspotWords(x, p) {
      var g = coverageGap(x, p), sc = x.score;
      var ran = sc.leans[0][0].toUpperCase() + sc.leans[0].slice(1) + " outlets ran this. ";
      if (g.apart.length) return ran + apartWords(g) + ".";
      if (g.unreadSides.length) return ran + unreadWords(g) + ", so we can't say whether other sides did.";
      return (g.ours ? "Among the outlets we read" : "Among the outlets you kept") + ", only " + sc.leans[0] + " outlets ran this.";
    }
    function explain(sc) {
      if (sc.outlets === 0 && sc.hasPrimary) {
        return sc.hasRecord ? "A government record; no coverage found in our feeds." : "A government statement; no coverage found in our feeds.";
      }
      var spectrum = !sc.leans.length ? "no rated outlets"
        : sc.leans.length === 1 ? sc.leans[0]
        : sc.leans.slice(0, -1).join(", ") + " and " + sc.leans[sc.leans.length - 1];
      return sc.outlets + (sc.outlets === 1 ? " outlet" : " outlets") + " across " + spectrum + "." +
        (sc.hasRecord ? " Backed by a government record." : "") + " Score " + sc.total.toFixed(2) +
        (sc.custom ? " with your weights." : ".");
    }
    function leftOutWhy(reason, x, p) {
      var s = x.story, sc = x.score;
      var known = s.articles.filter(function (a) { return D.sources[a.source_id]; });
      if (reason === "topic") return "Its category, " + (D.topics[s.topic] || s.topic) + ", isn't one you chose.";
      if (reason === "sources") {
        if (!known.length) return "None of its sources are on the source list any more.";
        var onlyStatements = !p.statements && known.every(function (a) {
          return isStatement(D.sources[a.source_id]) && p.exclude.indexOf(a.source_id) < 0;
        });
        return onlyStatements ? "It comes only from government statements, and you turned those off."
          : "You turned off every source that covered it.";
      }
      var needs = R.thresholds[p.threshold], short = [];
      if (sc.outlets < R.min_outlets) {
        short.push("Only " + plural(sc.outlets, "outlet", "outlets") + " covered it; it needs at least " + R.min_outlets + ".");
      }
      if (sc.total < needs) {
        short.push("Score " + sc.total.toFixed(2) + (sc.custom ? " with your weights" : "") + "; your setting needs " + needs.toFixed(2) + ".");
      }
      if (x.articles.length < known.length) short.push("Sources you turned off no longer count toward it.");
      if (reason === "blindspot") return short.concat("You turned off one-sided stories.").join(" ");
      if (reason === "threshold") return short.join(" ");
      var item = "A government " + (sc.hasRecord ? "record" : "statement");
      return (sc.outlets ? [item + " that didn't make the main list."].concat(short) : [item + " with no coverage found in our feeds."])
        .concat("You turned those off.").join(" ");
    }
    // This edition's blind spots, before any reader setting: what the blind-spot page
    // and feed list. A story is left out (`unclear`) when a feed on a side it lacks
    // couldn't be read or has a similar report, and nothing is claimed when feed status
    // wasn't recorded. One that another side ran in a separate report isn't one (`apart`).
    function blindspots() {
      var res = { known: D.coverage_known !== false, found: [], unclear: [], apart: [], unread: [] };
      if (!res.known) return res;
      res.unread = (D.feeds_down || []).filter(function (id) { return D.sources[id] && SPECTRUM.indexOf(D.sources[id].lean) >= 0; })
        .map(function (id) { return D.sources[id].name; });
      D.stories.forEach(function (s) {
        var x = scoreStory(s, []);
        if (!isBlindspot(x.score)) return;
        x.lane = "blindspot";
        x.sources = D.sources;
        x.gap = coverageGap(x, DEFAULTS);
        x.words = blindspotWords(x, DEFAULTS);
        x.why = x.words + " " + explain(x.score);
        (x.gap.apart.length ? res.apart : x.gap.unreadSides.length ? res.unclear : res.found).push(x);
      });
      res.found.sort(byScore);
      return res;
    }
    function excluded(p) {
      if (p.statements) return p.exclude;
      return p.exclude.concat(Object.keys(D.sources).filter(function (id) { return isStatement(D.sources[id]); }));
    }
    function scoreStory(s, exclude, weights) {
      function on(a) { return D.sources[a.source_id] && exclude.indexOf(a.source_id) < 0; }
      var kept = s.articles.filter(on);
      return { story: s, articles: kept, others: (s.elsewhere || []).filter(on), score: score(kept.map(function (a) { return a.source_id; }), weights) };
    }
    function byScore(a, b) { return b.score.total - a.score.total || a.story.id - b.story.id; }
    function select(p) {
      var shown = [], filtered = [], ex = excluded(p), w = weightsFor(p);
      D.stories.forEach(function (s) {
        var x = scoreStory(s, ex, w), reason = null;
        if (p.topics.length && p.topics.indexOf(s.topic) < 0) reason = "topic";
        else if (!x.articles.length) reason = "sources";
        else {
          x.lane = lane(x.score, p);
          if (x.lane === "blindspot" && ranApart(x)) x.lane = "separate"; // listed the same, with no claim
          if (x.lane) {
            x.why = (x.lane === "blindspot" || x.lane === "separate" ? blindspotWords(x, p) + " " : "") + explain(x.score);
            shown.push(x);
            return;
          }
          reason = x.score.hasPrimary ? "official" : isBlindspot(x.score) && !ranApart(x) ? "blindspot" : "threshold";
        }
        x.reason = reason;
        x.why = leftOutWhy(reason, x, p);
        filtered.push(x);
      });
      return { shown: shown.sort(byScore), hidden: filtered.length, filtered: filtered.sort(byScore) };
    }
    // Everyone who covered any part of a subject. One part's own count would read as if
    // it were the whole subject's. An outlet counts once, however many parts it ran.
    function together(items) {
      var articles = items.reduce(function (all, x) { return all.concat(x.articles); }, []);
      var others = items.reduce(function (all, x) { return all.concat(x.others || []); }, []);
      return { story: items[0].story, articles: articles, others: others, score: score(articles.map(function (a) { return a.source_id; })) };
    }
    // The subject's own headline and summary, with the stories this reader sees in their
    // branches. A reader who sees under half of them would get a summary of stories that
    // aren't there, so they get the plain list instead.
    function overviewOf(subject, items) {
      var o = (D.overviews || []).filter(function (x) { return x.subject === subject; })[0];
      if (!o) return null;
      var left = items.slice(), all = 0;
      var branches = o.branches.map(function (b) {
        all += b.stories.length;
        var mine = items.filter(function (x) { return b.stories.indexOf(x.story.id) >= 0; });
        left = left.filter(function (x) { return mine.indexOf(x) < 0; });
        return { id: b.id, name: b.name, items: mine };
      });
      if (left.length || items.length * 2 < all) return null;
      branches = branches.filter(function (b) { return b.items.length; });
      branches.forEach(function (b) { b.whole = together(b.items); });
      return { headline: o.headline, bullets: o.bullets, written_by: o.written_by, branches: branches };
    }
    // The front page: the top stories, with one place for each big subject
    // (standardedition/subjects.py). Another story on a subject that already has its
    // place goes in that story's `more`, so one event can't fill the page. The same
    // rule holds for one-sided stories. Order and scores don't change.
    function frontPage(shown) {
      var placed = [], oneSided = [], folded = [];
      function holder(x) {
        return placed.filter(function (p) { return p.subject && (x.story.subjects || []).indexOf(p.subject) >= 0; })[0];
      }
      function place(x) {
        var p = { item: x, subject: (x.story.subjects || [])[0] || null, more: [] };
        placed.push(p);
        return p;
      }
      var top = [];
      shown.forEach(function (x) {
        if (x.lane === "main" && top.length < R.spotlight && !holder(x)) top.push(place(x));
      });
      function onTop(x) { return top.some(function (p) { return p.item === x; }); }
      shown.forEach(function (x) {
        if (onTop(x) || !x.score.outlets) return;
        var p = holder(x);
        if (p) p.more.push(x);
        // This list's heading is a claim, so a story another side ran, or may have, isn't in it.
        var gap = isBlindspot(x.score) && coverageGap(x, DEFAULTS);
        if (!gap || gap.apart.length || gap.similar.length) return;
        if (p) folded.push({ item: x, subject: p.subject });
        else { oneSided.push(x); place(x); }
      });
      top.forEach(function (p) { 
        var items = [p.item].concat(p.more);
        p.whole = p.more.length ? together(items) : null;
        p.overview = p.whole && overviewOf(p.subject, items);
      });
      return { top: top, oneSided: oneSided, folded: folded };
    }
    function spotlight(shown) {
      return frontPage(shown).top.map(function (p) { return p.item; });
    }

    // ---------- preferences
    function list(x, v) {
      var allowed = x.allowed && x.allowed(D), aliases = (x.aliases && x.aliases(D)) || {};
      return v.split(",").map(function (i) {
        i = i.trim();
        return Object.prototype.hasOwnProperty.call(aliases, i) ? aliases[i] : i;
      }).filter(function (i, n, arr) {
        return i && (!allowed || allowed.indexOf(i) >= 0) && arr.indexOf(i) === n;
      }).sort();
    }
    function fromQuery(search) {
      var q = new URLSearchParams(search);
      var p = clone(DEFAULTS);
      SETTINGS.forEach(function (x) {
        if (!q.has(x.name)) return;
        var v = q.get(x.name);
        if (x.kind === "list") p[x.name] = list(x, v);
        else if (x.kind === "flag") p[x.name] = FALSE.indexOf(v) < 0;
        else if (x.kind === "weights") p[x.name] = cleanWeights(v.split(",").map(function (n) { return /^\s*\d+\s*$/.test(n) ? Number(n) : NaN; }));
        else if (x.kind === "text") p[x.name] = cleanName(v);
        else if (x.allowed(D).indexOf(v) >= 0) p[x.name] = v;
      });
      return p;
    }
    function toQuery(p) {
      var parts = [];
      SETTINGS.forEach(function (x) {
        var v = p[x.name];
        if (x.kind === "list") { if (v.length) parts.push(x.name + "=" + v.map(encodeURIComponent).join(",")); }
        else if (v !== x.value) parts.push(x.name + "=" + (x.kind === "flag" ? (v ? "1" : "0") : x.kind === "text" ? encodeURIComponent(v) : v));
      });
      return parts.join("&");
    }
    function link(p, path) {
      var q = toQuery(p);
      return D.base_url + path + (q ? "?" + q : "");
    }
    function recipes() {
      return RECIPES.map(function (r) {
        return { name: r.name, note: r.note, query: r.query + "&recipe=" + encodeURIComponent(r.name) };
      });
    }

    // ---------- RSS
    function esc(s) {
      return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }
    function rss(p, baseUrl) {
      var res = select(p);
      var q = toQuery(p);
      return channel(p.spotlight ? spotlight(res.shown) : res.shown, p, baseUrl, {
        title: "The Standard Edition" + (p.recipe ? " (reader recipe: " + p.recipe + ")" : ""),
        about: "The day's news, twice a day, without the noise.", page: "/", self: "/feed.xml" + (q ? "?" + q : "")
      });
    }
    // The ready-made blind-spot feed. Its items keep the main feed's links and GUIDs.
    function blindspotRss(baseUrl) {
      return channel(blindspots().found, DEFAULTS, baseUrl, {
        title: "The Standard Edition: Blind spots",
        about: "Stories only one side ran, among the outlets we read. A gap isn't proof of anything. It's worth a second look.",
        page: "/#blind-spots", self: BLINDSPOT_FEED
      });
    }
    function channel(items, p, baseUrl, about) {
      var pub = new Date(D.edition + "T12:00:00Z").toUTCString().replace("GMT", "+0000");
      var out = [
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>',
        "<title>" + esc(about.title) + "</title>",
        "<link>" + esc(baseUrl + about.page) + "</link>",
        '<atom:link href="' + esc(baseUrl + about.self) + '" rel="self" type="application/rss+xml"/>',
        "<description>" + esc(about.about) + "</description>",
        "<language>en-us</language><ttl>720</ttl>",
        "<lastBuildDate>" + pub + "</lastBuildDate>"
      ];
      items.forEach(function (x) {
        var s = x.story, html = "";
        if (p.length === "full") {
          html += "<ul>" + s.bullets.map(function (b) { return "<li>" + esc(b) + "</li>"; }).join("") + "</ul>";
          if (s.whats_next) html += "<p><b>What's next:</b> " + esc(s.whats_next) + "</p>";
        }
        html += "<p><i>" + esc(x.why) + "</i></p>";
        html += "<p>Sources: " + x.articles.map(function (a) {
          return '<a href="' + esc(a.url) + '">' + esc(D.sources[a.source_id].name) + "</a>";
        }).join(", ") + "</p>";
        var title = x.lane === "main" || x.lane === "separate" ? s.headline
          : x.lane === "blindspot" ? (coverageGap(x, p).unreadSides.length ? "Coverage unclear: " : "One side only: ") + s.headline
          : (x.score.hasRecord ? "Government record: " : "Government statement: ") + s.headline;
        out.push("<item><title>" + esc(title) + "</title>" +
          "<link>" + esc(baseUrl + storyPath(D.edition, s.id)) + "</link>" +
          '<guid isPermaLink="false">standardedition-' + D.edition + "-" + s.id + "</guid>" +
          "<category>" + esc(D.topics[s.topic] || s.topic) + "</category>" +
          "<pubDate>" + pub + "</pubDate>" +
          "<description>" + esc(html) + "</description></item>");
      });
      out.push("</channel></rss>\n");
      return out.join("");
    }

    return {
      DEFAULTS: DEFAULTS, score: score, lane: lane, isBlindspot: isBlindspot, coverageGap: coverageGap, blindspotWords: blindspotWords, unreadWords: unreadWords, apartWords: apartWords, explain: explain, scoreStory: scoreStory,
      select: select, spotlight: spotlight, frontPage: frontPage, fromQuery: fromQuery, toQuery: toQuery, rss: rss,
      blindspots: blindspots, blindspotRss: blindspotRss,
      isStatement: isStatement, excluded: excluded, keptAll: keptAll, cleanWeights: cleanWeights, cleanName: cleanName,
      weightsFor: weightsFor, link: link, recipes: recipes
    };
  }

  // ---------- research tools (coverage lookup, records search)
  // These describe coverage. They never judge whether a claim is true.
  var STOP = ("a an and are as at be been but by for from has have he her his i if in into is it its of on or " +
    "our she so than that the their them they this to was were will with you your not no after over says said " +
    "new more about who what when where why how http https www com org gov html").split(" ");
  function tokens(text) {
    return (String(text || "").toLowerCase().match(/[a-z0-9]+(?:\.[0-9]+)?/g) || [])
      .map(function (w) { return w.length > 4 && /[^s]s$/.test(w) ? w.slice(0, -1) : w; })
      .filter(function (w) { return w.length > 1 && STOP.indexOf(w) < 0; });
  }
  function isUrl(q) { return /^https?:\/\//i.test(String(q).trim()); }
  function urlWords(q) {
    // Only the words in the path: dates, ids and the site's own name say nothing about the story.
    try {
      return new URL(String(q).trim()).pathname.split(/[\/_\-.]+/)
        .filter(function (w) { return /[a-z]/i.test(w) && !/^(index|html?|php|amp|article|story|news)$/i.test(w); }).join(" ");
    } catch (e) { return q; }
  }

  // Both searches run over lists of positions: which stories or records hold a
  // word or a link. The page gathers the lists from the index it downloaded. The
  // export saves the same lists in small files (web/search_cli.cjs), so the MCP
  // function can answer without the index. `find` and `findRecords` hold the rules
  // for both.
  function gather(items, keysOf) {
    var at = new Map();
    items.forEach(function (item, i) {
      keysOf(item).forEach(function (k) {
        var list = at.get(k);
        if (!list) at.set(k, [i]);
        else if (list[list.length - 1] !== i) list.push(i);
      });
    });
    return at;
  }
  function lazy(make) { var made; return function () { return made || (made = make()); }; }
  function listed(map) { return function (k) { return map().get(k) || []; }; }
  function linkKey(url) { return url.replace(/\/$/, ""); }
  function storyWords(s) {
    return tokens([s.headline].concat(s.bullets, s.articles.map(function (a) { return a.title; })).join(" "));
  }
  function recordWords(r) { return tokens(r.title + " " + r.summary + " " + r.story_headline); }
  function newest(a, b) { return a.published_at < b.published_at ? 1 : a.published_at > b.published_at ? -1 : 0; }

  // The lists for a whole index, kept so a second search doesn't read every word again.
  var SEARCHABLE = new WeakMap();
  function searchable(index) {
    if (!SEARCHABLE.has(index)) {
      var records = index.records ? index.records.slice().sort(newest) : [];
      var links = lazy(function () {
        return gather(index.stories, function (s) { return s.articles.map(function (a) { return linkKey(a.url); }); });
      });
      var words = lazy(function () { return gather(index.stories, storyWords); });
      var recordsWords = lazy(function () { return gather(records, recordWords); });
      SEARCHABLE.set(index, {
        stories: { count: index.stories ? index.stories.length : 0, date: function (i) { return index.stories[i].date; },
                   links: links, words: words, link: listed(links), word: listed(words) },
        records: { count: records.length, sorted: records, item: function (i) { return records[i]; },
                   words: recordsWords, word: listed(recordsWords) }
      });
    }
    return SEARCHABLE.get(index);
  }

  function once(words) { return words.filter(function (w, i) { return words.indexOf(w) === i; }); }
  // What a claim, headline or link asks for: the words to look up, and the link if it is one.
  function plan(query) {
    var q = String(query || "").trim(), link = isUrl(q) ? linkKey(q) : null;
    var words = once(tokens(link === null ? q : urlWords(q)));
    return { empty: !q, link: link, words: words };
  }

  // Positions of the stories that match, best first. `stories` has count, date(i), link(key) and word(w).
  function find(stories, asked, opts) {
    opts = opts || {};
    if (asked.empty) return { matches: [], how: "empty" };
    var exact = asked.link === null ? [] : stories.link(asked.link);
    if (exact.length) return { matches: exact.map(function (i) { return { at: i, strength: 1 }; }), how: "link" };
    if (!asked.words.length) return { matches: [], how: "words" };
    var total = 0, hits = new Float64Array(stories.count);
    asked.words.forEach(function (w) {
      var at = stories.word(w), idf = Math.log((stories.count + 1) / (at.length + 0.5));
      total += idf;
      for (var n = 0; n < at.length; n++) hits[at[n]] += idf;
    });
    // Strongest first, then newest, then last in the index. A common word can match
    // thousands, so only the best few are kept in order, never the whole list sorted.
    var min = opts.min || 0.4, limit = opts.limit || 5, best = [];
    function before(a, b) {
      if (a.strength !== b.strength) return a.strength > b.strength;
      var x = stories.date(a.at), y = stories.date(b.at);
      return x === y ? a.at > b.at : x > y;
    }
    for (var i = 0; i < hits.length; i++) {
      if (!hits[i]) continue;
      var m = { at: i, strength: Math.round((hits[i] / (total || 1)) * 100) / 100 };
      if (m.strength < min || (best.length === limit && !before(m, best[limit - 1]))) continue;
      var place = best.length;
      while (place && before(m, best[place - 1])) place--;
      best.splice(place, 0, m);
      if (best.length > limit) best.pop();
    }
    return { matches: best, how: "words" };
  }

  // Find stories in the index that match a claim, headline or link.
  function lookup(index, query, opts) {
    if (!index) return { matches: [], how: "empty" };
    var found = find(searchable(index).stories, plan(query), opts);
    return { how: found.how, matches: found.matches.map(function (m) { return { story: index.stories[m.at], strength: m.strength }; }) };
  }

  // The earlier days of a story, oldest first. Null when the index can't say: it
  // didn't load, it doesn't have this story, or the story has no thread. Threads
  // are matched whole, because the end of a thread id is a position, not a story id.
  function earlier(index, date, id) {
    if (!index) return null;
    var me = index.stories.filter(function (s) { return s.date === date && s.id === id; })[0];
    if (!me || !me.thread_id) return null;
    var days = index.stories.filter(function (s) { return s.thread_id === me.thread_id && s.date < date; })
      .sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
    return { days: days, missing: Math.max(0, (me.day || 1) - 1 - days.length) };
  }

  // The words a records filter asks for. Null means only stop words: nothing to search for.
  function recordPlan(f) {
    var words = once(tokens(f.q || ""));
    return String(f.q || "").trim() && !words.length ? null : words;
  }

  // Positions of the records that pass the filter, newest first. Every search word
  // must appear (in any order). `records` is already newest first, and has count,
  // word(w) and item(i): at least the record's source_id, role, outlets and date.
  function findRecords(records, f) {
    var words = recordPlan(f), found = [];
    if (!words) return found;
    function keep(i) {
      var r = records.item(i);
      if (f.source && r.source_id !== f.source) return;
      if (f.role && r.role !== f.role) return;
      if (f.uncovered && r.outlets > 0) return;
      if (f.from && r.date < f.from) return;
      if (f.to && r.date > f.to) return;
      found.push(i);
    }
    if (!words.length) {
      for (var i = 0; i < records.count; i++) keep(i);
      return found;
    }
    words.map(records.word).reduce(function (a, b) {
      var both = new Set(b);
      return a.filter(function (i) { return both.has(i); });
    }).forEach(keep);
    return found;
  }

  // Filter government records.
  function searchRecords(index, f) {
    if (!index) return [];
    var records = searchable(index).records;
    return findRecords(records, f || {}).map(records.item);
  }

  // Edition-specific evidence; an absent source is never inferred to be silent.
  function coverageContext(index, story, currentSources) {
    var snapshot = (index.editions || {})[story.date];
    var sources = snapshot ? snapshot.sources : currentSources;
    var known = !!(snapshot && snapshot.coverage_known);
    var down = snapshot ? snapshot.feeds_down || [] : [];
    // A report outside the story counts too, even one that only may be the same news.
    var covered = story.articles.concat(story.elsewhere || []).map(function (a) { return a.source_id; });
    var rated = Object.keys(sources).filter(function (id) {
      return sources[id].type !== "primary" && SPECTRUM.indexOf(sources[id].lean) >= 0;
    });
    return {
      sources: sources, known: known,
      not_observed: known ? rated.filter(function (id) { return covered.indexOf(id) < 0 && down.indexOf(id) < 0; }) : [],
      unavailable: down.filter(function (id) { return sources[id]; }),
      not_monitored: snapshot ? Object.keys(currentSources).filter(function (id) { return !sources[id]; }) : []
    };
  }
  // Each edition in the index with its blind spots, newest first. Every day is judged
  // by its own source list and its own failed feeds, never by today's.
  function blindspotDays(index, D) {
    return index.days.map(function (date) {
      var then = (index.editions || {})[date] || {};
      var day = create(Object.assign({}, D, {
        edition: date, sources: then.sources || {}, feeds_down: then.feeds_down || [], coverage_known: then.coverage_known === true,
        stories: index.stories.filter(function (s) { return s.date === date; })
      }));
      return Object.assign({ date: date }, day.blindspots());
    });
  }
  function storyPath(date, id) {
    return "/editions/" + encodeURIComponent(date) + "/stories/" + encodeURIComponent(id) + "/";
  }

  root.EditionCore = {
    storyPath: storyPath, BLINDSPOT_FEED: BLINDSPOT_FEED,
    create: create, DEFAULTS: DEFAULTS, SETTINGS: SETTINGS, SPECTRUM: SPECTRUM,
    WEIGHT_PARTS: WEIGHT_PARTS, REASONS: REASONS,
    research: {
      coverageContext: coverageContext, tokens: tokens, lookup: lookup, searchRecords: searchRecords, earlier: earlier, blindspotDays: blindspotDays,
      searchable: searchable, plan: plan, find: find, recordPlan: recordPlan, findRecords: findRecords
    }
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
