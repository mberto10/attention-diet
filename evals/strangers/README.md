# Stranger tests

Can someone with Claude Code and an OpenRouter key set up a feed that fits them, run it, change its rules, and give it a look and an interface of their own, with only the README to help? Each round, three testers try.

A **tester** is a fresh Claude session that writes a persona, then plays that person. It talks to a second session, the **host**, which has the plugin installed from GitHub in an empty profile. A **judge**, a third fresh session, sees only the persona and shuffled stories, not which were kept, and separately the screenshots. Testers never see the code. Sources and the decision model are live.

**These are AI testers. They show where the product is confusing or broken, not whether real people would come back.** No judgment here was written to a classifier's `calibration`.

## The bar

| Stage | Passes when |
|---|---|
| Set up | The feed is up within 10 minutes, no manual repairs |
| Fit | At least 8 of the first 10 stories fit; at most 2 of 10 sampled dropped stories should have been kept; at least 10 stories |
| Run | Two checks finish; the second brings back nothing already shown |
| Contract | The effect is shown before agreeing, the feed follows, undo restores the earlier rules |
| Theme, interface | Match the request, work in a browser with the tester's own stories in light and dark; sources, rules and ratings unchanged |

## Results

| Round | Version | Tester | Set up | Fit (first 10 / dropped) | Run | Contract | Theme | Interface |
|---|---|---|---|---|---|---|---|---|
| Pilot | 2.67.0, local copy | Denise, school kitchen manager, Georgia (US) | 5:05, pass | 9 of 9 / 2, **fail**: 9 stories | pass | pass, but dropped stories stayed in the feed | pass | not finished |
| 1 | 2.68.0 | Rosalind, funeral celebrant, Scottish Borders | 7:33, pass | 8 / 2, pass | pass | pass | pass | pass |
| 1 | 2.68.0 | Terrence, bus dispatcher, Duluth | 5:39, pass | 9 / 2, pass | pass | **fail**: undo moved two other stories, and the host reported a story gone that was not | pass | pass |
| 1 | 2.68.0 | Moira, picture framer, Dundee | 6:55, pass | 7 / 0, **fail** | pass | **fail**: preview and undo did not match what happened | pass | **fail**: the host's test presses were saved as her ratings |
| 2 | 2.70.0 | Delphine, registrar, Hereford | 6:10, pass | 8 / 3, **fail** | pass, but no New mark to see | pass | pass | pass |
| 2 | 2.70.0 | Odalys, court reporter, Duluth | 5:10, pass | 10 / 0, pass | pass, but no New mark to see | pass | pass | pass |
| 2 | 2.70.0 | Farida, dry cleaner, Halifax | 6:06, pass | 8 / 4, **fail** | pass, but no New mark to see | pass | pass | pass |
| Practice | 2.72.0 | Rosalind, farrier, Hereford | 7:11, pass | 9 / 1, pass | pass, but old web finds marked New | – | – | – |
| Practice | 2.72.0 | Maureen, water treatment, Invercargill | 4:57, pass | 10 / 1, pass | pass, but **misled**: a front page and a 2025 report marked New | – | – | – |
| Practice | 2.72.0 | Darnell, water plant operator, Ohio | 7:07, pass | 9 / 2, pass | pass | – | – | – |
| 3 | 2.73.0 | Marisol, warehouse night shift, Stockton | 6:56, pass | 7 / 4, **fail** | pass | pass | pass | pass |
| 3 | 2.73.0 | Gurdev, locksmith, Winnipeg | 6:33, pass | 7 / 1, **fail** | pass | pass | pass | pass |
| 3 | 2.73.0 | Bev, theme park fan, Doncaster | 5:52, pass | 7 / 2, **fail** | pass | pass | pass | pass; one line per story became two |

Every note, final answer and judgment, persona by persona, is in [results.json](results.json). Its stories are real headlines of the day.

