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
| Practice | 2.75.0, local copy | Marisol, warehouse, again | 6:34, pass | 9 / 1, pass | – | – | – | – |
| Practice | 2.75.0, local copy | Gurdev, locksmith, again | 8:03, pass | 7 / 1, **fail** | – | – | – | – |
| Practice | 2.75.0, local copy | Bev, theme park fan, again | 7:13, pass | 10 / 1, pass | – | – | – | – |
| 4 | 2.75.0 | Marisol Q., tile setter, Tucson | 9:00, pass | 10 / 0, pass | pass | pass | pass | pass |
| 4 | 2.75.0 | Marisol T., medical coder, Hobart | 7:08, pass | 10 / 3, **fail** | pass | pass, but **misled**: a new section brought a story that was not in the preview | pass | pass |
| 4 | 2.75.0 | Mojca, customs declarant, Koper | 6:42, pass | 8 / 0, pass | pass, but **misled** about a site's address | pass | pass | pass |
| Practice | 2.78.0, local copy | Marisol Q., tile setter, again | 6:13, pass | 9 / 3, **fail** | – | – | – | – |
| Practice | 2.78.0, local copy | Marisol T., medical coder, again | 7:38, pass | 9 / 6, **fail** | – | – | – | – |
| Practice | 2.78.0, local copy | Mojca, customs declarant, again | 7:18, pass | 8 / 2, pass | – | – | – | – |
| 5 | 2.78.0 | Aurelio, beekeeper, Las Cruces | 7:13, pass | 10 / 2, pass | pass | **fail**, **misled**: two promised almond stories never came | pass | pass |
| 5 | 2.78.0 | Priyantha, dental technician, Wollongong | 6:08, pass | 10 / 2, pass | pass | pass, but **misled**: 5 articles the preview had ruled out, and 22 extra after the undo | pass | pass |
| 5 | 2.78.0 | Raymond, post office clerk, Ipoh | 4:46, pass | 9 / 2, pass; at the end 8 / 3, **fail** | pass, but **misled**: the chat called a folded story new | pass, but no more koi to be had | pass | pass |

Every note, final answer and judgment, persona by persona, is in [results.json](results.json). Its stories are real headlines of the day.

**The bar was not met in five rounds.** Round 5 is the first in which all three first feeds fit (10, 10 and 9 of the first ten; 2 of 10 left-out stories should have been in, each time the most allowed). It misses in two places. The post office clerk's feed at the end of the round left out 3 of 10. And the beekeeper asked for more on almond pollination, was shown two stories, agreed, and got an empty section. That was a fault of the plugin, fixed in 2.79.0 and checked on a copy of that profile, but not by new testers. Round 4 missed by one story: 3 of 10 left out where 2 are allowed.

In round 3 everything passed except fit, for all three. Round 1 missed it too, and so did round 2: two feeds dropped too many stories their readers wanted, and all three testers were told that new stories were marked New and could not see it. The pilot ran on a local copy to try the method and does not count as a round. Neither does the practice before round 3: three testers, only the first two stages, to see whether the fixes to fit held on merged code. The practice before round 4 does not either: the three readers of round 3, setup only, from a local copy, to compare the new setup with the old on the same people. A first try at that practice is not in the table: the harness blocked the plugin's own folder, and no feed came about.

Fit is judged on the feed right after setup, which is what the table shows, and again at the end. Of the 15 feeds at the end of a round, 10 passed: Moira (7 / 1), Farida (8 / 3), Marisol of round 3 (7 / 0), Bev (6 / 1) and Raymond (8 / 3) did not. Of the 18 first feeds since the pilot, without the practices before rounds 4 and 5, 11 passed. At that rate, three in one round pass about one time in four. The first-ten figure lies between 7 and 10 throughout. The dropped figure is ten stories drawn from about a hundred, so one story more or less is chance as much as quality.

**Why stories that do not fit get in.** In round 3 the filter was sure of every one of them (0.95 or more), so another cut would not help. They were on the subject and missed a condition the reader had set: San Francisco's rules for somebody in Stockton, a Volvo for the owner of a Corolla, a US military bill for a locksmith in Manitoba, a gushing review for somebody tired of those. Setup asks for short subjects, because long ones find almost nothing, and so the condition got lost. In stage 3 the same testers named such a condition, and an exclusion took out exactly the stories the preview had listed (9, 3 and 1), and nothing else. Since 2.75.0 setup does this itself: it writes down each condition, turns it into an exclusion, tries it on the day's stories and goes on until nine of the first ten fit. In round 4, 28 of 30 first stories fitted.

**Why a good story stays out.** In round 4, one tester asked for "space missions and the night sky", and setup made "space missions" and "planets, the moon and eclipses" of it. Meteor showers and the galaxy fell between the two (0.01). A subject cut up finer than the reader's own words loses what lies between. Since 2.78.0 setup keeps the widest word and gives each thing the reader named under it a subject beside it. The practice before round 5 showed that both are needed: with the wide word alone, magnifiers, audiobooks and translation were lost (6 of 10).

**How strict the cut is.** Over 12 feeds, a judge read left-out stories at every score. Of those between 0.4 and 0.6, 40 of 86 fitted; between 0.1 and 0.4, 55 of 175; under 0.1, 8 of 84. So a lower cut would bring good stories and as many poor ones. The cut stayed at 0.6.

**What the practice before round 4 taught.** An exclusion that depends on what a story leaves out ("crime reports that do not explain how it was done") let nearly all of them through: the model sees a headline and the first lines. And the host recommended going ahead while saying that 4 of 10 fitted. Both are fixed in 2.75.0.

The judging script marks one more failure, in the run stage of the tile setter. It is not counted: their two checks repeated nothing. The third entry it lists is a refresh after a rule change they agreed to, which writes the feed's stories down again.

