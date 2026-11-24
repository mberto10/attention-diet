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

    def test_an_empty_page_says_so(self):
        self.assertIn('Nothing new worth your time.', views.render(VIEW, []))


if __name__ == '__main__':
    unittest.main()
