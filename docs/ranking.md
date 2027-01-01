# How stories are chosen

This is the plain-language version of [`standardedition/rubric.py`](../standardedition/rubric.py). If the two ever disagree, the code is what ran, and the mismatch is a bug to report. Any change to the rubric must update this file in the same commit, and any change to the score must bump `VERSION` in the code.

Current rubric: **v0.4**

## The score

Each story gets a score from 0 to 1, made of four parts:

| Part | Weight | What it measures |
| --- | --- | --- |
| Breadth | 40% | How much of the spectrum covered it: left, center, right. One side is 1/3, two sides 2/3, all three 1. |
| Coverage | 25% | How many outlets covered it, on a log scale that tops out at 10 outlets. Each outlet counts by its balance weight (see [labeling](labeling.md)), so a side with more outlets on the list can't inflate this. |
| Diversity | 10% | How many kinds of outlet covered it (wire, national, regional, international), out of 3. |
| Record | 25% | 1 if an official **record** documents it: a law, a rule, a court ruling, a vote, official statistics. Otherwise 0. |

Breadth carries the most weight on purpose. A story that left, center and right all covered is, by this project's definition, news that matters across the country, not news that matters to one audience.

## Records vs. statements

Official sources are split into two roles:

- **Records** have legal or statistical standing. They add the record part of the score.
- **Statements** are an institution describing its own work, like a press release. They are shown and labeled "Official statement", but add nothing to the score.

This means no administration, of any party, can lift a story by issuing press releases about it. An official source counts as a record only if it is explicitly marked `role: record` in [`sources.yaml`](../sources.yaml).

## What makes the edition

A story is in the main edition when **both** are true:

1. Its score is at or above the threshold, and
2. At least **two** outlets covered it.

| Threshold | Score needed |
| --- | --- |
| broad | 0.30 |
| standard (default) | 0.40 |
| strict | 0.55 |

Official records and statements that no outlet has covered yet are listed separately under their topic, because they matter whether or not anyone wrote about them. Readers can hide them.

The five highest-scoring stories are the day's spotlight, with one place for each big subject.

## One place for each big subject

When one event fills the news, dozens of stories can be about it. On 29 December 2026, 35 of 91 stories were about Cuba, and they took the top three places. So on the front page each **big subject** gets one place:

- **A big subject is a name that at least 4 of the day's stories are about.** A story is about a name if the name is in its headline, or in most of its reports' headlines. "Cuban" counts as Cuba. The rule is in [`subjects.py`](../standardedition/subjects.py).
- **The highest-scoring story takes the place.** The subject's other stories that pass the reader's settings are listed under it, closed, as "31 more stories on Cuba". The places this frees go to the next stories by score.
- **The scale on top shows the whole subject.** It counts every outlet that ran any of its listed stories, once each, under the label "Coverage of all 32 stories on Cuba". On 29 December the top story, on Democrats' response, had 1 left outlet while 8 had covered Cuba, so its own count alone would mislead. That count is given in words below, and each listed story shows its own.
- **One-sided stories follow the same rule.** Once a subject has its place, its other one-sided stories aren't shown in that section, which says how many there are.
- **Scores don't change, and nothing is dropped.** All stories, the full feed, the Blind spots page and the edition file are as before. A spotlight feed (`spotlight=1`) follows the front page.
- **Some names never count,** because they run through unrelated stories: the president, public bodies, parties, US states, dates and holidays. The list is `TOO_GENERAL` in the same file. No list names a subject to limit: the rule treats whatever fills the news the same way.

### When a subject fills the news

A subject with 8 or more stories also gets its own headline and summary, so the page doesn't lead with one part of it as if it were the whole. [`overview.py`](../standardedition/overview.py) does this after the day's stories are written:

