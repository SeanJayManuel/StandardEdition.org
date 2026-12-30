// The blind-spot page: what only one side ran, one day at a time. Which stories
// count, and which days can't say, is decided in core.js (blindspotDays).
(function (root) {
  "use strict";
  root.EditionBlindspots = { create: function (ctx) {
    var D = ctx.D, $ = ctx.$, el = ctx.el, plural = ctx.plural;
    var core = root.EditionCore, SPECTRUM = core.SPECTRUM;
    var days = null, side = "";

    function ofSide(rows) {
      return side ? rows.filter(function (x) { return x.score.leans[0] === side; }) : rows;
    }
    function from() { return side ? " from " + side + " outlets" : ""; }
    function storyItem(date, x) {
      // Today's stories open here. Older ones have a permanent page.
      var href = date === D.edition ? "#story-" + x.story.id : core.storyPath(date, x.story.id);
      return el("li", {}, [ctx.symbol(x.story.topic), el("div", {}, [
        el("h3", { className: "headline" }, [el("a", { href: href, text: x.story.headline })]),
        ctx.coverage(x), el("span", { text: x.words })])]);
    }
    // What a day's list can't show, said plainly instead of claimed.
    function limits(day) {
      if (!day.known) return "We don't have a full record of which feeds we could read for this edition, so we can't say what only one side ran.";
      // Only the feeds a left-out story lacked are why it was left out.
      // One with a similar report is told apart from one whose feeds failed. A story can have both.
      var all = ofSide(day.unclear), unclear = all.filter(function (x) { return x.gap.unread.length; }), n = unclear.length;
      var similar = all.length - n, apart = ofSide(day.apart).length;
      var why = day.unread.filter(function (name) { return unclear.some(function (x) { return x.gap.unread.indexOf(name) >= 0; }); });
      var rest = day.unread.filter(function (name) { return why.indexOf(name) < 0; }).join(" or ");
      var told = (apart ? " We left out " + plural(apart, "story", "stories") + " that another side ran in a separate report." : "") +
        (similar ? " We left out " + plural(similar, "story", "stories") + " because another side ran a similar report that may be the same news." : "");
      if (!n) return ((rest ? "We couldn't read " + rest + " that day, so some stories may be missing here." : "") + told).trim();
      return "We couldn't read " + why.join(" or ") + " that day, so we left out " + plural(n, "story", "stories") +
        ": we can't say whether other sides ran " + (n === 1 ? "it" : "them") + "." +
        (rest ? " We couldn't read " + rest + " either, so other stories may be missing." : "") + told;
    }
    function dayNode(day) {
      var rows = ofSide(day.found), unclear = ofSide(day.unclear).length, limit = limits(day);
      var none = day.known && !rows.length && !unclear;
      return el("section", { className: "blind-day", "aria-labelledby": "blind-" + day.date }, [
        el("div", {}, [el("h2", { id: "blind-" + day.date, text: ctx.longDate(day.date) }),
          rows.length ? el("p", { text: plural(rows.length, "story", "stories") }) : null]),
        el("div", {}, [
          rows.length ? el("ul", { className: "quick" }, rows.map(function (x) { return storyItem(day.date, x); })) : null,
          none ? el("p", { text: "No blind spots" + from() + " this day." }) : null,
          limit ? el("p", { text: limit }) : null
        ])
      ]);
    }
    function links() {
      Array.prototype.forEach.call($("blind-sides").querySelectorAll("a"), function (a) {
        var of = (a.getAttribute("href").split("side=")[1] || "");
        if (of === side) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
        if (days) {
          a.querySelector(".n").textContent = days.reduce(function (n, d) {
            return n + d.found.filter(function (x) { return !of || x.score.leans[0] === of; }).length;
          }, 0);
        }
      });
    }
    function render() {
      links();
      var box = $("blind-days"), status = $("blind-status");
      var n = days.reduce(function (sum, d) { return sum + ofSide(d.found).length; }, 0);
      var unknown = days.filter(function (d) { return !d.known; }).length;
      status.textContent = !days.length ? "No editions yet. Blind spots appear here after the first one."
        : (n ? plural(n, "blind spot", "blind spots") : "No blind spots") + " listed" + from() + ", in " +
          (days.length === 1 ? "the latest edition." : "the last " + days.length + " editions.") +
          (unknown ? " We can't say for " + plural(unknown, "edition", "editions") + "." : "");
      box.innerHTML = "";
      days.forEach(function (d) { box.appendChild(dayNode(d)); });
    }
    function load() {
      var box = $("blind-days"), status = $("blind-status");
      status.textContent = "Loading past days…";
      box.innerHTML = "";
      ctx.load().then(function (index) {
        if (!index) { status.textContent = "Past days appear here once the site is live."; return; }
        days = core.research.blindspotDays(index, D);
        render();
      }).catch(function () {
        status.textContent = "Past days didn't load. Check your connection and try again.";
        var again = el("button", { type: "button", text: "Try again" });
        again.addEventListener("click", function () {
          status.setAttribute("tabindex", "-1");
          status.focus();
          load();
        });
        box.innerHTML = "";
        box.appendChild(again);
      });
    }
    // `state` is what follows "#blind-spots?", so a side can be shared and bookmarked.
    function show(state) {
      var wanted = new URLSearchParams(state || "").get("side");
      side = SPECTRUM.indexOf(wanted) >= 0 ? wanted : "";
      if (days) render();
      else { links(); load(); }
    }

    $("blind-min").textContent = String(D.rubric.blindspot_outlets);
    $("blind-feed-url").value = D.base_url + core.BLINDSPOT_FEED;
    return { show: show };
  } };
})(globalThis);
