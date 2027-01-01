# Attention

Focus is the resource a company pays an engineer for. An interface spends it: every message read,
every switch to another screen, every search for the button. This design treats that spending as a
budget, counts it, and stops an agent or a tool from spending it on something the person didn't need.

The rules below are for any product in which software, or an agent, talks to a person who is trying
to work. They are held in [`library/attention/v1/attention.json`](../../library/attention/v1/attention.json)
and checked by `kinbase-design attention`.

## The rules

1. **Say nothing unless it is an ask, a reply or news.** Everything else goes on the record.
2. **The level follows from facts.** A sender states what is lost and by when. It never picks a level.
3. **Each kind of thing has one place and one look,** on every surface, every time.
4. **An ask is one live record.** It is shown once, with its buttons, and it collapses into its
   outcome the moment it is answered, wherever that happened.
5. **Every answer is a button.** Text is typed only when nothing but the person's own words will do.

## Levels

| Level | It is this when | Place | Arrives | Mark |
| --- | --- | --- | --- | --- |
| Now | The person has to act, and something named is lost by a named time that is still to come, in the next 24 hours | Needs you | Interrupts | 🔴 filled circle, "Now" |
| Can wait | The person has to act, and waiting loses nothing in that time | Needs you | Listed, no interruption | 🔶 diamond, "Can wait" |
| News | Nobody asked, and it changes what the person does next | Conversation | In batches, held while the person is off | 🟦 square, "News" |
| Reply | It answers a question the person asked | Conversation, where they asked | At once, one time | None |
| Record | Everything else: progress, receipts, handovers, acknowledgements, apologies | The work's own page | Never sent | None |

Three marked levels, because each must call for a different response. Two shades of "you may want
to know" ask for the same response, so they are one level, and a level that asks for no response
at all is silence.

A fact has to say something. A loss, a change or an outcome that is blank, or isn't text, earns no
level and is rejected (`loss`, `changes`, `outcome`).

The mark comes first, before the subject. It carries color, shape and word together, so the level
survives a monochrome screen, a color vision deficiency and a plain-text channel. Order is by level;
inside Now, the earliest loss is first; everywhere else, the oldest is first, so an item never
moves because another one arrived.

A loss that has already happened interrupts nobody. The ask is closed as `expired`, with its outcome,
and a new ask is opened only if something can still be saved. Until then `loss-elapsed` rejects it.

## Places

- **Needs you** is the only place with controls. It holds the asks, and it is the only place
  that may say "Nothing needs you", because that is where a person goes to find out.
- **Conversation** holds replies and news. An ask is never announced or copied there: a sent message
  can't take itself back, so a copy goes on asking after the ask was answered.
- **Record** is the work's own page. A step that belongs to the person looks different from an
  agent's steps, and while it is due it links to an open ask.

One decision has one ask. Every ask carries a `decision`, the id of the thing being decided this time,
and every sender that may ask for it uses the same id: letters, digits and `. _ : / # -`, with no spaces.
Capitals don't make it a different one. Two asks with one decision are rejected
(`one-decision`), whatever their own ids and wording, and only one is delivered: the answered one
stands, then the most urgent, then the oldest.

The checker sees one feed, so on its own it can't promise this across senders. The product that shows
the asks has to: all senders write to one store, the store holds one open ask for each decision, and
the feed that is checked comes from that store. A product that can't show this doesn't meet the contract.

A permission request, a draft waiting to be sent and a question are all asks, whichever part of a
product raised them.

## Answers

| Form | When | Controls |
| --- | --- | --- |
| Choose | The answers are known | One button each, one press |
| Words | Only the person's own words will do, with the reason stated | One field, one button |
| Act | The person has to do something elsewhere | A button that opens it, a button that says it is done |

There are no checkboxes. Decisions that can each hold on their own are separate asks: picking three
of them takes three presses, where checkboxes take four. The other ways an ask tends to appear, and
what each one becomes:

| Found as | Rejected by | Becomes |
| --- | --- | --- |
| A line inside a block of text | `answer-in-text`, `ask-in-prose` | The statement alone, on its own ask |
| A phrase to type, such as "reply yes" | `answer-in-text`, `ask-in-prose` | A button |
| A numbered list to type from | `answer-in-text` | A button for each item |
| Checkboxes with a confirm button | `answer-form` | One ask per decision, or a button per combination |
| Radio buttons with a confirm button | `answer-form` | A button for each choice |
| A text field for a known answer | `answer-form` | A button for each choice |
| A statement here and its button elsewhere | `control-with-statement` | Both, together, in Needs you |
| A button left on an ask that is closed, or on anything that isn't an ask | `control-without-ask` | The outcome, with nothing to press |
| In the conversation, or in both places | `place`, `one-appearance` | Once, in Needs you |
| The same decision from two senders, in different words | `one-decision` | One ask |
| Two buttons that read the same | `answer-label` | Labels that differ by more than spaces or capitals |
| "Yes", "OK", "Confirm" | `answer-label` | The act itself: "Send the invoice" |

## Figures and the controls beside them

