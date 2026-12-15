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
      return el("li", {}, [ctx.plate(x), el("div", {}, [
        el("h3", { className: "headline" }, [el("a", { href: href, text: x.story.headline })]),
        ctx.coverage(x), el("span", { text: x.words })])]);
    }
    // What a day's list can't show, said plainly instead of claimed.
    function limits(day, unclear) {
      if (!day.known) return "We don't have a full record of which feeds we could read for this edition, so we can't say what only one side ran.";
      if (!day.unread.length) return "";
      var unread = "We couldn't read " + day.unread.join(" or ") + " that day";
      return unclear ? unread + ", so we left out " + plural(unclear, "story", "stories") + ": we can't say whether other sides ran " +
        (unclear === 1 ? "it" : "them") + "." : unread + ", so some stories may be missing here.";
    }
    function dayNode(day) {
      var rows = ofSide(day.found), unclear = ofSide(day.unclear).length, limit = limits(day, unclear);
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
          (unknown ? " We can't say for " + unknown + " of them." : "");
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
