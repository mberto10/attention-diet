"""Traces, feedback pages, labels and calibration. No network."""
import json
from pathlib import Path
import unittest

from helpers import NOW, Homes, classify, common, contract_api, decider, example, pipeline, post, treg_runner, views
import calibrate
import feed_preview
import labels as labels_cli
import traces

FEEDBACK_VIEW = {'schema': 'attention-view/2.0', 'id': 'labelled', 'template': 'custom', 'template_path': 'plugin:feedback-html',
                 'target': 'html', 'feedback': {'enabled': True, 'held_per_list': 2},
                 'sections': [{'from': 'xonly.x.search', 'label': 'Search'}]}


def xonly(keep=None, traced=True):
    contract = example('contracts/morning_attention.json')
    contract['id'] = 'xonly'
    contract['memory']['traces'] = traced
    contract['coverage_threads'] = {'x': {'source': 'x-treg', 'lists': {'search': {
        'fetch': {'query': 'agents', 'max': 30}, 'classify': 'agent-builders', 'keep': keep or {'top': 2}}}}}
    return contract


TEXTS = ['agent memory paper with numbers', 'agent workflow I built, results inside', 'ROADMAP hype thread on agents',
         'agent course funnel giveaway', 'sourdough at home', 'agent tips list']


class FeedbackRun(Homes):
    def setUp(self):
        super().setUp()
        self.contract = self.install('contract', xonly())
        self.runner = treg_runner({'agents': [post(f'a{i}', i, text=t) for i, t in enumerate(TEXTS)]})
        self.http = decider({'memory paper': 0.95, 'I built': 0.9, 'ROADMAP': 0.93, 'tips list': 0.6, 'course': 0.8},
                            excluded=('giveaway',))

    def run_once(self, view=FEEDBACK_VIEW, now=NOW):
        common.write_json(contract_api.path_for('view', view['id']), view)
        state = pipeline.new_state(contract_ids=['xonly'], view_id=view['id'], now=now)
        pipeline.collect(state, runner=self.runner, http=self.http, now=now)
        result = pipeline.render(state, http=self.http, now=now)
        pipeline.save(state)
        return state, result


class CollectTests(FeedbackRun):
    def test_exports_in_downloads_are_imported_once_and_moved_out(self):
        import os
        view = dict(FEEDBACK_VIEW, id='paper', template_path='plugin:newspaper')
        state, _ = self.run_once(view)
        html = Path(state['out']).read_text()
        self.assertIn('class="tune" data-feedback="export" hidden>Tune preferences</button>', html)
        self.assertLess(html.index('class="tune"'), html.index('class="nameplate"') + 400)  # in the masthead, at the top
        downloads = self.state.parent / 'downloads'
        downloads.mkdir()
        os.environ['ATTENTION_DIET_DOWNLOADS'] = str(downloads)
        self.addCleanup(os.environ.pop, 'ATTENTION_DIET_DOWNLOADS', None)
        row = state['page'][0]
        export = {'schema': 'attention-labels/1', 'view': 'paper', 'run': row['run'],
                  'labels': [dict(row, label='dislike', comment='hype')]}
        (downloads / f'labels-{row["run"]}.json').write_text(json.dumps(export))
        (downloads / 'labels-other.json').write_text(json.dumps({'something': 'else'}))  # not an export: left alone
        (downloads / 'labels-broken.json').write_text(json.dumps(dict(export, labels=[{'key': 'nope', 'label': 'like', 'list': 'xonly.x.search'}])))
        result = labels_cli.collect()
        self.assertEqual((result['labels'], result['files']), (1, [f'labels-{row["run"]}.json']))
        self.assertEqual([e['file'] for e in result['errors']], ['labels-broken.json'])
        self.assertEqual(traces.labels(self.contract)[(row['list'], row['key'])]['comment'], 'hype')
        self.assertEqual(sorted(p.name for p in downloads.iterdir()), ['labels-broken.json', 'labels-other.json'])
        self.assertEqual(len(list((common.state_home() / 'labels' / 'imported').iterdir())), 1)
        self.assertEqual(labels_cli.collect()['labels'], 0)  # nothing imported twice