- **It's written from our own stories,** which are already checked, and goes through the same style rules and fact check against them.
- **Both sides or neither.** The model writes what supporters and opponents say as two separate sentences. If either is missing or fails a check, both are left out.
- **The branches are a fixed list:** What happened, The case for and against, Congress and politics, Other countries respond, Public reaction, Wider effects, and Also. The model only picks one for each story. It can't name a branch, because a name is framing. A branch with one story joins Also.
- **Each branch opens to show who covered each story,** and a closed one says when a side is missing. How stories were sorted decides a gap there, so the page says "No right outlet we read is in this group", never that a side ignored something.
- **Any doubt means the plain list.** That's what readers get if there's no model, the headline fails a check, the model says the stories aren't one event, or a reader's settings hide more than half of them.

The summary, its fact-check log and the branches are in the edition file under `overviews`. A second run keeps them if the subject's stories are the same.

**Tested on 29 December 2026** with Claude Haiku 5.5 on five archived days. An AI agent read the results; no person has checked them. It wrote usable overviews of Cuba for 28 and 29 December, and for 27 December with an earlier wording that didn't yet ask for both sides' positions separately. That earlier wording gave only the critics' position on 29 December, which is why the code now requires both. With the minimum lowered to 4, it declined Russia on two days and Ukraine on one, where the stories only shared a country. The sorting isn't fixed: over repeated runs a few stories moved between branches. The minimum of 8 is provisional. One overview uses about 15,000 input and 3,000 output tokens.

What this still gets wrong: a name is a blunt tool. Two unrelated stories on Russia share one place on a day with 4 or more. A subject with no single name, like a storm, isn't caught. The minimum of 4 is provisional, from the nine editions up to 29 December 2026. In those, the only big subjects were Cuba, Havana, Russia, Ukraine and Israel.

## Only one side covered

A story that doesn't reach the threshold, but that at least 2 rated outlets ran, all on one side, is a **blind spot**. It's written up and listed under "Only one side covered". It never enters the spotlight, and it stays out of the main list.

- **It counts outlets.** Weights and the score play no part, so the same rule holds for left, center and right. Before this rule, a three-outlet story on the left was dropped while the same story on the right was kept, because of how outlet weights and types add up.
- **Scores and the main list don't change.** A story already above the threshold stays there.
- **It's a fact about our list.** The RSS feed says "Among the outlets we read, only right outlets ran this", not that the other side ignored the story. On the page, the heading and the coverage bar say it. If a reader turned off a source, each story there says "Among the outlets you kept".
- **We don't claim what we couldn't check.** If a feed on a side the story lacks failed that day, the page says so and makes no claim, and that side of the coverage scale stays blank instead of striped. Each edition file lists the failed feeds under `feeds_down`. If that record is missing, we make no claim about any side the story lacks.

### Checking the other sides' reports

A story's sides are read off its own group of reports, and [grouping](clustering.md) is careful, so it leaves many reports out. On 29 December 2026 the page said only right outlets ran "US launches military strikes on Cuba, Trump says", while CBS News, Al Jazeera, the BBC and The Hill had all reported the strikes. Their reports were in other stories or on their own.