Times are the whole stage, the tester's own reading included. One host session set up, checked and designed for about $2.60 to $5.00 of Claude usage by the API's list prices, a tester for about $1, a judge for $0.21. All sessions that finished came to about $91, of which round 4 $12.70 and round 5 $16.50. OpenRouter charged $1.17 in all, own trials included, of which one cent or less per tester in round 4.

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
| Two addresses after an own interface was made | Gurdev, Bev, Farida | Open. The host chose a second page to leave the feed alone. It did not happen in round 4 |
| Conditions such as a place or a model are lost at setup | All of round 3, by the judge | Fixed in 2.75.0, see above |
| The same event many times over: five freeze warnings, seven meteor showers, eight openings of one berth | Tile setter and Mojca, first or second on their lists; Farida, pilot | Fixed in 2.77.0: the decision model says which kept stories report one event, and the first shows with the others under it. In round 5 that folded 18 stories in one first feed |
| Good stories left out because a subject was cut too fine | Medical coder, by the judge | Fixed in 2.78.0, see above |
| "Links are in the list above", and no list to be seen | Tile setter, **misled** | Fixed in 2.76.0: a question holds its links |
| Picked examples for a stream that would then stay empty, because such write-ups are years old | Tile setter | Fixed in 2.76.0: said before the reader picks |
| A new section brought a general Christmas guide the preview had not shown | Medical coder, **misled** | Changed in 2.76.0: the approval lists every story the trial kept, and later ones that were not in it are named. A web search can still find others the next minute |
| "Its address is a web page, not a feed", and a minute later it read fine | Mojca, **misled** | Fixed in 2.76.0: it says the site did not answer with its feed this time |
| "Nothing new", yet "a refresh kept 50 stories a minute ago" | Medical coder, Mojca | Fixed in 2.76.0: one plain sentence |
| A black Refresh box over the own interface | Tile setter, medical coder; all of rounds 3 and 4 by the judge | Fixed in 2.76.0: it takes the page's colours, and the guide says to give it a place |
| The order of an own interface put old pieces above the day's report, seen only on the real feed | Mojca, **misled** | Changed in 2.76.0: later changes go to the copy first |
| Words beside Rate, Why, Open and Copy became signs without a word about it | Mojca | Changed in 2.76.0: said before |
| An eye video filed under "Translation" | Medical coder, **misled** | **Left.** The model's mistake in one story; a mark corrects it in time. The host put it right on the page |
| A story asked for sank to 41st once it counted as seen | Tile setter | **Left.** Seen stories go by match, as the feed says at its end |
| Little or nothing on what they wanted most: old tile floors, night train bookings, Etna | Tile setter, Mojca | Partly: setup names thin subjects. Some hardly appear on sites that can be read for free |
| Read it on a phone or tablet | All of rounds 3 and 4, first or second on most lists; most before | **Left**, as above. It is what the testers ask for most |
| Preview named two stories, but others seemed to come and go | Delphine | Not the plugin: the records show only those two moved. The harness cut long pages short, and the text it passed ended elsewhere each time. Fixed in the harness |
| A headline opens an error page | Delphine, Odalys | Not the plugin: the testers' browser had no way out to other sites |
| Two stories shown before the change never came | Aurelio, **misled** | Fixed in 2.79.0: a new stream was taken as read before, because another stream had shown one of its stories, and so skipped the older ones |
| Old journal articles, 20 more at every refresh; "nothing new would come in", then 5 did | Priyantha, **misled** | Fixed in 2.79.0: a feed without dates goes on from its last seen entry when a read left some over. On their own feeds, 19 old articles were read again before and none after. The skill no longer promises what a refresh will not bring |
| The chat named a story as new that sat folded under an older one | Raymond, **misled** | Fixed in 2.79.0: `render` returns the stories that are marked New, and only those are named |
| "Your agent" says the headline again | Priyantha, Raymond | Changed in 2.79.0: no line where the source gives only a headline |
| Google News items are a bare headline | All of round 5 | **Left.** That feed holds nothing more, and reading each page is another step per story |
| No more koi news to be found | Raymond | Partly: the host said so before any change. Few public sites write about it |
| Sponsored videos and a press release got through | Priyantha; Aurelio had an exclusion for them | **Left.** The host excluded sales, discounts and buying guides, which a sponsored video is not. Worth watching |
| Far-off news: La Poste, Maryland, Queensland | Aurelio, Raymond | **Left.** They can say so in one sentence; setup does not guess a place |
| The mark on a rated story is pink on brown | Aurelio | **Left.** Readable, and a theme can set it |
| An own interface without New, or without the earlier rating | Priyantha, Raymond, Aurelio in part | Open, as above |
| Read it on a phone | All of round 5 | **Left**, as above. It is first on two of three lists |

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

Not the plugin's, but they shaped the numbers. The pilot's `wait` blocked while the host was idle, which adds about two minutes to its setup. A question box could get lost when a tester's call was cut off: it ended the pilot in its last stage and cost Moira two minutes in stage 3. Both were fixed for round 2. In round 2 the VM stopped all three testers at once, early in the theme stage. Their conversations were resumed where they stood, with the same personas; to them the laptop had gone to sleep. One persona of round 1 was a near copy of another and was replaced before the plugin was installed for it. In round 5 all three sessions ended at once: one host closed its preview with `pkill -f "start.py preview"`, and that pattern also matched the testers' command lines, which held the README. They were resumed in the same way, each now with its own processes. Aurelio's was cut off twice, because the pattern still matched their own tester. A stranger's machine has no such process, but a host that closes programs by pattern is careless; nothing in the skills asks for it.