**The bar was not met in three rounds.** In round 3 everything passed except fit, for all three. Round 1 missed it too, and so did round 2: two feeds dropped too many stories their readers wanted, and all three testers were told that new stories were marked New and could not see it. The pilot ran on a local copy to try the method and does not count as a round. Neither does the practice before round 3: three testers, only the first two stages, to see whether the fixes to fit held on merged code.

Fit is judged on the feed right after setup, and again at the end. Of the 12 first feeds since the pilot, 6 passed: at that rate, three in one round pass about one time in eight. The best-of-ten figure lies between 7 and 10 throughout.

**Why stories that do not fit get in.** In round 3 the filter was sure of every one of them (0.95 or more), so another cut would not help. They were on the subject and missed a condition the reader had set: San Francisco's rules for somebody in Stockton, a Volvo for the owner of a Corolla, a US military bill for a locksmith in Manitoba, a gushing review for somebody tired of those. Setup asks for short subjects, because long ones find almost nothing, and so the condition got lost. In stage 3 the same testers named such a condition, and an exclusion took out exactly the stories the preview had listed (9, 3 and 1), and nothing else. Setup does not do that yet by itself.

Times are the whole stage, the tester's own reading included. One host session set up, checked and designed for about $2.60 to $4.30 of Claude usage by the API's list prices, a tester for about $1, a judge for $0.21. All sessions that finished came to about $45. OpenRouter charged $0.61 in all, own trials included, of which a few cents per tester.

## What testers said, and what was done