class TraceTests(FeedbackRun):
    def test_render_traces_every_judged_item_with_the_classifier_as_asked(self):
        state, result = self.run_once()
        self.assertEqual(result['traces']['xonly']['added'], 6)
        rows = traces.load(self.contract)
        self.assertEqual({r['run'] for r in rows}, {Path(state['dir']).name})
        version = traces.classifier_versions(self.contract)[rows[0]['classifier_version']]
        self.assertEqual(version['classifier']['model'], 'typesafe/jev-1.16')
        self.assertTrue(all(r['answers'] for r in rows))
        self.assertEqual(sum(r['shown'] for r in rows), 4)  # two kept and two held back for labelling

    def test_items_shown_below_the_cut_are_remembered_and_not_shown_again(self):
        state, result = self.run_once()
        below = {r['key'] for r in pipeline.borderline_records(state, 2)}
        self.assertEqual(len(below), 2)
        self.assertEqual(result['memory']['xonly']['added'], 4)
        again = pipeline.new_state(contract_ids=['xonly'], view_id=FEEDBACK_VIEW['id'], now=NOW)
        pipeline.collect(again, runner=self.runner, http=self.http, now=NOW)
        offered = {r['key'] for r in pipeline.kept_records(again)} | {r['key'] for r in pipeline.borderline_records(again, 2)}
        self.assertFalse(offered & below)

    def test_no_traces_without_the_flag_or_in_a_test_run(self):
        self.contract = self.install('contract', xonly(traced=False))
        _, result = self.run_once()
        self.assertNotIn('traces', result)
        self.contract = self.install('contract', xonly())
        preview = pipeline.new_state(contract_ids=['xonly'], test=True, now=NOW)
        pipeline.collect(preview, runner=self.runner, http=self.http, now=NOW)
        self.assertNotIn('traces', pipeline.render(preview, http=self.http, now=NOW))


class PageTests(FeedbackRun):
    def test_the_feedback_page_numbers_items_and_holds_its_data_safely(self):
        state, result = self.run_once()
        html = Path(result['out']).read_text()
        block = html.split('id="attention-data">', 1)[1].split('</script>', 1)[0]
        data = json.loads(block)
        self.assertEqual([i['n'] for s in data['sections'] for i in s['items']], [1, 2])
        self.assertEqual([i['n'] for i in data['held_back']], [3, 4])
        self.assertNotIn('<', block)
        self.assertIn('data-feedback="export"', html)
        self.assertEqual(state['page'][2]['key'], data['held_back'][0]['key'])

    def test_a_custom_template_without_the_hooks_is_refused(self):
        bare = self.home / 'views' / 'bare.html'
        bare.parent.mkdir(parents=True, exist_ok=True)
        bare.write_text('<html>$title $data <button data-feedback="like">+</button></html>')
        view = dict(FEEDBACK_VIEW, id='bare', template_path='bare.html')
        missing = views.check_template(view)
        self.assertIn('data-feedback="dislike"', missing)
        self.assertIn('data-feedback="export"', missing)
        with self.assertRaisesRegex(ValueError, 'missing'):
            contract_api.check('view', view)
        self.assertEqual(views.check_template(dict(view, template_path='plugin:feedback-artifact', target='artifact')), [])

    def test_the_feed_template_publishes_as_an_artifact_with_one_run_in_ranked_order(self):
        contract_api.check('view', example('views/feed-artifact.json'))
        view = dict(FEEDBACK_VIEW, id='feed-art', template_path='plugin:feed', target='artifact')
        self.assertEqual(views.check_template(view), [])
        state, result = self.run_once(view)
        html = Path(result['out']).read_text()
        self.assertIn('claude.use("db")', html)
        self.assertEqual(result['publish']['capabilities'], {'db': {}})
        block = json.loads(html.split('id="attention-data">', 1)[1].split('</script>', 1)[0])
        self.assertEqual(block['host'], {'labels': 'db', 'states': False, 'refresh': False, 'last_checked': block['generated']})
        run = Path(state['dir']).name
        self.assertEqual([(i['title'], i['run'], i['needs_you']) for i in block['feed']],
                         [('agent memory paper with numbers', run, False), ('ROADMAP hype thread on agents', run, False)])
        self.assertEqual({i['key'] for i in block['feed']}, {i['key'] for s in block['sections'] for i in s['items']})
        self.assertNotIn('token', block['host'])

    def test_an_artifact_view_asks_to_be_published_to_the_same_page(self):
        view = dict(FEEDBACK_VIEW, id='art', template_path='plugin:feedback-artifact', target='artifact')
        state, result = self.run_once(view)
        self.assertEqual(result['publish'], {'target': 'artifact', 'file': result['out'], 'capabilities': {'db': {}}, 'url': None})
        pipeline.published('art', 'https://claude.ai/artifact/abc')
        _, again = self.run_once(view, now=NOW + 3600)
        self.assertEqual(again['publish']['url'], 'https://claude.ai/artifact/abc')


