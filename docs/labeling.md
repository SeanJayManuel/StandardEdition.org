# How sources are chosen and labeled

This is the plain-language version of [`sources.yaml`](../sources.yaml) and [`standardedition/sources.py`](../standardedition/sources.py). Any change to how sources are labeled or weighted must update this file in the same commit.

## What every source records

Each source in `sources.yaml` lists:

- **Name and feed address**
- **Type:** `wire`, `national`, `regional`, `international`, or `primary` (an official government source)
- **Lean:** `left`, `center`, `right`, or `unrated`
- **Role** (official sources only): `record` or `statement`. See [ranking](ranking.md).
- **Owner** (news outlets): who owns it, with the page that says so and the day it was checked. See [below](#who-owns-each-outlet).

## Where lean labels come from

A label comes from cited ratings where an outlet has them. As of 2026-12-14, 23 of the 24 outlets have one, from AllSides. A hand-set lean is a provisional starting assumption. A source can list ratings from several published media-rating services:

```yaml
- id: example
  ratings:
    ServiceA: {label: lean left, url: https://example.org/ratings/example, checked: 2026-11-15}
    ServiceB: {label: center, url: https://example.com/example, checked: 2026-11-15}
```

Each rating records the service's own label, the address of the rating page, and the day it was read there. A person or an AI agent reads the page, and the label is checked a second time before the rating is published. A rating without an address and a date is rejected. A bare label (`ServiceA: lean left`) still loads, for older edition files, but new ratings should be cited.

Each rating is turned into a number (left −2, lean left −1, center 0, lean right +1, right +2) and averaged:

| Average | Label |
| --- | --- |
| −0.5 or lower | left |
| between −0.5 and 0.5 | center |
| 0.5 or higher | right |

The raters and their individual labels are shown on the site next to the outlet, each linking to its rating page with the day it was checked, so readers can see where the label came from and where raters disagree. AllSides ratings are licensed under CC BY-NC 4.0, and the site credits AllSides wherever one is shown.

Sources without cited `ratings` carry a hand-set `lean`; these labels are provisional. A rating proposal must include the service, rating URL, original label, and date checked in its PR. Do not fabricate or imply completed verification. The intended review cadence is quarterly; record each actual review date. See [governance](governance.md) for challenges and decisions.

**Unrated** outlets count toward a story's coverage but not its breadth.

## Who owns each outlet

```yaml
- id: example
  owner: {name: Example Media Group, url: https://example.org/about, checked: 2026-12-14}
```

An owner without a name, an https address and a date is rejected. An outlet whose owner can't be confirmed has no `owner`, and the site shows none.

**The rule:** record the highest company or organization that the outlet or its parent names as owner on its own pages, and stop there.

- **Large shareholders, controlling families and founders aren't recorded.** Fox News is listed under Fox Corporation and the New York Post under News Corp. They are separate public companies, so the site doesn't say they share an owner, even though [one Murdoch family company leads the voting in both](https://www.businesswire.com/news/home/20250908174511/en).
- **Subsidiaries are passed over for the parent.** The Hill and NewsNation are both listed under Nexstar Media Group, so a story that both ran says they have the same owner. The Oregonian is listed under Advance, not Advance Local, and the Washington Examiner under The Anschutz Corporation, not Clarity Media Group.
- **A person is recorded only when the outlet names a person as its owner.** The Washington Post says it is owned by Jeff Bezos.
- **An outlet with no parent shows the organization that runs it.** This covers NPR, the BBC, DW and The Dispatch.
- **Funding isn't ownership.** A government or a donor that pays for an outlet isn't its owner for that reason. Al Jazeera English is listed under Al Jazeera Media Network, which says it isn't owned by Qatar, the state that funds it.
- **A state that owns the parent is recorded only if those pages name it.** France 24 is listed under France Médias Monde. [The French state owns that group](https://statemediamonitor.com/2026/09/france-medias-monde-fmm/), but the group's own pages that we read don't say so, and the entry stops there.
- **A nonprofit or church that owns an outlet is its owner.** Reason is listed under Reason Foundation, and The Christian Science Monitor under The First Church of Christ, Scientist.

Cite the outlet's own page or its parent's when there is one. Wikidata is a good place to start, but its entries go out of date, so don't cite it alone.

Two outlets share an owner when their owner names match exactly, so copy the name from the other entry. When a story was covered by outlets with one owner, its page says so.

Ownership is shown as a fact with its source. It never changes a lean label, a weight, a score or how stories are grouped. Each edition file keeps the owners recorded that day, and editions from before this field show none. Check owners when labels are reviewed, and change `checked` only when someone has opened the page again.

## Balance weighting

The source list will rarely have the same number of outlets on each side. So that no side counts more just because it has more outlets listed, rated outlets are weighted so each side adds up to the same total.

Example: with 4 left, 3 center and 3 right outlets, each left outlet counts 0.83 and each center or right outlet counts 1.11. The site shows each outlet's weight as "Counts as".

## Multiple feeds from one outlet

An outlet can have several RSS feeds. Short front-page feeds can miss stories between runs, and a politics feed misses much of the international news. We also read the U.S. and world sections of Fox News, the U.S. section of the New York Post and the world section of the Washington Examiner. Each keeps its existing outlet ID and rating. A link in two sections is collected once, and separate articles from the same publisher still count as one outlet on a story.

List additional section URLs under `params.extra_feeds` on the existing source. Each address gets its own robots check. A section that fails for a passing reason is tried once more with the other failed sources. If it still fails, `check-feeds` reports the problem and the edition keeps the other sections. The outlet is listed as down only if none returned articles.

## Adding or removing a source

Use the [source form](https://github.com/SeanJayManuel/StandardEdition.org/issues/new/choose) to propose a change, or open a pull request that edits `sources.yaml` and explains in the description:

1. Why the source should be included (or removed)
2. Where its lean label comes from, with links to the ratings
3. Who owns it, with a link to the page that says so
4. That `python -m standardedition.pipeline check-feeds` reports its feed as healthy

## Known gaps

- Reuters and AP do not offer public RSS feeds.
- The Supreme Court does not publish an RSS feed.
- State and local sources are not on the list yet. See the roadmap in the [README](../README.md).
