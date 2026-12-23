"""The feeds an interface is drawn with: the shapes other people's contracts give a feed, and the awkward cases.

Each sample is a function of a preview's data block. One with `opening` shows that on the first load. All of it is
fictional. An interface that replaces somebody's feed has to be good with every one of them, not only with the usual six.
"""
from datetime import datetime, timedelta, timezone


def items(block, rows, needs_you=False):
    """Items from short rows, each on top of one of the preview's own, so every key a layout may read is there."""
    base = next((i for i in block['feed'] if i['needs_you'] == needs_you), block['feed'][0])
    now = datetime.now(timezone.utc)
    plain = {'image': None, 'likes': None, 'stars': None, 'comments': None, 'label': None, 'comment': None, 'state': 'new', 'needs_you': needs_you}
    return [{**base, **plain, 'key': f'{"ask" if needs_you else "story"}-{n}', 'n': n + 1, 'url': f'https://example.com/{n}',
             'published': (now - timedelta(minutes=17 + 41 * n)).isoformat(), **row, 'original': row['title']} for n, row in enumerate(rows)]


HEADLINES = ('Why the night train came back', 'A map of every bench in the city', 'Two hundred years of rain, measured by hand',
             'Concrete that heals', 'The bridge that hums', 'How to read a tide table', 'What the archive forgot when it moved to the cloud', 'Bees',
             'A quieter fan, by listening to owls', 'The last lamplighter', 'Rust, slowly', 'Notes from a week without search', 'Ink from soot',
             'Glass is not a liquid', 'The museum of failed kitchens', 'Learning to sharpen', 'An index of small islands',
             'Who still repairs accordions, and why the waiting list is two years long', 'A library that lends tools')
TEXTS = ('Three winters of notes, and the one mistake that explained them all.',
         'The first version worked for a month. This is what the second one had to unlearn, with the measurements and the parts list.',
         'An afternoon with the people who keep it running, and what they would change if anybody asked them.',
         'Short, with one good diagram.')


def story(n, section, **more):
    return {'title': HEADLINES[n % len(HEADLINES)], 'text': TEXTS[n % len(TEXTS)], 'section': section, 'author': None, **more}


def nothing(block):
    return dict(block, feed=[])


def arriving(block):
    """The page opens without its last two stories; Refresh brings them."""
    return dict(block, host=dict(block['host'], refresh=True))


arriving.opening = lambda block: dict(block, feed=block['feed'][:-2])


ASKS = (('Can you confirm the venue by Thursday?', 'Mara Lindqvist <mara@example.com>', 'The hall needs a deposit to hold the date. I have both quotes and slightly prefer the second.'),
        ('Contract draft: two open questions for you', 'Legal desk <legal@example.com>', 'Clause 4 and the notice period. Everything else is settled on our side.'),
        ('Re: Re: Fwd: Invoice 2026-118 is still missing a cost centre', 'Accounts Payable (do not reply) <ap-noreply@example.com>', 'Please add the cost centre so the payment can go out with this week\'s run.'),
        ('Your review is requested', 'Tomás Okafor <tomas@example.com>', 'A small change, about ten minutes. It blocks the release on Friday.'),
        ('Lunch?', 'Jo <jo@example.com>', ''))


def asks(block, count):
    rows = [{'title': t, 'author': a, 'text': x, 'section': 'Needs you'} for t, a, x in (ASKS[n % len(ASKS)] for n in range(count))]
    return items(block, rows, needs_you=True)


def many(block):
    """Sixty stories from six sources, two of them with other reports of the same event, and three requests."""
    names = ('Field Notes', 'The Slow Web', 'City Desk', 'Workshop', 'Harbour Review', 'Small Print')
    more = [{'title': HEADLINES[n], 'section': names[n - 2], 'author': None, 'url': f'https://example.com/other/{n}', 'published': None, 'update': False}
            for n in (3, 4, 5)]
    rows = [story(n, names[n * 5 % 6 if n % 3 else 0], **({'alternatives': more[:3 - n]} if n < 2 else {})) for n in range(60)]
    return dict(block, feed=asks(block, 3) + items(block, rows))


def one_source(block):
    """Twelve stories, all from one place, and nothing that needs the reader."""
    return dict(block, feed=items(block, [story(n, 'Field Notes') for n in range(12)]))


SOURCES = ('Field Notes', 'The Slow Web', 'City Desk', 'Workshop', 'Harbour Review', 'Small Print', 'Kernel Weekly', 'arXiv cs.IR', 'Letters',
           'The Ledger', 'Night Shift', 'r/woodworking', 'Open Maps Blog', 'Two Rivers', 'Radio Notes', 'Pattern Library', 'Hacker digest', 'Garden Hour',
           'Bench Press', 'Signals', 'The Annotated Bibliography of Everything', 'Weather Desk', 'Marginalia', 'Tools We Kept', 'Quiet Cars')


