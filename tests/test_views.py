"""The one view renderer: sections, order, limits, escaping, alerts."""
import unittest

from helpers import example, views

VIEW = example('views/morning.json')


def record(list_key, n, rank=0.5, **extra):
    return {'key': f'k{list_key}{n}', 'list': list_key, 'url': f'https://e.example/{n}', 'title': f'Item {n}',
            'reason': 'Matches topic (0.90)', 'rank': rank, **extra}


class ViewTests(unittest.TestCase):
    def test_sections_follow_the_view_and_rank_inside(self):
        records = [record('morning_attention.x.people', 1, 0.2), record('morning_attention.email.inbox', 2),
                   record('morning_attention.x.people', 3, 0.9)]
        data = views.page_data(VIEW, records, [])
        self.assertEqual([s['name'] for s in data['sections']], ['Inbox', 'People'])
        self.assertEqual([e['title'] for e in data['sections'][1]['entries']], ['Item 3', 'Item 1'])

    def test_lines_escaping_alerts_and_the_front_page(self):
        records = [record('morning_attention.x.people', 1, line='<b>Agent</b> line'), record('morning_attention.web.inspiring-posts', 2)]
        html = views.render(VIEW, records, [{'reason': 'Weak match', 'count': 3}], ['Parallel not checked: tool missing'])
        self.assertIn('&lt;b&gt;Agent&lt;/b&gt; line', html)
        self.assertIn('<p class="alert">Parallel not checked: tool missing</p>', html)
        self.assertIn('Held back', html)
        front = views.render(dict(VIEW, template='front-page'), records)
        self.assertIn('class="lead', front)

    def test_max_items_and_a_wildcard_section(self):
        view = dict(VIEW, max_items=2, sections=[{'from': 'morning_attention.x.*', 'label': 'X'}])
        records = [record('morning_attention.x.people', n, n / 10) for n in range(5)]
        data = views.page_data(view, records, [])
        self.assertEqual(len(data['sections'][0]['entries']), 2)

    def test_the_morning_paper_gets_layouts_and_item_details(self):
        import json
        import re
        paper = example('views/morning-paper.json')
        self.assertFalse(views.check_template(paper))  # data block and every feedback hook are in place
        records = [record('morning_attention.email.inbox', 1, sorted='linkedin', reason='Sorted by linkedin'),
                   record('morning_attention.x.people', 2, 0.9, text='A long post </script><b>', engagement={'likes': 900},
                          scores={'relevance': 0.93, 'best_interest': 'agents'}),
                   record('morning_attention.x.following', 3, engagement={'stars': 40})]
        html = views.build(paper, records, run='r1')['html']
        block = json.loads(re.search(r'id="attention-data">(.*?)</script>', html, re.S).group(1))
        self.assertEqual([(s['label'], s['layout']) for s in block['sections']],
                         [('Needs you', 'box'), ('People', 'lead'), ('Following', 'half')])
        inbox, people, following = (s['items'][0] for s in block['sections'])
        self.assertEqual((inbox['tag'], inbox['score']), ('linkedin', None))
        self.assertEqual((people['tag'], people['score'], people['likes'], people['text']), ('agents', 0.93, 900, 'A long post </script><b>'))
        self.assertEqual(following['stars'], 40)
        self.assertNotIn('</script><b>', html.split('id="attention-data">')[1].split('</script>')[0])  # escaped inside the block

    def test_the_morning_paper_reads_without_scripts(self):
        import re
        paper = example('views/morning-paper.json')
        records = [record('morning_attention.email.inbox', 1, sorted='linkedin', reason='Sorted by linkedin'),
                   record('morning_attention.x.people', 2, 0.9, title='Lead <story>', text='Its opening text.',
                          scores={'relevance': 0.93, 'best_interest': 'agents'}),
                   record('morning_attention.x.people', 3, 0.5, text='Second story teaser.'),
                   record('morning_attention.x.agent-search', 4, engagement={'stars': 1200}, text='A tool.', service='github',
                          image='https://opengraph.githubassets.com/1/o/tool'),
                   record('morning_attention.x.following', 5, engagement={'likes': 42}, image='https://evil.example/pixel.gif')]
        html = views.build(paper, records, [{'reason': 'Weak match', 'count': 7}], run='r1')['html']
        page = html.split('<script')[0]  # what a viewer without JavaScript sees
        self.assertEqual(len(re.findall(r'<div class="row', page)), 5)
        self.assertIn('<section class="box"><div class="t">Needs you</div>', page)
        self.assertIn('<span class="tag">linkedin</span>', page)
        self.assertIn('<div class="row first"', page)
        self.assertIn('Lead &lt;story&gt;', page)
        self.assertIn('<p class="text">Its opening text.</p>', page)
        self.assertIn('href="https://e.example/2" target="_blank" rel="noopener noreferrer"', page)
        self.assertEqual(page.count('<p class="text">'), 3)  # both lead stories and the half item
        self.assertIn('<div class="two"><section class="sec half">', page)
        self.assertIn('>1,200★</button>', page)
        self.assertIn('>42</button>', page)
        self.assertIn('Held back today: 7', page)
        self.assertIn('data-feedback="comment" data-key="kmorning_attention.x.people2"', page)
        self.assertNotIn('$paper', html)
        self.assertIn('<img class="thumb" src="https://opengraph.githubassets.com/1/o/tool"', page)
        self.assertNotIn('evil.example', page)  # only hosts the page policy allows
        self.assertIn('<svg class="icon"', page)  # the GitHub section's icon

    def test_the_newspaper_reads_without_scripts(self):
        import re
        from datetime import datetime, timezone
        paper = example('views/newspaper.json')
        self.assertFalse(views.check_template(paper))
        now = datetime(2026, 12, 4, 9, 15, tzinfo=timezone.utc)
        records = [record('morning_attention.email.inbox', 1, sorted='landlord', reason='Sorted by landlord',
                          author='Thorsten Schick <t@landlord.example>', service='gmail'),
                   record('morning_attention.x.people', 2, 0.9, title='Lead <story>', text='Its opening text.',
                          published='2026-12-04T06:15:00+00:00', scores={'relevance': 0.93, 'best_interest': 'ai_strategy'}),
                   record('morning_attention.x.people', 3, 0.5, text='Second story teaser.', published='2026-12-03T08:00:00Z'),
                   record('morning_attention.x.agent-search', 4, engagement={'stars': 1200}, text='A tool.', service='github',
                          title='o/tool', image='https://opengraph.githubassets.com/1/o/tool', url='https://github.com/o/tool'),
                   record('morning_attention.x.following', 5, engagement={'likes': 42}, service='youtube',
                          image='https://i.ytimg.com/vi/x/hq.jpg'),
                   record('morning_attention.web.inspiring-posts', 6, text='A brief.')]
        html = views.build(paper, records, [{'reason': 'Weak match', 'count': 7}], now=now, run='r1')['html']
        page = html.split('<script type="application/json"')[0]  # the head script only sets the theme
        self.assertEqual(len(re.findall(r'<article class="story', page)), 6)
        self.assertIn('<aside class="rail attention"', page)  # what needs you sits beside the lead
        self.assertIn('Landlord</p>', page)
        self.assertIn('<p class="byline">Thorsten Schick</p>', page)  # the sender without the address
        self.assertNotIn('t@landlord.example', page)
        self.assertIn('<article class="story lead"', page)
        self.assertIn('Lead &lt;story&gt;', page)
        self.assertIn('AI Strategy', page)
        self.assertIn('<p class="dek">Its opening text.</p>', page)
        self.assertIn('People · 3 h ago', page)
        self.assertIn('Yesterday', page)
        self.assertIn('GitHub · o/tool · 1,200 stars', page)
        self.assertNotIn('opengraph.githubassets.com', page)  # a repository shows its owner, not a card of its text
        self.assertIn('<figure class="pic avatar"><img src="https://avatars.githubusercontent.com/o?s=160"', page)
        self.assertIn('<section class="sec screen"', page)  # the videos become a band of stills
        self.assertIn('<figure class="pic frame"><img src="https://i.ytimg.com/vi/x/hq.jpg"', page)
        self.assertLess(page.index('class="sec screen"'), page.index('id="s-agent-search"'))  # high on the page
        self.assertIn('<div class="pair solo">', page)  # the half section left without a partner
        self.assertIn('class="theme"', page)
        self.assertIn('<div class="briefs">', page)
        self.assertIn('held back today: 7', page)
        self.assertIn('Morning edition', page)
        self.assertIn('data-feedback="comment" data-key="kmorning_attention.x.people2"', page)
        self.assertIn('@font-face{font-family:"Newsreader"', html)
        for name in ('$edition', '$fonts', '$edition_name'):
            self.assertNotIn(name, html)

    def test_an_empty_page_says_so(self):
        self.assertIn('Nothing new worth your time.', views.render(VIEW, []))


if __name__ == '__main__':
    unittest.main()