class LabelTests(FeedbackRun):
    def test_labels_by_page_number_by_key_and_from_exports(self):
        state, _ = self.run_once()
        given = labels_cli.normalize_rows({'labels': [{'n': 1, 'label': 'like'}, {'n': 3, 'label': 'dislike', 'comment': 'hype'}]})
        rows = labels_cli.from_page_numbers(state['dir'], given)
        labels_cli.add(rows)
        export = {'schema': 'attention-labels/1', 'labels': [dict(state['page'][1], label='dislike', comment='old news')]}
        labels_cli.add(labels_cli.normalize_rows(export))
        db_rows = [{'id': 'x', 'data': dict(state['page'][0], label='dislike')}]  # a later change of mind wins
        labels_cli.add(labels_cli.normalize_rows(db_rows))
        latest = traces.labels(self.contract)
        self.assertEqual(sorted(r['label'] for r in latest.values()), ['dislike', 'dislike', 'dislike'])
        self.assertEqual(labels_cli.show(self.contract)['xonly.x.search'], {'traced': 6, 'like': 0, 'dislike': 3, 'comments': 2})
        with self.assertRaisesRegex(ValueError, 'No trace'):
            traces.add_labels(self.contract, [{'key': 'nope', 'label': 'like'}])
        with self.assertRaisesRegex(ValueError, 'like, dislike or clear'):
            traces.add_labels(self.contract, [{'key': state['page'][0]['key'], 'label': 'meh'}])
        traces.add_labels(self.contract, [dict(state['page'][0], label='clear')])  # withdrawn: the item has no label
        self.assertEqual(labels_cli.show(self.contract)['xonly.x.search'], {'traced': 6, 'like': 0, 'dislike': 2, 'comments': 2})