Some of what a person checks is a line of figures: how many workers are busy, what has been spent, what
is free. They look at it many times a day and change something there once in a while. The line is drawn
for the looking. The controls meant here are for what the person starts. An answer to something that
software asks keeps its place under Needs you.

1. **A control is never heavier than the figure it changes.** Its outline, its fill and its text are no
   taller and no bolder than the figures on that line. The area that takes the press can be larger than
   what is drawn, so it can still be hit with a finger.
2. **What is rare is quiet.** Asking for more of something, or changing a limit, is done once in a while.
   It waits behind the figure that it changes, or as a plain mark beside it.
3. **Figures come in named groups,** and the name says what is counted: "Workers 5 of 12 busy". A number
   without its noun has to be worked out every time.
4. **Several figures of one kind fold into one,** where adding them up means something: workers add up,
   and how full each machine is does not. The total stays on the line, and one quiet button opens the
   figure for each machine, with the controls there. Three boxes with a plus each are six things to look
   past. A total that lacks a reading says so: "at least 5 busy, 1 not heard from".
5. **What isn't known is said in words,** in gray: "No reading". A question mark in the color of an ask
   reads as an ask. Each kind of thing has one look, as the third rule at the top of this page says: that color belongs to what needs the person.
6. **A dashed outline means an empty place** that something can be put in. It is never the outline of a
   button.

This came from a real line. Each machine had its own pill, with a dashed "+" in a circle that was taller
than the number beside it, and an unknown count was an amber "?". The person who used it read the amber as
something to do, and the buttons as the point of the line. Of three redrawn versions they chose the one
with a single button: "Workers 5 of 12 busy", which opens to each machine.

## Cost

`attention check` counts what a feed put a person through. These are counts, not minutes; nothing
here supports a conversion.

- `read`, `words`: what was put in front of the person.
- `read_for_nothing`: things sent that were record, a copy, a decision asked again, or already out of date.
- `switches`: asks met outside the place where they are answered.
- `searches`: asks shown without their control.
- `hiccups`: presses after the first that one answer took.
- `unknown`: things shown with no record of their place, and asks with none of their text, state or control.
  Without a place, nothing else is counted. Such a feed isn't accepted
  (`unobserved`), because a zero under `searches` would only mean that nobody looked.

A reply counts. So does an apology for an earlier message.

## Commands

```sh
python -m kinbase_design attention contract
python -m kinbase_design attention check --feed examples/attention/feed.json
python -m kinbase_design attention render --feed examples/attention/feed.json --out /tmp/attention
```

A feed (`kinbase-attention/1`) lists items with facts (`ask`, `replies_to` or `changes`) and,
optionally, where each one was `shown`. `check` returns each item's level, place and delivery, the
cost, and findings in the usual shape. `render` draws an accepted feed as a page and as plain text.
It first removes the page, text and report that an earlier run left in `--out`. A rejected feed leaves
only its report, with the marker described below, so an old page never goes on showing an ask as current. The report is put in place
last, so it never speaks for a page that isn't there. Runs into one folder wait for each other, so its
page and report always come from one feed.

A contract has the five levels above and no other, because the facts of an item never put it anywhere else.
One that lacks a level or another part that the checks or the page read, has a level of its own, or holds
something that they can't use, is refused with `contract-shape`; a level with no declared place is refused with
`level-place`. Either way, no feed is checked or drawn under it. How a level arrives is part of what it
means, so each level has its one `delivery` and another is refused. The page writes every color in one
form, `#rrggbb`, whatever form the contract uses.

Two markers, or two button labels, that only an invisible character separates count as the same. This
includes a joiner between emoji: a screen whose font lacks the merged picture draws its parts, as Unicode
says it should, and then nothing tells the two apart.

In the plain text, which has no links, each open ask carries its number in the list when there are
several, and a step names its ask the same way.

A marker, `.attention-render.json`, lists a checksum of each file the run wrote. If one of those names
holds anything else, such as the feed itself, or a page, report or marker that was edited, the command stops
with exit code 2 and changes nothing. One edit can't be told from a run's own marker: another
checksum in the right form, for a file that is no longer there. The marker guards against mistakes, not
against someone who writes one on purpose.
A product can adopt the contract without the renderer: the server that stores asks computes the
level and refuses a malformed one.

## What this rests on

**Evidence** means a study or standard supports it. **Convention** means a safety field does it.
**Judgement** is ours, and open to being wrong.