[Grouping's third step](clustering.md#third-step-leftover-reports-from-a-side-a-story-lacks) now adds some of these reports to the story. This check is for the rest. So before the page says a side didn't cover a story, [`elsewhere.py`](../standardedition/elsewhere.py) looks for that side's reports in the whole day:

- **It takes the closest reports from each side the story lacks,** by headline: up to 3 by meaning and 3 by shared words. That goes for every story with a missing side, not only one-sided ones, because "No coverage found in the right feeds" is the same claim.
- **The writer model says whether each one tells the same news.** An event, a reaction to it and a result of it are three different pieces of news. A yes is asked about again, and counts only if it's repeated.
- **Yes: we name the outlet.** "Left outlets ran this. Fox News also ran this, in a separate report." The story isn't a blind spot. It leaves the "Only one side covered" list, the Blind spots page and its feed, and stays in All stories. Its page links the report.
- **Unsure: we say we can't tell.** The side is marked unknown, like one whose feed failed, and the story leaves the same lists.
- **No: the claim stands.**

It only ever takes a claim back. The reports aren't added to the story, so scores, lanes for the main list and summaries don't change. Joining two groups needs a stricter test. If there's no model or the call fails, a report with a very similar headline counts as unsure. Every question and answer is in the edition file under `elsewhere`. Editions from before this check have no answers, so their stories are compared by shared words alone. That catches fewer.

**Tested on 29 December 2026** with Claude Haiku 5.5 on five archived days, by headline alone. An AI agent read the answers; no person has checked them. Of 46 stories the page had called one-sided, another side had run 11 in a separate report, and 3 were unsure. Those 11 included Clint Eastwood's death (Fox News), the farm bill (CBS News, The Guardian and the Washington Examiner) and a San Francisco autopsy (NewsNation), so this isn't only about days when one event fills the news. Of 167 stories with two sides, 21 had the third side elsewhere and 16 were unsure. It uses about 10,000 input and 11,000 output tokens a day, and nearly twice that on a busy one.

What it still gets wrong: a report that words the news very differently may not be picked, so a wrong claim can remain. The model sometimes calls a report on a wider subject the same news, so an outlet can be named for a report that only partly matches. The link is there to check.

### Checking each outlet

The [Outlets](https://standardedition.org/#outlets) page counts how much of what every side covered each outlet covered too. It used to look only inside each story's own group of reports. On 30 December 2026 it counted 11 stories, 5 of them about Cuba, and gave NPR, Reason and The Dispatch 0 of 11, though each had run reports on the strikes. [`outlets.py`](../standardedition/outlets.py) now does this:

- **A big subject counts once.** When two or more of the stories are about one [big subject](#one-place-for-each-big-subject), they're one entry. Any report in the subject's stories counts, and so does any with the subject's name in its headline. One opinion piece counts the same as 16 reports, so the page shows the number, like "16 reports on Cuba".
- **We look for similar reports before we say "Not found in its feed".** For each other outlet we take its closest report by meaning, by shared words, and by a name the story is about, like "Eastwood". Each is compared with one of the story's headlines at a time. If any is similar enough, the writer model is asked about it. If none is, nothing is asked. This question is looser than the one above: a follow-up, a reaction or an opinion counts, because the claim is that the outlet didn't cover the story at all. A yes must be repeated, and the page links the report.
- **Unsure: we say unclear.** With no answer, a very similar headline counts as unsure.
- **Until the check has finished, we say "at least" and "Not checked yet for other reports".** That covers editions from before this check, a run with no model, and a failed call.
- **An outlet gets no count if its feed was empty or failed, or if one of its several feeds failed.** The same goes for a whole edition with no record of which feeds failed.

Scores, stories and the main list don't change. Every question and answer is in the edition file under `outlet_checks`.

**Tested on 30 December 2026** with Claude Haiku 5.5 on five archived days, by headline alone. An AI agent read the answers; no person has checked them. It asked about 185 reports: 27 yes, 13 unsure and 145 no. It used about 2,000 to 6,700 output tokens a day.

What it still gets wrong: only an outlet's closest headlines are checked, up to three, so a report worded very differently can be missed. When grouping put a stray report in a story, the check can follow it. A subject is a name, so two unrelated stories on Russia count as one entry.

**Past days.** The [Blind spots](https://standardedition.org/#blind-spots) page lists them by day for the last 30 editions, and `/feeds/blind-spots.xml` carries the latest edition's. Both list every written story that at least 2 rated outlets ran, all on one side, including one that also reached the threshold. No reader setting changes them. Each day is judged by its own source list and its own failed feeds, never today's:

- If a feed on a side the story lacks failed that day, the story is left out, and the page says how many were.
- If another side ran it in a separate report, or may have, the story is left out, and the page says how many were.
- If an edition has no record of which feeds failed, nothing is listed for it, and the page says so.

What this still gets wrong: a feed can work and still reach back only a little way. In one test the New York Post's feed covered 1.6 hours and The Guardian's 131. With one fetch a day, a story can look one-sided because a feed had already moved on. Fixing that means fetching more often (roadmap T1). A one-sided story also depends on grouping: if two outlets on one side aren't grouped, neither counts.

## No sports, for now

Sports are left out of the edition, whatever their score. The score doesn't change: the rule runs after it, before a story is written, so nothing is spent on a story that's left out.

A group of articles is left out only when all three of these are true:

1. **More than half of its outlets filed it in a sports section.** A section is a whole part of the link's path: `sport`, `sports`, or `football` (The Guardian's soccer section). Words in the rest of the link don't count, so `/us-news/sports-betting-rises` isn't in a sports section. An outlet counts only if all its articles in the group are in one, and one outlet with many articles still counts once.
2. **No official source is in the group.** A law, rule or court record is never left out by this rule, and neither is an official item on its own.
3. **No headline in the group uses a hard-news word.** The words are `HARD_NEWS_WORDS` in [`rubric.py`](../standardedition/rubric.py): law, lawsuit, antitrust, ruling, charged, arrested, senate, governor, voters, bond vote and the like. They can only keep a story, never remove one.

We read links and not the words in a story because words catch real news. On the first real day checked, a story on US sanctions against Rwanda's army named the NBA, and a story on an Arizona House race named the NFL. Neither is a sports story, and neither is filed as one.

**Borderline cases stay in.** A tie stays in: one outlet's sports section and one outlet's news section is not "most". So does a stadium bond vote, a sports betting law, an athlete charged with a crime, or an antitrust ruling against a league, when a headline says so.

What this rule still gets wrong:

- **Some sports stays in.** A story filed outside a sports section doesn't count as sports, so a story two outlets cover, one of them on a general page, stays in. The New York Times filed a Golden State Valkyries parade under `/us/`, and CBS files Lions video under `/video/`. A headline with a hard-news word also keeps a story, even if it's only "Hall of Fame voters".
- **Some real news can be left out.** If most outlets file it in sports sections, no official source is in the group, and no headline uses one of the words, it's left out. There's no official source for court rulings yet.

Nothing is hidden. Each edition file in [`archive/`](../archive/) lists every group this rule left out under `left_out`, with its titles, links and score, and the rule in force that day. So a wrong call can be found and reported. The articles also stay in the file's `articles` and `clusters`.

## What readers can change

Readers can choose the threshold, choose topics, drop any source, hide official items, hide one-sided stories, and set their own weights for the four parts. Dropping a source re-scores every story without it. The page and the RSS feed apply exactly the same rules (`web/core.js`, with the score and lane also in `standardedition/rubric.py` for the pipeline, and tests check they match).

A reader's weights (`weights=60,20,10,10`, in the order breadth, coverage, diversity, record) count as shares of their total, so a score still runs from 0 to 1 and the thresholds stay the same. They apply only to that reader's page and feed. The published rule above still decides what gets written, so weights re-rank stories that were written, and can't bring back one it dropped.

Every story a reader's settings hide is listed with the reason (`select` in `web/core.js`): outside their categories, all its sources off, below their threshold, a one-sided story or a government item they turned off.

## Every story explains itself

Each story on the site carries a one-line reason, for example: "6 outlets across left, center and right. Backed by a government record. Score 0.87." The full score breakdown for every story is saved in that day's file in [`archive/`](../archive/).

## History

- **2026-12-29**: one place for each big subject on the front page. It changes where a story appears and not how anything scores, so the rubric's version stays the same.
- **2026-11-04**: no sports, for now. This decides what is written and not how anything scores, so the rubric stays at v0.4.
- **v0.5** (2026-11-05): added the blind-spot lane. Scores and the main list didn't change.
- **v0.4** (2026-11-04): coverage counts weighted outlets, so each side counts equally.
- **v0.3** (2026-11-04): only official records earn the record part; statements are listed but add nothing.
- **v0.2** (2026-11-04): added the record part; thresholds recalibrated.
- **v0.1** (2026-11-04): breadth 50%, coverage 35%, diversity 15%.
