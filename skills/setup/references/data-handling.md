# Data handling

**Blind reviews.** The optional benchmark stores frozen ranking inputs, short excerpts, votes and reports under the state folder in `benchmarks/<id>/`. Even a newsletter excerpt can contain personal details. Keep that folder private. To erase a review, stop its server and delete its folder. Your original feed and labels are separate. The [example fixture](../../../evals/feed/fixture.json) contains only synthetic data.

**What leaves your machine.** Source content reaches the services each adapter names: treg and its vendor receive the X calls and bill them; a feed's site receives one plain request per feed; Exa receives an exa stream's queries, domains and watch questions, on its default (not its EU) endpoint; your connectors (Gmail, Parallel) are called by the agent with the arguments the task names. For each judged item, its text, author, time, link and engagement counts go to OpenRouter and the decision model's maker (TypeSafe AI, Perplexity, Google, …). With `TYPESAFE_API_KEY` set, an item OpenRouter left unanswered goes to TypeSafe AI directly instead. The host model processes what the agent reads and writes. With a Supermemory mirror, one short document per shown item goes to your Supermemory space.

**Import.** Only when you choose it: the OPML file is read on this computer, and each site it names gets a few plain requests that find and check its feed. The found feeds are saved under `imports/` in the state folder. An address that looks like it holds a private key is left out and never requested.

**What stays local.** Contracts, views, runs, history and the key file under `~/.config/attention-diet`; run folders (full run state, including item text), imported following lists and the memory store of shown items under `~/.local/state/attention-diet`. Files are written readable by you only. Delete old run folders when you no longer need them.

**What is never done.** No account actions: nothing is sent, replied to, labelled, archived, marked read, liked or followed. No credentials in contracts. No learning from what you open or click. Host conversation history, tool logs and provider retention are governed separately by those products.