| Choice | Basis | Source |
| --- | --- | --- |
| A level is defined by the response required | Convention. Flight decks: warning is immediate awareness and response, caution is immediate awareness and later response, advisory is awareness. Medical alarms: immediate, prompt, awareness | [14 CFR 25.1322](https://www.law.cornell.edu/cfr/text/14/25.1322), [IEC 60601-1-8](https://standards.iteh.ai/catalog/standards/iso/eef812e4-f4b4-4e89-a48c-95442495fc3d/iec-60601-1-8-2003) |
| Three marked levels | Convention. Process alarms use three. Up to five to seven colors can be found fast, so the eye would allow more; the limit is how many responses differ | [ISA-18.2 summary](https://www.exida.com/Blog/which-measure-rationalized-or-annunciated-is-more-important), [Healey 1996](https://www.csc2.ncsu.edu/faculty/healey/download/viz.96.pdf) |
| Few items at the top level | Evidence. About 90% of people matched how often they responded to how often an alarm was true. In hospitals 85 to 99% of alarm signals needed nothing, and fatigue followed | [Bliss et al. 1995](https://stars.library.ucf.edu/scopus1990/1980), [Joint Commission alert 50](https://jointcommission.org/sea_issue_50) |
| The 20% review line for Now | Judgement, from the 5 / 15 / 80% split used for process alarms | As above |
| The same mark means the same thing, always | Evidence. Consistent mapping makes detection automatic; a mapping that varies keeps it slow and effortful | [Schneider and Shiffrin 1977](https://app.nova.edu/toolbox/instructionalproducts/edd8124/articles/1977-Schneider_and_Shiffrin.pdf) |
| Fixed places and fixed order | Evidence, from menus. A static menu was faster than one that adapted itself; most people preferred static | [Findlater and McGrenere 2004](https://www.cs.ubc.ca/labs/edapt/papers/findlater2004.pdf), [Mitchell and Shneiderman](https://www.umiacs.umd.edu/node/17115) |
| Color, shape and size carry the level; the word confirms it | Evidence. Color and size guide the eye before reading. Words don't, and people can't reliably rank signal words | [Wolfe and Horowitz 2017](https://pmc.ncbi.nlm.nih.gov/articles/PMC9879335/) |
| Never color alone | Evidence and standard. About 8% of men have a red-green deficiency | [WCAG 1.4.1](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html), [Birch 2012](https://pubmed.ncbi.nlm.nih.gov/22472762) |
| No motion | Evidence. Motion guides attention whether or not it is wanted | Wolfe and Horowitz 2017 |
| Silence for the record | Evidence and convention. A notification distracts even when nobody responds to it. "Every page should be actionable" | [Stothart et al. 2015](https://www.eurekalert.org/news-releases/595284), [Google SRE](https://sre.google/sre-book/monitoring-distributed-systems/) |
| News in batches, not switched off | Evidence. Three batches a day beat a constant stream; no notifications at all raised anxiety | [Fitz et al. 2019](https://scholars.duke.edu/publication/1402953) |
| The statement and its buttons together, live | Judgement. Supported by the convention that an alert is removed when its condition ends | 14 CFR 25.1322 |
| 160 characters, 32 on a button, 24 hours | Judgement | |
| A control is never heavier than the figure it changes, and several figures of one kind fold into one button | Judgement. One person's pick between three drawings of one line | |

A common red and amber fail one of these checks. `#b3261e` and `#8a5a00` have a color difference of
1.5 to a person with deuteranopia, which is the same color. The shipped pair is at least 12.5 apart
under each simulated deficiency, in light and in dark.

### Common claims, tested

- **Holds:** if everything is loud, nothing is. Keep static things static. Be strict about urgency.
  Batch what isn't urgent. A cue left just before an interruption makes work easier to resume
  ([Altmann and Trafton](https://escholarship.org/content/qt18b4r661/qt18b4r661.pdf)).
- **Not what the evidence says:** Hick's law is no reason to offer fewer choices. Read
  correctly it "speaks against, not for" the idea that less is better
  ([Liu et al. 2020](https://researchportal.ip-paris.fr/en/publications/how-relevant-is-hicks-law-for-hci/)).
  The number of buttons here follows from the decision, not from the law.
- **Overstated:** that interruptions make work slower. In one controlled study interrupted people
  finished sooner with no loss of quality, and paid with more stress, frustration and effort
  ([Mark et al. 2008](https://www.interruptions.net/literature/Mark-CHI08.pdf)). The cost is real, and
  a stopwatch misses it.
- **Weak as a measure:** a low rate of dismissed or muted notifications. Silence scores the same as
  relevance. Count the Now marks that truly needed the person, the asks that were missed, and the
  counts under Cost.
- **Sensible, but untested here:** progressive disclosure, stopping cues, per-thread mute controls.

## Limits

- The facts are only as honest as the sender. A named loss can be invented. `now-crowded` asks for a
  review; it can't tell a true loss from a false one.
- The checks read a feed. They don't look at a product's screens, and they can't tell whether a
  statement is clear. `control: true` is the product's word that the answer was beside the statement.
- Two senders that make up different decision ids for one decision pass as two. The checker doesn't
  guess from the wording.
- The buttons on the rendered page are a picture. They show where an answer goes, not that it arrives.
- Phrase checks are English and literal. They catch the common wording, not every rewording.
- Nothing checks the rules for figures yet. `attention check` reads a feed and measures nothing on a screen,
  and no check of a rendered page weighs a control against the number beside it. A person has to look.
- Color difference is computed with a simulation of full deficiency. No person with a color vision
  deficiency has tried the marks, and nobody has been timed using this design.