def wide(block):
    """Seventy stories from twenty-five sources: a few bring many, most bring one or two."""
    order = [n % 25 if n < 25 else (n * n) % 7 if n % 2 else n * 3 % 25 for n in range(70)]
    return dict(block, feed=asks(block, 1) + items(block, [story(n, SOURCES[s]) for n, s in enumerate(order)]))


def mail(block):
    """An inbox: fourteen requests and six newsletters."""
    return dict(block, feed=asks(block, 14) + items(block, [story(n, 'Newsletters', author='The Weekly Digest <news@example.com>') for n in range(6)]))


PAPERS = ('Retrieval Without Regret: Calibrated Abstention for Long-Context Question Answering under Distribution Shift',
          'On the Unreasonable Stability of Small Batches', 'A Replication of Twelve Findings on Spaced Practice in Adult Learners',
          'BENCHMARKS CONSIDERED AS FURNITURE', 'Towards a Field Guide to Failure: An Annotated Corpus of 4,200 Negative Results in Applied Machine Learning',
          'Sleep, Light and Shift Work: A Fourteen-Year Cohort Study')


def papers(block):
    """Thirty papers from three places: long titles, long author lines, abstracts, no pictures."""
    abstract = ('We study whether systems that decline to answer can be trusted to know when. Across nine datasets and three model families we find that '
                'simple calibration on held-out questions recovers most of the benefit of heavier methods, and that the gap closes as contexts grow…')
    rows = [{'title': PAPERS[n % len(PAPERS)], 'text': abstract, 'section': ('arXiv cs.CL', 'Hugging Face papers', 'Replications')[n * n % 3],
             'author': 'A. Fernández-Villaverde, Wei Zhang, Oluwaseun Adebayo, K. Müller-Lüdenscheidt and 14 others', 'likes': 12 + 31 * n % 400} for n in range(30)]
    return dict(block, feed=items(block, rows))


POSTS = ('shipped the thing. it is slower than the old thing and I love it',
         'If your eval set has no examples you argued about over lunch, you do not have an eval set, you have a mirror. Three questions we now ask before adding a single row, and',
         'reading old incident reports is the best systems course there is', 'no.',
         'Thread: what I learned from rebuilding the same small search engine four times in four languages, in the order the lessons actually hurt 🧵',
         'the best debugging tool is still a second person who knows nothing about it')


def posts(block):
    """Forty short posts from two lists, as a Refresh brings them: the title is the start of the text."""
    rows = []
    for n in range(40):
        text = POSTS[n % len(POSTS)]
        rows.append({'title': text if len(text) <= 140 else text[:139].rstrip() + '…', 'text': text + (' why each of them once saved us a month.' if len(text) > 140 else ''),
                     'section': ('Following', 'Agent search')[n % 3 == 2], 'author': ('@quietloop', '@mara_builds', '@tk')[n % 3], 'service': 'x', 'likes': 7 + 113 * n % 5000})
    return dict(block, feed=items(block, rows))


HARD = (
    {'title': 'A headline that goes on for much longer than anyone planned, because the author wanted to say everything '
              'at once and nobody asked them to stop before the second line', 'text': 'Long. ' * 45},
    {'title': 'Donaudampfschifffahrtselektrizitätenhauptbetriebswerkbauunterbeamtengesellschaft', 'text': 'One word, unbroken.'},
    {'title': 'No text, no link, no author', 'section': 'The International Journal of Unusually Long Source Names', 'text': '', 'url': None, 'author': None, 'published': None, 'reason': ''},
    {'title': 'A picture that never arrives', 'image': 'https://i.ytimg.com/vi/none/0.jpg', 'stars': 1234567, 'comments': 98765, 'section': 'arXiv'},
    {'title': 'Tags stay text: <b>bold</b> & "quotes"', 'text': '<script>alert(1)</script>'},
    {'title': 'ブラウザの中で動く小さな検索エンジン', 'text': 'محرك بحث صغير داخل المتصفح', 'section': 'ニュース'},
)


def hard(block):
    """Long, missing, broken and unusual values."""
    first = next(i for i in block['feed'] if not i['needs_you'])
    asked = [dict(i, title=HARD[0]['title'], url='https://example.com/thread') for i in block['feed'] if i['needs_you']]
    return dict(block, feed=asked + [dict(first, key=f'hard-{n}', **values) for n, values in enumerate(HARD)])


# The feeds of different contracts, then the awkward cases.
CONTRACTS = {'one-source': one_source, 'many': many, 'wide': wide, 'mail': mail, 'papers': papers, 'posts': posts}
SAMPLES = {**CONTRACTS, 'none': nothing, 'hard': hard, 'new': arriving}