class CalibrateTests(FeedbackRun):
    def label(self, state, verdicts):
        by_text = {}
        for entry in state['lists'].values():
            for r in entry['records']:
                by_text[r['text']] = r['key']
        traces.add_labels(self.contract, [{'key': by_text[t], 'label': v} for t, v in verdicts.items()])

    def test_report_finds_the_wrong_items_and_proposes_no_rule_from_a_few_labels(self):
        state, _ = self.run_once()
        self.label(state, {'ROADMAP hype thread on agents': 'dislike', 'agent memory paper with numbers': 'like',
                           'agent workflow I built, results inside': 'like', 'agent tips list': 'dislike'})
        report = calibrate.report(self.contract, 'xonly.x.search')
        self.assertEqual(report['labels'], {'like': 2, 'dislike': 2})
        self.assertEqual(report['agreement_now'], 0.5)  # the hype thread outranked the workflow post
        self.assertEqual(sorted(w['text'] for w in report['wrong']),
                         ['ROADMAP hype thread on agents', 'agent workflow I built, results inside'])
        self.assertIn('agent-workflows', report['question_means'])
        self.assertTrue(report['few_labels'])
        self.assertEqual(report['better_keep_rules'], [])  # top 1 would fit these four better; four labels cannot show that
        self.assertEqual(report['keep_rule_check']['status'], 'too_few_labels')

    def test_a_brief_gives_an_agent_the_stream_and_the_contract_in_one_read(self):
        import brief
        state, _ = self.run_once()
        self.label(state, {'ROADMAP hype thread on agents': 'dislike', 'agent memory paper with numbers': 'like',
                           'agent workflow I built, results inside': 'like', 'agent tips list': 'dislike'})
        text = brief.stream_brief(self.contract, 'xonly.x.search')
        for expected in ('2 liked, 2 disliked', 'agrees with 50% of 4 labels', 'Too few labels to recommend a keep rule',
                         'disliked but kept · ', 'ROADMAP hype thread on agents', 'liked but dropped · ',
                         '## Latest run', 'Dropped, nearest first:', 'calibrate.py rejudge --contract xonly --list xonly.x.search --proposal P'):
            self.assertIn(expected, text)
        whole = brief.contract_brief(self.contract)
        spec = self.contract['coverage_threads']['x']['lists']['search']
        for expected in (f'digest {common.digest(self.contract)}', '`/coverage_threads/x/lists/search/keep`',
                         f'`/classifiers/{spec["classify"]}/interests/0`', 'judges: x.search',
                         f'prepare --id xonly --expected-digest {common.digest(self.contract)}'):
            self.assertIn(expected, whole)
        # every path the brief names exists in the contract, so a patch built from it applies
        import re
        for path in set(re.findall(r'`(/(?:coverage_threads|classifiers)/[^`]+)`', whole)) - {'/coverage_threads/SOURCE/lists/STREAM'}:
            node = self.contract
            for step in path.strip('/').split('/'):
                if isinstance(node, list) or step in node:
                    node = node[int(step)] if isinstance(node, list) else node[step]
                else:
                    self.assertEqual(step, 'exclude', path)  # the one path named before it exists

    def test_report_replays_the_installed_rule_and_sets_outdated_labels_aside(self):
        state, _ = self.run_once()
        self.label(state, {'ROADMAP hype thread on agents': 'dislike', 'agent memory paper with numbers': 'like'})
        self.assertEqual(calibrate.report(self.contract, 'xonly.x.search')['agreement_now'], 0.5)
        tighter = json.loads(json.dumps(self.contract))
        tighter['coverage_threads']['x']['lists']['search']['keep'] = {'top': 1}
        report = calibrate.report(tighter, 'xonly.x.search')  # the run kept two; the rule installed now keeps one
        self.assertEqual((report['agreement_now'], report['wrong']), (1.0, []))
        reworded = json.loads(json.dumps(self.contract))
        reworded['classifiers']['agent-builders']['exclude'].append('Roadmaps')
        report = calibrate.report(reworded, 'xonly.x.search')  # the stored answers are to other questions
        self.assertEqual((report['agreement_now'], report['compared_labels'], report['outdated_labels']), (None, 0, 2))

    def test_every_post_has_a_report_and_brief_without_a_classifier(self):
        import brief
        spec = self.contract['coverage_threads']['x']['lists']['search']
        del spec['classify']
        spec['keep'] = 'every_post'
        self.install('contract', self.contract)
        state, _ = self.run_once()
        self.label(state, {TEXTS[0]: 'like'})
        report = calibrate.report(self.contract, 'xonly.x.search')
        self.assertEqual((report['agreement_now'], report['better_keep_rules']), (1.0, []))
        self.assertIsNone(report['keep_rule_check'])
        self.assertIn('every_post', brief.stream_brief(self.contract, 'xonly.x.search'))

    def test_a_failed_rejudge_cannot_improve_agreement_or_report_flips(self):
        state, _ = self.run_once()
        self.label(state, {TEXTS[0]: 'dislike', TEXTS[2]: 'dislike'})

        def empty(url, key_env, body):
            return {'model': body['model'], 'answers': {}}

        result = calibrate.rejudge(self.contract, 'xonly.x.search', http=empty)
        self.assertEqual((result['agreement_before'], result['agreement_after'], result['flips']), (None, None, []))
        self.assertEqual((result['compared_labels'], result['unanswered']), (0, len(TEXTS)))
        self.assertTrue(result['errors'])

    def test_partial_rejudge_pairs_threshold_answers_and_skips_incomplete_rankings(self):
        state, _ = self.run_once()
        self.label(state, {TEXTS[0]: 'like', TEXTS[2]: 'dislike'})

        def partial(url, key, body):
            reply = self.http(url, key, body)
            if body['state']['item']['text'] == TEXTS[2]:
                reply['answers'] = {}
            return reply

        result = calibrate.rejudge(self.contract, 'xonly.x.search', http=partial)
        self.assertEqual((result['unanswered'], result['compared_labels']), (1, 0))
        self.contract['coverage_threads']['x']['lists']['search']['keep'] = {'threshold': 0.7}
        result = calibrate.rejudge(self.contract, 'xonly.x.search', http=partial)
        self.assertEqual((result['unanswered'], result['compared_labels']), (1, 1))
        self.assertEqual((result['agreement_before'], result['agreement_after'], result['flips']), (1.0, 1.0, []))

    def test_unanswered_traces_do_not_count_as_correct_rejections(self):
        self.http = lambda url, key, body: {'model': body['model'], 'answers': {}}
        state, _ = self.run_once()
        self.label(state, {TEXTS[0]: 'dislike'})
        report = calibrate.report(self.contract, 'xonly.x.search')
        self.assertEqual((report['agreement_now'], report['compared_labels'], report['unanswered_labels']), (None, 0, 1))
        self.assertEqual(report['outdated_labels'], 0)

    def test_rejudge_shows_the_model_what_the_run_showed_it(self):
        state, _ = self.run_once()
        self.label(state, {'agent memory paper with numbers': 'like'})
        path = traces.folder(self.contract) / 'traces.jsonl'
        rows = [dict(json.loads(line), engagement={'likes': 7}) for line in path.read_text().splitlines()]
        path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
        http = decider({'memory paper': 0.95, 'I built': 0.9, 'ROADMAP': 0.93, 'tips list': 0.6, 'course': 0.8},
                       excluded=('giveaway',))
        result = calibrate.rejudge(self.contract, 'xonly.x.search', http=http)
        self.assertEqual([b['state']['item'].get('engagement') for b in http.sent], [{'likes': 7}] * len(rows))
        self.assertEqual((result['flips'], result['outdated_answers']), ([], 0))

    def test_rejudge_with_a_proposed_exclusion_shows_what_flips(self):
        state, _ = self.run_once()
        self.label(state, {'ROADMAP hype thread on agents': 'dislike', 'agent workflow I built, results inside': 'like'})
        proposed = json.loads(json.dumps(self.contract))
        proposed['classifiers']['agent-builders']['exclude'].append('Roadmaps and hype threads without a result of their own')
        proposed['revision'] += 1
        sharper = decider({'memory paper': 0.95, 'I built': 0.9, 'ROADMAP': 0.93, 'tips list': 0.6, 'course': 0.8},
                          excluded=('giveaway', 'ROADMAP'))
        result = calibrate.rejudge(self.contract, 'xonly.x.search', proposed, http=sharper)
        self.assertEqual((result['agreement_before'], result['agreement_after']), (0.0, 1.0))
        # the same change as a prepared proposal: nothing is written by hand, and nothing is installed
        import argparse
        import proposals
        prop = proposals.prepare({'reason': 'From 2 labels: drop roadmap threads', 'patch': [
            {'op': 'add', 'path': '/classifiers/agent-builders/exclude/-',
             'value': 'Roadmaps and hype threads without a result of their own'}]}, 'xonly',
            expected_digest=common.digest(self.contract))
        target = calibrate.proposed_contract(argparse.Namespace(file=None, proposal=prop['proposal']))
        again = calibrate.rejudge(self.contract, 'xonly.x.search', target, http=sharper)
        self.assertEqual((again['agreement_before'], again['agreement_after']), (0.0, 1.0))
        self.assertEqual(contract_api.load('contract', 'xonly')['revision'], self.contract['revision'])
        flipped = {f['text']: (f['before'], f['after']) for f in result['flips']}
        self.assertEqual(flipped['ROADMAP hype thread on agents'], (True, False))
        self.assertEqual(flipped['agent workflow I built, results inside'], (False, True))


