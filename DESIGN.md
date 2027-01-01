# The Standard Edition design guide

The brand and design rules for The Standard Edition. Read this before changing anything a reader sees: the site, feeds, social previews, docs or any new surface.

If a choice isn't covered here, take the plainer option. If a rule needs to change, change it here first, in the same pull request.

**Status:** version 2, 2026-12-29, which replaced the logo and masthead. Steps 1 to 7 of [Moving the site over](#14-moving-the-site-over) are built, along with the favicon and social preview.

The approved visual reference is the [plate mock-up](https://claude.ai/artifact/DDonjzZ9gJZzhcSEtKmoY3) (private to the owner). Where this file and the mock-up differ, this file wins.

**Related files:**

- [`editorial/style_guide.md`](editorial/style_guide.md) sets how stories are written. This file sets how the site's own words and visuals work.
- [`docs/roadmap.md`](docs/roadmap.md) lists what's planned, and [`docs/planning.md`](docs/planning.md) has each item by its ID (L11, T7, I1).
- [`GLOSSARY.md`](GLOSSARY.md) defines project terms.

---

## 1. Brand foundation

### What it is

The Standard Edition is a free, twice-a-day news edition that shows what happened, who covered it and who didn't.

### The thesis

Gather enough reporting from across the political spectrum, and what the sources have in common points toward what's true. Put public records beside the reporting, show the gaps, and let the reader do the rest.

Agreement only counts when sources are independent, and every outlet can miss the same thing. The site says so plainly (roadmap T7).

### Positioning

| | |
| --- | --- |
| **For** | People who want to stay informed without being worked up or steered |
| **Instead of** | Endless feeds, a single trusted outlet, or giving up on the news |
| **Category** | A public daily edition, not a news app and not an aggregator feed |
| **What only we do** | Every ranking rule and source label is public, and readers can change the rules |
| **What readers get** | A short, calm read, a clear view of who said what, and their own conclusion |

**We say no to:** ads, accounts, tracking, engagement metrics, infinite scroll, breaking-news alerts, sports for now, and telling readers what to think.

### Principles

1. **Show, don't rule.** The site shows evidence. It doesn't decide for the reader. This is why we never highlight or mark words in outlets' text.
2. **The gap is the signal.** Who didn't cover a story is the most distinctive thing on the page, and it gets the only stripes.
3. **Calm is a feature.** Nothing flashes, moves by itself or competes for attention. The edition has an end.
4. **Plain at the top, open everywhere else.** The masthead states the name and gets out of the way. The site earns trust by showing its work, not by dressing as an old newspaper.
5. **Nothing hidden.** Any claim the site makes links to its proof.
6. **Built for every reader.** Each decision has to survive other languages, slow connections, screen readers and blocked domains.

---

## 2. Messaging and voice

### Message levels

| Level | Use | Words |
| --- | --- | --- |
| One line | Social bios, search results | The day's news, twice a day. Who covered it, who didn't, and every rule in public. |
| Short | About page opening, link previews | The Standard Edition reads outlets across the political spectrum and public records, then publishes one plain edition a day. It's free, with no ads, accounts or tracking. The rules are public, and you can change them. |
| Long | About page | The thesis, how a story gets chosen, who runs it, and the FAQ |

**Tagline:** "100% transparent. 100% free. Always." This ends every page, in the footer, and sits under the About opening. It's the brand's main line, and it's a promise we have to keep: the rules, the sources and the code all stay public, and nothing goes behind a paywall.

### Voice

| We are | Which means | We aren't |
| --- | --- | --- |
| **Plain** | Everyday words and short sentences | Dumbed down or chatty |
| **Calm** | Facts without urgency | Dull or detached |
| **Open** | We show our work and admit limits | Defensive or self-congratulating |
| **Respectful** | We trust readers to decide | Preachy or instructive |

**Tone shifts by context.** Stories follow the editorial style guide. Interface text is friendly and direct. Errors state what happened and what to do next. The About page can be warmer and more personal than anywhere else.

### Sentences that sound right

- Among the outlets we read, no left outlet ran this.
- We couldn't read right outlets today, so we can't say whether they covered this.
- Nothing matches your settings. Try needing less agreement, or turn on more categories.

### Rules for what we claim

- **Coverage gaps are facts about our list.** Say "among the outlets we read." Never say "ignored," "buried," "skipped" or "refused," which all imply a motive.
- **Don't claim to have the truth.** "Get closer to the truth" is fine for the mission. "Here's the truth" or "unbiased" isn't, and neither is "fact-checked" for a whole story.
- **Don't say "nonprofit" or "not a company"** until the legal form is settled and shown on the About page. The `.org` address doesn't prove it.
- **Be upfront about AI.** Say a model writes the summaries wherever a reader would want to know (decision D7).
- **Keep our own language.** Don't use "Keep thinking," which is Anthropic's line. Avoid "You decide" and "Fair and balanced," which belong to Fox News. Don't riff on "All the News That's Fit to Print."

### Names

- **The name:** The Standard Edition. Use "the Standard Edition" mid-sentence, with a lowercase "the."
- **The address:** standardedition.org, always lowercase.
- **Sections:** Today, All stories, Outlets, Research, How it works, Your feed, About us.
- **Terms:** use "outlets," "stories," "edition" and "government record," as defined in the glossary. Use sentence case everywhere except category names, which are title case: Health & Science.

---

## 3. Logo

### The mark

The logo is a plate: the name on two lines, one rule and the address, inside a square border. There's no symbol. The name is the identity.

```
┌─────────────────────┐
│ Standard            │
│ Edition             │
│ ─────────────────── │
│ standardedition.org │
└─────────────────────┘
```

- **Name:** Archivo ExtraBold, tracking −0.025em, line height 0.93.
- **Border and rule:** one weight, about 4% of the name's size and never under 2px.
- **Padding:** just under half the name's size on each side.
- **Address:** Source Sans 3 Regular, about a third of the name's size and never under 14px.

The logo leaves out "The" so it matches the address. In sentences, page titles and feeds, the name is still The Standard Edition.

### Versions

| Version | Use |
| --- | --- |
| **Full plate** (name, rule and address) | Desktop masthead, social images |
| **Name plate** (name only, no rule) | Phone masthead, permanent pages, narrow spaces |
| **SE square** | Tab icon, app icon, social avatar |

### Rules

- **Clear space:** at least the height of the capital S on every side, or 12px on a phone.
- **Minimum size:** the full plate is 200px wide and the name plate 120px. Below that, use the SE square.
- **Colors:** `--ink` on `--desk`, or reversed. One color only, with no tint inside the plate.
- **The SE square:** white letters on ink. On a dark browser it reverses. The letters fill more of the square at 32px and below, so they stay readable.
- **Align it left.** It starts on the same edge as the text below it, never centered over a page.
- **The logo stays in Latin letters in every language.** Translate the tagline or date around it, never the logo.

**Don't:** set the name in capitals, round the corners, stretch it, add effects, put anything else inside the border, use Archivo for anything else, or put the logo on a photograph.

---

## 4. Color

The palette is ink on white, plus blue, gray and red for the three sides and amber for gaps. There's no brand accent: the logo, type and scale carry the identity. Everything except the coverage scale stays ink on white.

### Tokens

Keep the existing names from `web/style.css` where they still apply, so the change stays small. `--control` is new. `--accent`, `--on-accent`, `--well`, `--mast`, `--shadow` and `--inset` are retired: links and buttons use `--ink` and `--desk`, the masthead uses the page colors, and nothing has a shadow. Replace each use of a retired token before removing it.

| Token | Role | Light | Dark |
| --- | --- | --- | --- |
| `--desk` | Page background | `#ffffff` | `#212226` |
| `--sheet` | Tinted bands and panels | `#f3f3f0` | `#2b2c31` |
| `--ink` | Text, ticks, buttons, rules | `#17181c` | `#ecebe6` |
| `--muted` | Secondary text | `#4c4d53` | `#b0afa9` |
| `--line` | Dividers (decorative only) | `#dedcd6` | `#44454b` |
| `--control` | Borders of inputs and buttons | `#8a8b91` | `#7d7e84` |
| `--gap` | Coverage gap stripes | `#b57a00` | `#e9b23a` |
| `--left` | Left outlets on the scale | `#2a5db0` | `#7ea6ec` |
| `--center` | Center outlets on the scale | `#6f7076` | `#a2a3a9` |
| `--right` | Right outlets on the scale | `#c0392b` | `#f0897a` |
| `--c-record` | Government record chart segment | `#2f6b57` | `#8fcdb4` |
| `--up` | Market value rose | `#2f6b57` | `#8fcdb4` |
| `--down` | Market value fell | `#a13a2c` | `#e8a092` |

### Measured contrast

| Pair | Light | Dark |
| --- | --- | --- |
| Ink on desk | 17.7:1 | 13.3:1 |
| Ink on sheet | 16.0:1 | 11.7:1 |
| Muted on desk | 8.4:1 | 7.2:1 |
| Muted on sheet | 7.6:1 | 6.3:1 |
| Gap on desk | 3.7:1 | 8.2:1 |
| Gap on sheet | 3.3:1 | 7.2:1 |
| Left on desk | 6.4:1 | 6.5:1 |
| Left on sheet | 5.7:1 | 5.7:1 |
| Center on desk | 4.9:1 | 6.3:1 |
| Center on sheet | 4.4:1 | 5.5:1 |
| Right on desk | 5.4:1 | 6.5:1 |
| Right on sheet | 4.9:1 | 5.7:1 |
| Control on desk | 3.4:1 | 3.9:1 |
| Control on sheet | 3.1:1 | 3.4:1 |

`--gap` and `--control` are for shapes and borders, never text. `--line` is too faint to be a control's only outline.

### Use

- **About 95% ink and white.** `--sheet` appears for one band per page, or to group a settings panel.
- **Amber means one thing:** a side of the spectrum didn't run the story. Never use it for warnings, links, hover states or decoration.
- **Links are ink with an underline.** Hover makes the underline darker, not a new color.
- **Side colors mean one thing:** which side of the spectrum an outlet is on. Use them only on the scale, the outlet bars and the outlet columns, never for text or decoration. The label always appears with the color.
- **The colors follow the US convention.** In Canada, red is the Liberals and blue the Conservatives, so review them before a second country's edition (I4).
- **Flag colors** appear only inside the location control.

### Score chart

Four segments, told apart by lightness and fill as well as hue. Each one measures at least 3:1 against the page.

| Segment | Light | Dark |
| --- | --- | --- |
| Breadth | `--ink` | `--ink` |
| Government record | `--c-record` | `--c-record` |
| Coverage | `#8a8b91` | `#7d7e84` |
| Diversity | Empty, with a 1px `--control` outline | Same |

---

## 5. Typography

### Families

| Family | Role |
| --- | --- |
| **Archivo ExtraBold** | The logo and the SE square, nothing else |
| **Literata** | Headlines, opening sentences, story text |
| **Source Sans 3** | Navigation, labels, notes, controls, tables |
| **System mono** (`ui-monospace`) | Code and feed addresses only |

Both reading families cover Latin, Cyrillic, Greek and Vietnamese. Retire Schibsted Grotesk, Source Serif 4 and Geist Mono from the page.

### Scale

| Style | Family | Size | Weight | Line height | Tracking |
| --- | --- | --- | --- | --- | --- |
| Logo, desktop | Archivo | 42px | 800 | 0.93 | −0.025em |
| Logo, phone and permanent pages | Archivo | 27px | 800 | 0.93 | −0.025em |
| Opening sentence | Literata | `clamp(28px, 3.3vw, 44px)` | 400 | 1.22 | −0.015em |
| Lead headline | Literata | `clamp(28px, 3vw, 40px)` | 500 | 1.16 | −0.012em |
| Page title | Literata | `clamp(30px, 3.4vw, 44px)` | 500 | 1.18 | −0.012em |
| Section heading | Literata | 28px | 500 | 1.25 | −0.01em |
| Column heading | Literata | 21px | 500 | 1.3 | 0 |
| Story headline | Literata | 19 to 20px | 500 | 1.3 | 0 |
| Story text, lead | Literata | 19px | 400 | 1.6 | 0 |
| Story text, phone | Literata | 17px | 400 | 1.55 | 0 |
| Interface | Source Sans 3 | 16px | 400, 600 | 1.5 | 0 |
| Notes, labels | Source Sans 3 | 15px | 400 | 1.5 | 0 |
| Notices | Source Sans 3 | 14px | 400 | 1.5 | 0 |

### Rules

- **Nothing below 14px.**
- **Keep reading text under 34em wide.** That's about 70 characters.
- **Use sentence case.** The one exception is category names, like Economy & Business. No all-caps labels and no spaced-out letters.
- **Literata weights are 400 and 500 only.** Heavy headlines read as shouting.
- **No italics for emphasis.** Use them only for titles of works.
- **Left-align everything,** including the logo, the navigation, the tagline and the About opening. Fill the width with columns, not with centered paragraphs.
- **Numbers stay with their words.** Don't turn counts into large stat graphics.

### Other scripts

Keep the same roles, and load a script's font only when that language is chosen.

| Script | Serif role | Sans role |
| --- | --- | --- |
| Latin, Cyrillic, Greek, Vietnamese | Literata | Source Sans 3 |
| Arabic | Noto Naskh Arabic | Noto Sans Arabic |
| Hebrew | Noto Serif Hebrew | Noto Sans Hebrew |
| Devanagari | Noto Serif Devanagari | Noto Sans Devanagari |
| Chinese | Noto Serif SC | Noto Sans SC |

CJK fonts are large, so test them on slow connections. Native system fonts are an acceptable fallback, and the page must be readable before any web font arrives (`font-display: swap`).

---

## 6. Layout

### Grid

| | |
| --- | --- |
| Page width | 1180px maximum, centered |
| Side margin | 32px on desktop, 16px on phone |
| Main columns | The lead story runs across the page. Also today sits under it in two equal columns, with a 48px gap |
| Base spacing | Multiples of 4px: 8, 12, 16, 24, 32, 48, 64 |

Below 880px, everything falls into one column, with the lead story first. The DOM order must match the visual order at all sizes.

### Today page

```
 Sample notice (only on sample editions)
 ──────────────────────────────────────────────
 ┌───────────────┐ Wednesday, November 4   [US] [English]
 │ Standard      │
 │ Edition       │
 │ ───────────── │
 │ address       │ Today  All stories  Outlets  ...  About
 └───────────────┘ ────────────────────────────

 ◎      Lead headline                 + Branch  6
 World  ▮▮ ▮▮ ▮▮▮                       Its top story
        Left: 2  Center: 2  Right: 3  + Branch  4
        Summary                         Its top story
 ──────────────────────────────────────────────
 Also today
 ◎      Story                ◎      Story
 World  ▮ ▮▮ ▮               World  ▨ ▮ ▮
        Summary                     Summary

 ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
 ░ Only one side covered                      ░
 ░ Story              Story                   ░
 ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░

 (See all 17 stories)
 ──────────────────────────────────────────────
 Market closes, your settings, coverage health
 ──────────────────────────────────────────────
 100% transparent. 100% free. Always.
```

**The order of importance:** logo, lead headline, coverage scale, everything else.

When a big subject leads with its own summary, its branches sit in a column beside the text from 1040px, and under it below that. Any other lead has the row to itself.

### Other pages

Every tab keeps the same masthead, then a page title with a short introduction, then its content. Reading text stays in one column up to 44em wide. Lists, tools, tables and charts may use the full 1180px. Past editions, dated days and permanent story pages carry the same eight links, so a reader who lands on one can get anywhere.

### Room without emptiness

A page can be too busy and too empty at once. These rules keep both down:

- **Say a thing once.** A note true of every row goes above the list, not in each row. A row speaks up only when it differs.
- **Show the answer, close the detail.** Long lists sit in a closed section whose label gives the count and what's inside, like "5 not checked yet, 2 only its side covered."
- **Fill the row or shorten it.** Don't leave half the page blank beside a long column. Put related parts side by side, and balance the columns.
- **A list is for finding, a page is for reading.** In a list, a story is a headline, one sentence and its scale. The rest is on the story's own page.

### No cards by default

Separate stories with space and a hairline. Don't wrap each one in a box. Use `--sheet` only when things truly form a group, like the one-sided band or a settings panel.

---

## 7. Components

All new components use these tokens. Radius is 0, apart from pill controls at full radius, so anything rounded reads as something to press.

### Masthead

The plate sits top left. Beside it is the date, with when the edition was last updated beneath it. "Choose a day" and the light or dark switch sit top right, with the location and language controls when they're built. The navigation runs beside the plate, and its rule lines up with the plate's bottom edge. Below 1081px the navigation takes its own row. On a phone the name plate shares a row with the buttons, then come the date and the navigation. It doesn't stick to the top of the screen, so the page stays open while reading.

**Last updated** is when the stories last changed. The main page gives it in the reader's own time zone and names the zone, and adds the date when it isn't the edition's. Pages without scripts give Eastern time. If no time was recorded, show nothing.

**Choose a day** opens a calendar over the page, under its button, so the news doesn't move. It shows one month, with arrows either side of a month menu, and only goes to months with an edition. A day with an edition is a bold number in a round, lightly shaded link, 44px across (about 36px on a 320px phone, where seven don't fit); the edition being read is `--ink` with a `--desk` number. Other days are plain `--muted` numbers. Escape, a click elsewhere or tabbing out closes it. Past editions uses the same month grid, three across on a desktop, in calendar order. A year menu shows one year at a time, starting with the newest; with one year there's no menu, and without scripts every year is listed. Dated pages link to the previous and next edition by date, above and below the stories.

### Navigation

- Plain text over one 2px `--ink` rule, the same weight as the plate's border. The current tab is 600 weight.
- On a phone, the tabs wrap onto two rows from the left, with no hamburger menu. Every section should be seen without swiping.
- Tap area at least 44px tall.

### Location and language controls (planned)

- **Location:** flag and country code, like "US." Opens a list of editions.
- **Language:** the language's name in itself (English, Español, العربية). Never a flag.
- They're separate settings. Both are pills with a `--control` border, 44px tall. They merge into one pill on a phone ("US, EN"), which opens both lists.
- List only what exists, and mark anything else as planned. Flags are drawn as small SVGs, because Windows doesn't show flag emoji.
- Both live in the browser and the feed address, like every other setting. Never detect location from a reader's IP address.

### Opening sentence

Today has none: it leads with the stories, and each story shows its own coverage. Its heading, "Today's stories," is there only for screen readers. A sentence appears in its place when there are no stories to show, saying why and what to do next. About still opens with a sentence.

### Lead story

Headline, coverage scale with counts, "Backed by a government record" when one does, where the summary came from, the summary, "What's next" when there is one, then a link to the outlets and their headlines. Its [category symbol](#category-symbol) sits to the left. On a phone it's beside the headline, like a story row's, and everything else takes the full width.

The headlines appear plain and unmarked. No highlighting, underlining or scoring of outlets' words, here or anywhere.

### Story row

Category symbol on the left. Beside it: headline, compact scale, a note if needed ("Backed by a government record," or why a side is unknown or separate), the summary and "What's next." The summary is the story's checked sentences joined in order, with no label, so every top story reads as a short account. The lead says that its summary is AI-generated, which covers the page. If the lead's words came another way, a line above the list says it instead. A row gives its own source line only when its words came another way, like an outlet's own headline. "Continuing story" and earlier days are on the story's page.

### More on a subject

When a story holds the place of a big subject (see [ranking](docs/ranking.md#one-place-for-each-big-subject)), a closed list sits under it: "31 more stories on Cuba." Opened, each row is a headline and its own counts ("Left 1, center 3, right 3"). The story's scale shows the whole subject, labelled "Coverage of this story and 31 more on Cuba," so the two counts agree. When the subject has its own headline and summary, the label is "Coverage of all 32 stories on Cuba." It's always closed at first, because its job is to keep one event from filling the page.

When the subject has its own summary, it takes the story's place: headline, the labelled scale, the summary, then one closed row per branch. A row has the branch's name, how many stories it has and its top story's headline. It has no scale of its own: the one above counts the whole subject, and each story inside gives its counts in words. The headline isn't a link, because the subject has no page of its own. A branch adds a line only when a side is missing, and says it of the group: "No right outlet we read is in this group."

### Category symbol

One line drawing per category, beside each story on Today, in the one-sided band and on Blind spots. It says what kind of story it is. The scale alone shows coverage.

| Category | Symbol |
| --- | --- |
| **Politics & Government** | Capitol dome |
| **States & Cities** | Stepped tower between a tree and a house |
| **Economy & Business** | Briefcase |
| **World** | Globe |
| **Health & Science** | Flask |
| **Technology** | Chip |
| **Culture** | Palette |

- **Drawn in `--ink` only,** as 2px outlines on a 48-unit grid. It sits straight on the page, with no ground, box or tint.
- **88px on the lead story,** 72px beside a row and 56px in the one-sided band and on a phone.
- **Alone on Today and Blind spots.** The name is one tap away on the story's page, and How it works lists them all.
- **With the category's name** under it in How it works, in 14px `--muted` text. Everywhere, the drawing is hidden from screen readers and the name isn't.
- **On a story page** it's 28px and sits beside the category name above the headline, both centered on one line.
- **No empty edges.** The empty units at the sides of the grid are cut off. A drawing above or beside a line of its own text starts where the text does. Beside a headline it's centered in its column, and where the two share a row it's centered on the headline's height too.
- **One per category, never per story.** A symbol picked for a story would frame it.
- **Nothing that looks like data.** Avoid shapes that read as a chart, such as plain blocks of different heights.

### Coverage scale

The scale is the brand's signature, and appears on every story. It has three equal segments in fixed order: left, center, right.

| State | Look | Meaning |
| --- | --- | --- |
| **Covered** | One solid tick per outlet, in `--left`, `--center` or `--right` | That many outlets ran it |
| **Gap** | Diagonal `--gap` stripes, 3px on and 3px off, at 135° | We read that side, and nothing ran |
| **Unread** | Empty, with a 1px dashed `--control` outline | That side's feeds failed or it ran something similar, so we don't know. Also a side that ran it in a separate report |

| Size | Height | Labels |
| --- | --- | --- |
| Lead | 10px | Count below each segment ("Left: 2") |
| Compact | 8px | Count below each segment, plus a note when a side is missing and the page doesn't already say so |

**Rules:**

- Segments are always equal width, whatever the outlet count.
- A label never breaks across lines. Where space is tight, give the scale more width.
- Ticks fill their segment, with a 2px gap between them.
- Every scale has its labels. Lists carry no key: the story's page has a short one, and How it works explains it in full. When the reader has turned off a rated outlet, a line above the list says stripes mean no coverage "in the outlets you kept," because a side can then look empty by their choice.
- A plain gap needs no sentence on Today, in All stories or on Blind spots: the stripes and the "0" say it.
- A gap must never rely on color alone. The stripes are the pattern, and the count under them ("Right: 0") or the note says it in words.
- The whole scale has one screen-reader label, like "Left 2, center 2, right 3."
- A side that ran the news in a report outside the story is never shown as a gap either. Its count reads "separate", and a note names the outlets, on Today and in All stories.
- An unread side is never shown as a gap. Don't claim silence when we simply couldn't look. Its count reads "unknown", and a note says why, on Today and in All stories. If the whole edition has no record of its feeds, a line above All stories says so once.
- The order stays left, center, right in every language, including right-to-left ones.

### One-sided band

A full-width `--sheet` band after the main stories, with a heading and columns of stories. The symbol and headline share a row, and the scale runs the card's full width below them, so its labels fit. Cards side by side share their rows, so their scales line up. There are three to a row on a desktop, and four stories sit as two pairs, so none is left alone. The heading says what the stories have in common, so a story adds words only when a side is unknown, or the reader has turned off a rated outlet. A big subject that already has its place on the page isn't repeated here; one line says how many of its stories were left out, with a link to All stories. It ends with a link to past days.

### Blind spots page

Opened from the one-sided band and the footer, at `#blind-spots`. It isn't a tab, because a ninth one would wrap onto a third row on a phone. The sides are plain links with counts (`#blind-spots?side=left`), so each has its own address and Back works. Below them, each day is a row: the date on the left, its stories on the right in the band's layout. The introduction says these are stories only one side ran, so a story doesn't repeat it: its scale shows which side. A day with none says so, and a day we can't judge says why instead of showing a gap.

### Closing

The stories end with one pill, "See all 44 stories," right after the one-sided band. Below it, after a hairline, the day's small print sits together: market closes, what the reader's settings show and hide, and coverage health. Then comes the footer. This is the anti-infinite-scroll moment, and it should feel finished.

### Footer

On every page, after a 1px `--ink` rule: the tagline in the opening-sentence style, then the site links and the license. The name of who runs the project stays on the About page.

### Story page

Every headline opens its own page at `#story-N`: the scale with its key, the bullets, what's next, how it was scored, a link to report a mistake, then every outlet in a column for its side, followed by "Related stories": others in the edition about the same thing. A shared category isn't a relation, so a story with none shows "More in World" (or its own category) instead. Both are set small enough that they don't compete with the section heading. When two or more sides have summaries, each column opens with what that side reported, and the page says who ran the story first and which outlets repeated another's report. These summaries state facts only. Never describe an outlet's tone, framing or motive, for the same reason we don't highlight words. Links keep working for 30 days, because a story that has left the edition is read from the research file.

### Buttons and links

| Type | Look | Use |
| --- | --- | --- |
| Primary | `--ink` background, `--desk` text, pill, 44px tall | The one main action on a screen, like "Look up" |
| Secondary | `--control` border, pill, 44px tall | Everything else, like "Copy" |
| Link | Underlined text | Going somewhere. The one exception is the link that ends Today, which is a pill |

Button labels say what happens ("Copy link," then "Copied"). Links never end in an arrow.

### Forms and settings

Labels sit above fields, always visible, and placeholder text is only an example. Inputs have a `--control` border and a 2px `--ink` focus outline. Sliders show their value in words beside them. Settings save at once, so there's no Save button.

### Tables

Hairline rows, no vertical rules, left-aligned text and right-aligned numbers. Wide tables scroll inside their own box on a phone.

### Charts

Flat segments with direct labels where possible. Follow the score chart colors above. The threshold is one thin `--ink` line. Every chart has a text version.

### Market closes

A still row of the latest closes on Today, after the stories, in Source Sans 3 at 15px. It wraps on narrow screens and never scrolls or moves. FRED posts each series on its own schedule, so the heading gives the newest date and any value that lags shows its own. It's the latest close, not a live price, and that's on purpose: FRED is free and its values suit an edition published at fixed times. The values are a list under a heading. Each one links to its source with a 44px target, and "up," "down" or "unchanged" is written out, so color is never the only sign. The S&P 500, Nasdaq and Dow are a link to FRED's chart with no numbers, because their owners don't allow the values to be republished. The notice FRED's terms require sits under that and is hidden with them.

### Notices

- **Sample edition:** a thin `--sheet` bar at the very top, in 14px text. Required on all invented content.
- **Failed feeds or corrections:** a plain note at the top of Today, stating what happened and linking to the details.
- **An old edition:** the same note, starting with "This edition is out of date." in bold, with a 3px `--ink` rule on its left. When a run fails, the last good edition stays up, and this note is the first thing readers see. It isn't amber: amber only marks a side that didn't run a story.
- **A saved copy:** when the page opens without a connection, a bar like the sample one sits at the very top of every tab, in ink. It starts with "This is a saved copy." in bold, says we couldn't reach the site and there may be a newer edition, and offers "Try again." It replaces the out-of-date note, because a saved copy can't know whether a newer edition is out.

### Empty and error states

Say what happened and what to do next, with no apology, illustration or joke.

---

## 8. Imagery and icons

**No photos in the edition.** RSS gives us no rights to them, and a photo chosen by us would frame the story. Each story has a [category symbol](#category-symbol) instead, which is the same for every story in its category.

If an image is ever needed outside the edition, like a social preview, use the logo on `--desk` or `--ink` with one line of text. No stock photos, AI images, illustrations of people, or gradients.

**Icons:** prefer words. The category symbols have their own rules. Where an icon is needed, use a simple 1.5px outline at 16 or 20px, and add a text label unless its meaning is universal. No emoji in the interface.

**Icons:** the SE square. `favicon.svg` reverses on a dark browser, and `favicon.png` is there for browsers that can't use it. The app icons come from `app-icon.html`, with letters small enough to stay inside the middle 80%, which Android never crops. **Social preview:** a 1200×630 image with the full plate at the left and the tagline beneath. All live in `web/brand/` with their sources, and need rendering again when the logo changes. The preview is the same every day for now, and a story's link previews with the site's image, because the part of a link after the # never reaches the server.

---

## 9. Motion

The page holds still. Motion only responds to what the reader does.

- **Allowed:** opening a section, switching a tab, a "Copied" confirmation, and focus and hover changes. 120 to 200ms, ease-out.
- **Not allowed:** autoplay, loading animations on arrival, parallax, any other loop, or elements fading in as you scroll.
- With `prefers-reduced-motion`, remove all transitions.

---

## 10. Accessibility

Target WCAG 2.2 AA, and treat it as a minimum.

- Text contrast of at least 4.5:1, and 3:1 for meaningful shapes and control borders.
- Every action works by keyboard, with a visible 2px focus outline.
- Tap targets of at least 44×44px.
- Color is never the only signal.
- Use real headings, landmarks, lists, buttons and labels, in logical order.
- The page works at 200% zoom and 320px wide with no sideways page scrolling, except inside tables.
- Dark mode is the reader's choice, and meets the same rules.
- Set `lang` and `dir` on the page, and on any passage in another language.

---

## 11. Languages and regions

Planned in roadmap items I1 to I6. New work should stay ready for them.

- **Keep all interface text in one place,** never hard-coded inside layouts, once I2 starts.
- **Use logical CSS** (`margin-inline-start`, not `margin-left`), so right-to-left layouts mirror automatically.
- **Allow for longer text.** German and Spanish can run 30% longer. Controls must wrap rather than clip.
- **Format dates and numbers by locale,** using the browser's `Intl` tools.
- **In right-to-left languages:** text and layout mirror, but the logo and the scale's left-to-center-right order don't.
- **Language and location stay separate.** Someone in Texas can read the US edition in Spanish.
- **Each country's edition gets its own groups.** Left, center and right aren't universal, and censored countries need a different approach (I6). The scale's three-segment form may hold different labels, so don't hard-code those labels into its design.
- **Stay light.** Censored and low-bandwidth readers matter. Target under 200KB of page weight before fonts, working without web fonts, and core reading without JavaScript where possible.

---

## 12. Page guidance

| Tab | Job | Notes |
| --- | --- | --- |
| **Today** | Read the day, then stop | As specified above |
| **All stories** | Find a story, by topic | An index: headline, one sentence and the scale under topic headings. The rest is on the story's page |
| **Blind spots** (from Today and the footer) | Look back at what one side alone ran | By day, narrowed by side, with the rule and the feed one click away |
| **Outlets** | Compare what each outlet ran | One bar per outlet, all the same length, in a column per side. The count and owner show, and the lists behind them are closed |
| **Research** | Check a claim or record | Search leads the page. The site never says whether a claim is true |
| **How it works** | Prove the method | Plain steps, then the formula, then live numbers. The ten highest scores show and the rest are closed |
| **Your feed** | Own the rules | Settings first, from the left edge like every page. Every change shows its effect |
| **About us** | Explain why, and who | See below |

### About us page (roadmap L11)

1. **Mission:** one short paragraph.
2. **The thesis:** what commonalities across sources can show, and where that falls short.
3. **What we believe:** the principles from the README.
4. **Who runs it:** and that there are no ads or investors.
5. **FAQ:**
   - Is this written by AI?
   - Who pays for it?
   - Are you biased?
   - Why is an outlet labeled the way it is?
   - Why was a story left out?
   - Does this tell me what's true?
   - How do I challenge a decision?
6. **Contact:** corrections and challenges.

Every answer should link to its evidence: code, source list or correction log.

---

## 13. Never do this

- Highlight, mark or grade words in outlets' text.
- Use amber for anything but a coverage gap.
- Treat a side we couldn't read as a side that didn't cover a story.
- Imply motive for a gap.
- Use photos, stock images or AI images in the edition.
- Add ads, pop-ups, sign-up prompts, streaks, notification requests or share counts.
- Rank or style anything by clicks or engagement.
- Add infinite scroll, or anything after the tagline except the footer.
- Use "breaking," urgency colors or countdowns.
- Use blackletter, or anything else that imitates an old newspaper.
- Use flags for languages.
- Add new typefaces or colors without changing this file.
- Use the generated-page habits that make sites look alike: all-caps labels, gradient washes, a card around everything, and arrows after link text.

---

## 14. Moving the site over

Do these in order, in small changes. Nothing here changes the rubric or the data. The tests in `tests/page_smoke.cjs` must keep passing.

1. **Tokens and type:** replace the color values and fonts in `web/style.css`, and update the Google Fonts link in `web/index.html`.
2. **Masthead:** new logo and About in the navigation. Update the site's name to The Standard Edition, along with feed titles and page titles.
3. **Coverage scale:** ticks and stripes as specified, keeping the existing three states and screen-reader labels.
4. **Today page:** the lead and list layout, the one-sided band and the closing.
5. **Other tabs:** apply the type and spacing, then remove the old card styles.
6. **Market closes:** a still row on Today.
7. **About page:** build it once its words are written (L11).
8. **Before launch:** the favicon and the social preview (L10). Both are built.

The location and language controls wait for their roadmap items. Don't ship controls that do nothing.

**Done so far:** steps 1 to 7. In step 2, the name changed on the site, feed titles and citations. The API docs, MCP server and repo keep "Standard Edition" for now. The ranking explanation that sat under the opening moved out of Today, and How it works still covers it.

### Review checklist

Before merging any change a reader can see:

- [ ] It works from 320px to wide desktop, in light and dark.
- [ ] It works by keyboard and with a screen reader.
- [ ] The only colors added are the side colors on a scale and amber for a coverage gap.
- [ ] Words follow section 2, and any claim links to proof.
- [ ] Nothing moves unless the reader caused it.
- [ ] It would still work in another language.

---

## 15. Decision log

| Date | Decision | Why |
| --- | --- | --- |
| 2026-11-05 | Blend of the Nameplate and Open Page directions | The classic masthead earns trust, and the open page keeps it personable |
| 2026-11-05 | Logo: Old English S with open words | Tradition and modern openness in one mark |
| 2026-11-05 | Name: The Standard Edition, with standardedition.org beneath | A publication's name, and the .org stays visible |
| 2026-11-05 | No highlighting of words | The site shows evidence and doesn't judge language for the reader |
| 2026-11-05 | No photos | No rights from RSS, and a chosen photo frames a story |
| 2026-11-05 | Coverage pictures as the site's imagery | The page needs something visual, and a picture drawn from the data can't frame a story |
| 2026-11-05 | Coverage pictures in ink, on one neutral ground | Colored rings beside a colored scale said the same thing twice, and topic tints meant nothing to readers |
| 2026-11-05 | A short summary on every top story | Headlines alone gave readers too little. The format comes from Ground News's Daily Briefing |
| 2026-11-05 | Launch with the font S | It reads well at small sizes, so a hand-drawn S can wait |
| 2026-11-05 | Softer dark mode | The first background was close to black and hard on the eyes |
| 2026-11-05 | Amber only for gaps | Keeps the one loud thing meaningful |
| 2026-11-05 | Blue, gray and red for left, center and right | Replaces black ticks, which didn't say what they showed. US readers already know these colors |
| 2026-11-05 | Tagline in the footer of every page | Replaces a closing line on Today alone |
| 2026-11-05 | Tagline: "100% transparent. 100% free. Always." | Replaces "The rest is up to you." It says plainly what the site promises |
| 2026-11-05 | Keep the scrolling ticker | Replaces the still row. It gives the masthead some life and stays slow |
| 2026-11-05 | No Pause button on the ticker | Keeps the row clean. It still stops on hover or focus, and holds still with reduced motion. Phone readers can't stop it, which needs review in the accessibility audit (L10) |
| 2026-11-05 | Ticker holds still on touch screens | Replaces the open question above. Moving content needs a way to stop it, and a phone has no hover. This keeps the row clean without a Pause button |
| 2026-11-05 | Title case for category names | A name like Health & Science read as unfinished with a lowercase second word |
| 2026-11-05 | Latest closes from FRED, not live prices | Free, and it fits an edition published at fixed times |
| 2026-11-05 | Ledger in the footer, not the top navigation | Readers should be able to find it, but it isn't a daily destination |
| 2026-12-29 | Logo: the plate, in place of the Old English S | The old letter read as a gimmick and borrowed another paper's look. The plate is modern and plain |
| 2026-12-29 | No "The" in the logo | It matches standardedition.org. The name in text stays The Standard Edition |
| 2026-12-29 | Left-aligned masthead and footer | A box centered over a page looks like a sticker. Sharing a row with the navigation also brings the news up the page |
| 2026-12-29 | Today leads with the stories, with no opening sentence | The count and coverage summary repeated what each story already shows. Coverage health moved to the bottom of the page |
| 2026-12-30 | Market closes are a still row on Today | Replaces the scrolling ticker, which had ended up in a closed section nobody found. A still row needs no way to stop it |
| 2026-12-30 | Category symbols in place of the coverage pictures | The circles repeated the scale beside them. A symbol adds something new: what kind of story it is |
| 2026-12-30 | A Culture category, not Other | Stories about actors, films and the arts were filed under States & Cities, Health & Science or Technology. "Other" would tell readers nothing |
| 2026-12-30 | Say a thing once, and close the detail | Every page felt busy and empty at once. All stories ran every summary in full, Outlets listed everything it knew, and the same notes repeated on each row |
| 2026-12-30 | Today's stories end before its small print | Market closes and coverage health sat between the news and the link to the rest of it |
| 2026-12-30 | The same menu on permanent pages | A reader who opened a shared story or a past day could reach only three of the eight sections |
| 2026-12-30 | No public ledger | With no income and a few dollars of costs, it was more than a side project needs. The rules, sources and code are what the tagline promises |

### What we took from the references

| Reference | Kept | Left behind |
| --- | --- | --- |
| The New York Times | Nothing since version 2 | Its blackletter logo and its slogan |
| Standard Oil and U.S. Steel | The name as the whole identity | Their colors and emblems |
| Anthropic | Openness, plain warmth, a large sentence as the opening | Its colors, fonts and "Keep thinking" |
| Bloomberg Vision Pro concept | A clear masthead over organized columns | Photo-led stories |
| Fidabio news section | A strong statement beside a simple story list | Gradient button and repeated boxes |
| Dstudio news section | Serif headlines with rich column rhythm | Highlighted phrases and photos |
| Scott Bair's playbook | Brand as a system: positioning, messaging, identity and rules | Its focus on sales and premium pricing |

## Reader refinements (2026-11-12)

The palette and reading typography remain. These rules supersede conflicting version-1 component guidance above:

- Compact labeled coverage bars remain visible on phones. (Changed 2026-12-30: the lead's coverage picture was replaced by its category symbol, which shows at every size.)
- Market closes are a still row on Today, after the stories, not in the masthead of every page. (Changed 2026-12-30: they were in a closed section under How it works, where readers didn't find them.)
- Coverage health has a compact disclosure at the bottom of Today: recorded collection window, unavailable sources, provisional labels and the limitations of RSS sampling. Say “not found in the feeds we read,” not that an outlet ignored or missed something.
- Reader settings use a single column. Topics, breadth and reading length are primary; ranking weights and individual sources are under Advanced. All categories is explicit, and narrowing retains at least one category. URL recipes keep their existing contract.
- Put summary provenance near the reading text. A list of summaries says it once, above its rows, and a row whose words came another way says so itself. This covers Today, All stories and past days. Statement evidence is an expandable list of original-source quotations. A model-supported statement is not an independently established fact; numeric matching alone must never be described as verification of the claim.
- Past editions and stories have permanent dated URLs and readable HTML without JavaScript. Share links target these pages. Keep navigation, readable line length and the same type families across both reader and archive.
- Fonts are served from this site, with their licenses in `web/brand/fonts/`. No runtime request to a third-party font host is necessary.