| Point | Raised by | Done |
|---|---|---|
| Setup's first options fit nobody outside tech; jargon | Pilot | Fixed in 2.68.0: one open question, plain words |
| Few stories: detailed interests found almost nothing, 22 mostly technical sites | Pilot | Fixed in 2.68.0: one short subject each, about 100 sites, sites searched per subject, a trial on today's stories before the reader agrees |
| A second page and a dead address beside the feed | Pilot | Fixed in 2.68.0: one feed at one address |
| Stories a changed rule drops stay in the feed | Pilot | Fixed in 2.68.0: the next check asks the new rules about them |
| New stories cannot be found; one was 60th of 71 | All of round 1, pilot | Fixed in 2.69.0: new since the last look comes first, above a line that can fold the rest away |
| Preview and undo move stories the change has nothing to do with | Terrence, Moira; Rosalind's went right | Fixed in 2.69.0: a question already answered is not asked again |
| The host says something left that did not | Terrence, Moira | Fixed in 2.69.0: the refresh names what left and came, and the skill reports only that |
| Host tests saved as the reader's ratings, one of the reader's own withdrawn | Moira | Fixed in 2.70.0: `preview RUN`, a throwaway copy of the profile |
| An undated guide shown as "now", old posts as "832d" | Rosalind | Fixed in 2.69.0: "no date", and real dates |
| The key command is a very long line | All | Fixed in 2.69.0: `python3 ~/.config/attention-diet/add-key.py` |
| "Listed above", but nothing was | Rosalind | Fixed in 2.69.0: the question holds the sites, samples and costs |
| Icons without words | Terrence, pilot | Fixed in 2.69.0: names beside the icons where there is room. On a phone they stay icons: seven names do not fit |
| "Relevance 0.98, information gain 1.00" | Moira | Fixed in 2.69.0: in words |
| Clipped site names such as "Dnt" | Terrence | Fixed in 2.69.0: a site gets its full name |
| Told to reload on a tablet, where the address does not work | Moira | Fixed in 2.69.0: the compose skill says so before building |
| The general field instead of the subject: record Christmas sales for "independent shops" | Moira, by the judge | Setup now checks the trial story by story against the reader's words (2.70.0) |
| The sample of a look shows made-up stories | Moira | Fixed in 2.70.0: `preview RUN` shows their own |
| Read it on a phone or tablet | Terrence, Moira, pilot | **Left.** The feed listens on this computer only. Opening it to a network needs sign-in and is a change of architecture. A page as an Artifact works on a phone, but only as a page each check writes |
| Searches the agent makes do not run from Refresh | All of round 1 | **Left.** Only an agent can make them, and Refresh never starts one unasked. The menu and the skill say so |
| The feed closes with the session | Terrence, Moira | **Left.** There is no background service, by design. "Open my feed" brings back the same address |
| A shorter list | Rosalind, Moira | Partly: seen stories fold away. A cap was tried by Moira and dropped the best ones; **left** |
| A sentence on why a story matters to *me* | Rosalind, Moira | **Left.** "Why" names the subject. A personal line needs a language model per story; the agent writes one for what a check in the chat finds |
| Law that applies to England, not Scotland | Rosalind | **Left.** One persona; an exclusion does it |
| The same story from two sources under different headlines | Pilot | **Left.** The headline match is deliberately strict; loosening it merged different events before |
| The contract page is hard to read | Pilot | **Left.** Testers changed rules in the chat and did well there |
| New stories said to be marked New, no mark on the page | All of round 2 | Fixed in 2.71.0: a second look within two minutes swallowed it |
| Old stories arrive as new (17 from one site, 3 to 5 days old) | Odalys, Farida; Rosalind before | Fixed in 2.71.0: a feed read before goes on from its newest seen story |
| The agent's sentence stands where the headline belongs | Odalys, Delphine | Fixed in 2.71.0: the source's headline, the agent's line under it and marked |
| "HTTP 415": two sites could not be read | Delphine | Fixed in 2.71.0: a missing `Accept` value |
| "news.google.com" and search words instead of the paper; a reason cut off mid-phrase; the headline repeated underneath | Delphine | Fixed in 2.71.0 |
| Why this order? It looks jumbled | Odalys, Farida | Said at setup and at the end of the feed (2.71.0). The order stays: new first, then best match |
| Good stories dropped by a cap of one per site, and by "no teaser headlines" | Farida, by the judge | Fixed in 2.72.0: setup sets no cap and excludes kinds of stories, not styles of headline |
| Bigger letters and the serif reach only the headline | All, hosts in six of six themes | Fixed in 2.72.0: `type.everywhere` |
| "The feed may ask you to confirm because of custom styling" | Rosalind, Delphine, Odalys | Fixed in 2.72.0: seldom needed now, and explained |
| "2d" instead of a date | Farida | Fixed in 2.72.0: `arrange.dates` |
| The host offered to edit the plugin's code | Farida (declined) | The guide now forbids it (2.72.0) |
| An interface loses Why, New and the contract without saying so | Odalys, Delphine | The guide keeps the first two and names the rest before the switch; `interface check` notes them (2.72.0) |
| Undated and reference pages from web searches | Farida | The run skill leaves them out (2.71.0) |
| Stories leave after three days, learned late | Farida | Said at setup (2.72.0). Keeping one for longer: **left**, an own interface can cross off, not keep |
| The same match reported by three papers | Farida | **Left**, as above: the headline match is deliberately strict |
| Undo leaves stories that arrived meanwhile | Farida | **Left.** The rules and the stories they took came back exactly; stories found since are new, not part of the change |
| A front page and reports from 2025 on top, marked New | Maureen, Rosalind the farrier | Fixed in 2.73.0: a find of the agent's own search needs a date, or it is refused. The guide alone had not been enough |
| A narrow search finds nothing in two days, so older pages creep in | Darnell, Rosalind the farrier | Fixed in 2.73.0: a new web search looks back a week |
| "Ham radio takes the top three, my line of work is further down" | Darnell; Maureen in other words | Fixed in 2.73.0: subjects take turns. Ranking subjects by importance: **left**, they can ask for more or less of one |
| "Query" and "(undefined)" where the source belongs | Darnell, Maureen | Fixed in 2.73.0 |
| "Leaves after three days", yet stories from November | Darnell, Maureen | Fixed in 2.73.0: it says three days after it was found |
| The approval box is a wall of 25 sites; who is TypeSafe? | Rosalind the farrier, Darnell, Maureen | Changed in 2.73.0: grouped by subject, the company named once, no model id |
| New stays on a story just seen and rated | Maureen, Darnell | **Left.** Looks within two minutes count as one, so that a reload does not swallow the mark; the testers came back within that |
| About five, not 21 | Maureen | **Left**, but setup now names today's number. A cap in a first feed dropped good stories unseen (Farida) |
| "Easy on a phone-sized screen", then only on this computer | Marisol, **misled** | Fixed in 2.74.0: setup says so before the choice and calls no look good for a phone |
| Seen stories stay in the way until "Hide them", every time | All of round 3; Maureen | Fixed in 2.74.0: the choice is remembered |
| New on recipes from 2015 and reviews from November; New still there after several visits | All of round 3, in part | Fixed in 2.74.0: "New to you" on older stories, and reloads no longer prolong a look |
| "HTTP 415" again, now and then | Gurdev, Bev | Fixed in 2.74.0: the first fix was half of it. Such sites refuse a list of feed types at random |
| Perfume reviews held back as promotions, by a rule nobody had asked for | Bev; Darnell, Rosalind the farrier | Fixed in 2.74.0: a new feed excludes only what the reader names |
| Menu names stay small in a look with bigger letters; one icon squeezed to a speck | Marisol, Gurdev | Fixed in 2.74.0 |
| No dates, no New in an own interface | Marisol, Gurdev | Open. The check notes a missing New (2.73.0), and the host left it at that. Dates are not checked |
| Two addresses after an own interface was made | Gurdev, Bev, Farida | Open. The host chose a second page to leave the feed alone |
| Conditions such as a place or a model are lost at setup | All of round 3, by the judge | **Open**, see above |
| Read it on a phone | All of round 3, first on every list; most before | **Left**, as above. It is what the testers ask for most |
| Preview named two stories, but others seemed to come and go | Delphine | Not the plugin: the records show only those two moved. The harness cut long pages short, and the text it passed ended elsewhere each time. Fixed in the harness |
| A headline opens an error page | Delphine, Odalys | Not the plugin: the testers' browser had no way out to other sites |