class KeepRuleCheckTests(unittest.TestCase):
    def check(self, runs, per_run=((0.9, 'like'), (0.75, 'dislike')), late=None):
        rows, scored, labels = [], [], []
        for run in range(runs):
            pairs = late if late and run >= runs * 0.6 else per_run
            for n, (relevance, side) in enumerate(pairs):
                key = f'{run}-{n}'
                rows.append({'run': f'run-{run:02}', 'key': key})
                scored.append({'relevance': relevance, 'rank': relevance, 'best_interest': 't', 'excluded_by': [], 'evidence': None})
                labels.append({'run': f'run-{run:02}', 'key': key, 'label': side})
        return calibrate.check_keep_rules({'threshold': 0.7}, rows, scored, labels, None)

    def test_a_rule_is_chosen_on_earlier_labels_and_confirmed_on_later_ones(self):
        better, check = self.check(10)
        self.assertEqual(check['status'], 'confirmed')
        self.assertEqual((check['train'], check['held_out'], check['split_by']), (14, 6, 'runs'))
        self.assertEqual(better, [{'keep': {'threshold': 0.8}, 'train_before': 0.5, 'train_after': 1.0,  # the smallest change
                                   'held_out_before': 0.5, 'held_out_after': 1.0}])

    def test_a_rule_the_later_labels_contradict_is_not_proposed(self):
        better, check = self.check(10, late=((0.75, 'like'), (0.6, 'dislike')))
        self.assertEqual((better, check['status']), ([], 'not_confirmed'))
        self.assertLess(check['tried']['held_out_after'], check['tried']['held_out_before'])

    def test_thin_or_one_sided_labels_propose_nothing(self):
        self.assertEqual(self.check(9)[1]['status'], 'too_few_labels')
        self.assertEqual(self.check(10, per_run=((0.9, 'like'), (0.8, 'like')))[1]['status'], 'one_sided_labels')


class EssentialTests(unittest.TestCase):
    def test_only_the_reader_says_what_is_essential(self):
        self.assertFalse(feed_preview._is_essential_label({'label': 'like', 'comment': 'nice'}))
        self.assertTrue(feed_preview._is_essential_label({'label': 'like', 'comment': 'A must read'}))
        self.assertTrue(feed_preview._is_essential_label({'label': 'like', 'essential': True}))
        self.assertFalse(feed_preview._is_essential_label({'label': 'dislike', 'comment': 'not important'}))


class EvidenceFloorTests(unittest.TestCase):
    def test_min_evidence_drops_claims_before_ranking(self):
        judged = [({'identifier': 'a'}, {'relevance': 0.9, 'best_interest': 't', 'excluded_by': [], 'evidence': 0.8, 'rank': 0.98}),
                  ({'identifier': 'b'}, {'relevance': 0.8, 'best_interest': 't', 'excluded_by': [], 'evidence': 1.8, 'rank': 0.98})]
        decisions = classify.keep({'top': 1, 'min_evidence': 1.0}, judged)
        self.assertEqual([d['kept'] for d in decisions], [False, True])
        self.assertEqual(decisions[0]['held'], 'Low evidence')


if __name__ == '__main__':
    unittest.main()
