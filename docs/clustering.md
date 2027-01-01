# How articles are grouped into stories

This is the plain-language version of [`standardedition/cluster.py`](../standardedition/cluster.py) and [`standardedition/same_event.py`](../standardedition/same_event.py). Any change to grouping must update this file in the same commit.

Different outlets write about the same event with different headlines. Before stories can be scored, articles about the same event have to be grouped together. Grouping matters: if two articles about one event end up apart, each looks like it had narrower coverage than it really did.

## Current method

1. **Compare meaning.** Each article's headline and the first 300 characters of its summary are turned into a sentence embedding by a small open model (`all-MiniLM-L6-v2`), which runs on the build machine and costs nothing per use. Similar meanings score high even when outlets use different words.
2. **Require a shared name.** Two articles can join only if they share a proper name that few of the day's articles use (at most 5% of them, or 12 if that's more). Embeddings rate any two stories from one news cycle as alike, and the name tells them apart. Names are learned from the day's text: words capitalised mid-sentence and rarely used in lower case.
3. **Join by average.** Groups form by average linkage: two groups join only if their articles are similar **on average** (at least 0.60). One close pair can't chain two stories together.
4. **Keep some things apart.** Articles more than 48 hours apart never join. Two documents from the same government source never join, even when their boilerplate ("Final rule: ...") looks alike. Live blogs never join anything, because they touch every story of the day. So a live blog's coverage doesn't count toward any story.

## Second step: joining an event that was split

The method above is careful, so it sometimes leaves one event in two groups. On 22 December 2026, Israeli Prime Minister Gadi Eisenkot's meeting with President Trump was one story and the gifts he brought to it was another. Neither looked as if all three sides had covered it. Together, they had.

So before anything is scored or written, a second step looks for halves of one event:

1. **Find groups that look alike.** Only groups that could become a story are compared, by the words in their headlines and summaries (TF-IDF, at least 0.15). At most 12 pairs go on, the most alike first.
2. **Ask the model that writes the stories.** It reads both groups' reports and answers whether they're the same event: one specific happening, so that one headline would be true of every report. Something said, done or handed over at an event is part of it. A cause, a result or a reaction is a different event, and so is anything that only shares a subject. Separate news from one interview, speech or hearing is separate events, even though the occasion is the same. An occasion the whole world or country marks, such as New Year's Eve, is one event when both groups report it as a whole, but what happened in one place during it is its own event.
3. **Join only on a clear yes.** A pair that gets a yes is asked about again, three times in all. A single no keeps the groups apart.

**A wrong join is worse than a missed one,** so every doubt keeps two groups apart:

- **A chain doesn't join its ends.** If A matches B and B matches C, A and C aren't joined unless they match too. A group comes in only if the answer was yes for it and every group already there. When the answers disagree, the most alike pair joins and the third group stays out.
- **Official sources follow the same rule as before.** Two documents from one agency never end up in one story. Two groups made only of official documents are never joined, or asked about.
- **The 48-hour limit still holds.**
- **No model, no join.** With no writer, the demo writer, an error or a reply that can't be read, the groups stay as they were and the edition comes out. A reply that can't be read is asked for once more first.

Scores, coverage, the sports rule and the coverage of government records all come from the joined group. If a joined group is mostly sports, all of it is left out.

**Later runs on the same day.** The second run reads the first run's answers from the edition file. A joined story stays joined, whatever the model would say now, because it's already published. It's asked about again only if a half has more than doubled or has been grouped with other reports, and it comes apart if joining would put two documents from one agency together. A no stands until one of the groups gets a new report or the wording of the question changes.

**If both halves were already published,** the joined story keeps the link of the one that shares the most reports with it. The other leaves the edition once more than half its reports are in the joined story. The other link still works: it shows the joined story. Its number is never given to another story. The edition file lists it under `moved`.

Every pair asked about is in the edition file under `editorial.grouping.joins`, with the answer, the reason the model gave, and whether the groups were joined.

## Third step: leftover reports from a side a story lacks

The second step only compares groups that could be stories, so it never sees a report that no other outlet's was grouped with. On 1 January 2027 the story on New Year's celebrations around the world showed left and right outlets and no center one. The BBC's report of the same celebrations had been read, but was in a group by itself.