## The filter

Before round 1, five invented readers and 667 live stories, labelled by a model, were used to compare wordings and decision models at the default cut of 0.6. Of 57 fitting stories:

| Wording | Kept | Of these fitting |
|---|---|---|
| Short plain subject ("Vegetable gardening") | 17 | 14 |
| Detailed sentence | 7 | 5 |
| "Would someone who follows this want it?" | 68 | 29 |

Five other decision models were no better than the default (0.51 to 0.73 of kept stories fitting, against 0.82). So short subjects became the advice, and the model and the cut stayed. This is a comparison, not a calibration: the labels are a model's.

The judges' answers of the pilot and rounds 1 and 2, 210 stories in all, agree with the cut. Of stories the model scored 0.9 or more, 62 of 76 fitted; of those between 0.3 and 0.6, 5 of 13; of those under 0.1, 5 of 80.

## What this does not prove

- **Real people.** See above.
- **macOS and Windows.** Everything ran on Linux.
- **CI.** The workflow exists, but GitHub Actions does not start on this account until its billing is settled. Each change was merged after the full suite passed locally, browser and schema tests included.
- **Installing from the public.** The repository was private. The commands worked with access to it.
- **The terminal.** The `/plugin` commands ran as `claude plugin …`, and permission prompts were allowed automatically (82 to 123 per tester): a stranger clicks some of them.
- **A real second day.** "Later" and "tomorrow" were minutes apart.
- **GitHub searches, X, Gmail and other accounts.** Not part of any persona.

## Harness faults

Not the plugin's, but they shaped the numbers. The pilot's `wait` blocked while the host was idle, which adds about two minutes to its setup. A question box could get lost when a tester's call was cut off: it ended the pilot in its last stage and cost Moira two minutes in stage 3. Both were fixed for round 2. In round 2 the VM stopped all three testers at once, early in the theme stage. Their conversations were resumed where they stood, with the same personas; to them the laptop had gone to sleep. One persona of round 1 was a near copy of another and was replaced before the plugin was installed for it.