So once the groups are joined, each story that lacks a side is compared with that side's leftover reports, by shared words (at least 0.15). At most 12 pairs go on, the most alike first. They get the same question as the second step, and need the same three yeses. A report that passes joins the story: it's listed with the others, its side counts as covered, and the score and summary include it.

- **Only for a missing side.** A leftover from a side the story already has isn't asked about.
- **One story each.** A report that fits two stories goes into the most alike one, or the one it was already published in.
- **The other limits hold:** 48 hours, no live blogs, no sports, and no answer means it stays out.

What was asked and answered is under `editorial.grouping.joins.leftovers`. A report this step misses or turns down can still be named on the page as [a separate report](ranking.md#checking-the-other-sides-reports).

## If the embedding model can't load

The edition still runs, grouped by words (TF-IDF, average linkage, at least 0.14), with no name check. This method is also used for sample data and tests. It makes more mistakes. Every edition file says which method ran, under `editorial.grouping`.

## Settings

| Setting | Default | Environment variable |
| --- | --- | --- |
| Similarity needed, embeddings | 0.60 | `SE_EMBEDDING_SIMILARITY` |
| Similarity needed, words | 0.14 | `SE_WORD_SIMILARITY` |
| Time window | 48 hours | `SE_CLUSTER_WINDOW_HOURS` |
| Likeness needed before asking if two groups are one event | 0.15 | none, set in `same_event.py` |
| Most pairs asked about in a run | 12 | none, set in `same_event.py` |
| Most leftover reports asked about in a run | 12 | none, set in `same_event.py` |
| Times a yes must be repeated | 3 in all | none, set in `same_event.py` |

**Both similarity settings are provisional.** They come from one unusual day just after the 2026 midterms, and they were chosen on the same day they were tested on. They need a normal news week (roadmap L6).

## How it was tested

232 real articles from one day were hand-labeled, with 78 hand-checked pairs. A wrong group is one that joins separate events.

| Method | Wrong groups that would be written | Clean groups from 2+ outlets |
| --- | --- | --- |
| Before: words, chains, 0.15 | 4 | 9 |
| Words, average, 0.14 (the fallback) | 2 | 13 |
| Embeddings with names, average, 0.60 | 0 | 16 |

## Second check, 14 December 2026

508 articles from one fetch of the 25 outlets then listed, covering 36 hours. Axios has since been removed, and without it the same articles give 52 stories from two or more outlets instead of 54. **An AI agent judged every group and looked for missed matches. No person has checked them.** It was also an unusual day: the G20 summit in Florida filled the news. No setting was changed.

| Method | Stories from 2+ outlets | Join separate events | Events split | Split events with no story from 2+ outlets |
| --- | --- | --- | --- | --- |
| Embeddings, 0.50 | 63 | 10 | 16 | 7 |
| Embeddings, 0.55 | 59 | 4 | 18 | 8 |
| **Embeddings, 0.60 (now)** | 54 | 3 | 19 | 8 |
| Embeddings, 0.65 | 51 | 2 | 25 | 11 |
| Embeddings, 0.70 | 46 | 2 | 31 | 17 |
| Words, 0.14 (the fallback) | 56 | 9 | 29 | 14 |

- **0.60 held up.** Lower joins more separate events, and higher loses more real stories.
- **Wrong merges still reach the main list.** All 3 were about the G20, and none of the 43 other stories had one. One paired two NPR news briefs with an unrelated item. Another looked as if all three sides had covered it, because of one stray video. Raising the setting to 0.70 removes only the first.
- **The shared-name rule is stricter than it sounds.** One article that shares no rare name with part of another group keeps the two groups apart, however alike the rest are. This split the day's biggest story, on Vladimir Putin's G20 speech, in two.
- **More outlets didn't make it worse.** On the articles the old 11-outlet list also had, the 25-outlet run made 1 false pair against 2, and found 90 true ones against 84. Pairs that were only loosely related rose from 19 to 30.
- **Records are still untested.** Only two were in the window, and no outlet covered either.

## Testing the second step, 22 December 2026

The step was run on the recorded groups of both editions published so far, 22 December and 13 November 2026, with real answers from Claude Haiku 5.5 at low effort. The table was made before the rule about news from one occasion, described below it. **An AI agent judged each pair before seeing the answers. No person has checked them.** Its bar was the one above: one headline must be true of every report in both groups.

These are all the pairs that were asked about. "Joined" counts full runs of the finished step.

| Pair | Likeness | One event? | Joined |
| --- | --- | --- | --- |
| Eisenkot meets Trump / Eisenkot's gifts to Trump | 0.354 | Yes | 5 of 5 |
| Ukraine's own ballistic missile / bridge attacks before a ceasefire | 0.280 | No | 0 of 5 |
| China's warning over the chip bill / the EU's objection to it | 0.277 | No | 0 of 5 |
| Congress passes the chip bill / the EU's objection | 0.252 | No | 0 of 5 |
| Congress passes the chip bill / Jensen Huang back as Nvidia CEO | 0.250 | No | 0 of 5 |
| Congress passes the chip bill / China's warning | 0.231 | No | 0 of 5 |
| Washington shooting, second and third stories | 0.390 | Yes | 2 of 2 |
| Trump: no Iran deal needed / Trump tells Vance to focus on corruption | 0.352 | Yes, one post | 2 of 2 |
| Huang resigns / Congress seeks his testimony | 0.333 | No | 0 of 2 |
| Washington shooting, first and third stories | 0.285 | Yes | 2 of 2 |
| Washington shooting, first and second stories | 0.193 | Yes | 2 of 2 |
| Senate race in Mississippi / governor's race in Kansas | 0.157 | No | 0 of 2 |

- **One answer isn't enough.** With earlier wordings of the question, single answers joined China's warning and the EU's objection in 7 of 60 tries. The wording used for this table got it right all 13 times, but that's a small number, so a yes is still asked for three times.
- **News from one occasion needed its own rule.** An independent review found that two unrelated stories from one interview or hearing, such as a truce offer and food prices from one call-in show, were joined in 19 of 54 tries. The question now rules that out. On 8 new pairs of that kind, run 5 times each, wrong joins fell from 27 of 40 to 0 of 40.
- **That rule costs some real matches.** On 6 new pairs that are one event, joins fell from 29 of 30 to 17 of 30. The two it lost were a leaders' meeting with the deal they announced there, and the two sides of a prisoner swap. A missed join is the safer mistake. The reviewer also saw the "no Iran deal" pair in the table above stop joining.
- **A third day, with the final question.** On the 41 stories from the afternoon of 22 December (Pacific time), run 4 times, it joined the Eisenkot stories 4 times and two halves of the CDC's measles plan twice. It joined nothing else. The likeness of the pairs asked about ran from 0.19 to 0.42.
- **How a pair is asked matters.** One earlier wording joined the Eisenkot stories when they were in a list of pairs, and almost always refused when they were asked about alone. That's why the question now says that a part of an event belongs to it.
- **Other pairs.** 42 more pairs from the same days, mostly single articles, were judged the same way, and the same wording was asked about them once. It said yes to the 2 that were clearly one event, to 2 of the 6 that could go either way, and to none of the 34 that were different.
- **0.15 is provisional.** The split events scored 0.19 or more, and no candidate pair between 0.08 and 0.19 looked like one event from its headlines. That's only two days and three split events. Meaning (the embeddings) was a worse guide here: it rated the separate chip stories as more alike than the two Eisenkot ones.
- **Cost:** usually one to three short calls a run, about $0.001 to $0.003. The tokens are counted in the edition's `usage`.

To repeat the grouping checks on another day, see [development](development.md#checking-how-stories-are-grouped).

## Known weaknesses

- It finds about as many of the true same-event pairs as the old method. Its gain is fewer wrong merges, so it won't raise the number of stories all three sides covered.
- A story whose articles share no rare name stays split, unless the second step joins it. On a day when one name is everywhere, that name stops helping.
- An article left on its own is only looked at for a story that lacks its side, and only if their words are alike. One from a side the story already has stays out, so a story can show fewer outlets than ran it.
- If the first run of the day wrongly joins two events, the second run keeps them joined. To undo it, find the pair under `editorial.grouping.joins` in that day's file in `archive/`, set its `same_event` and `joined` to `false`, and run the edition again. Then log it as a [correction](../corrections.yaml).
- No government record was in that test day's window alongside news coverage, so how often records join news stories under this method is untested. Check this first in the L6 week: a record that doesn't join loses the story its record score.
- The same articles should give the same groups, but tiny number differences between machines could flip a pair right at the threshold. The edition file is the record of what actually happened.

## Checking the result

Every edition file in [`archive/`](../archive/) records exactly which articles were grouped into each story, so anyone can audit the grouping for any day.
