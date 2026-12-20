"""Decision models a classifier can name: what OpenRouter offers now, and whether one answers a classifier's questions."""
import argparse
import json
import sys
import urllib.request

import classify
import contract as config
from common import require, tls_context

CATALOG_URL = 'https://openrouter.ai/api/v1/models?output_modalities=decisions'
ENDPOINT = '/api/v1/decisions'  # how the catalog names the decisions endpoint
SAMPLE = {'interests': [{'id': 'ai', 'focus': 'New AI model releases'}], 'exclude': ['Giveaways and promotions'],
          'evidence': True}
ITEMS = [  # fictional; the first fits SAMPLE, the second does not
    {'identifier': 'fits', 'title': 'Example Lab releases a new open model',
     'text': 'Example Lab released an open-weights model with benchmark results and a write-up of the method.'},
    {'identifier': 'other', 'title': 'Sourdough for beginners', 'text': 'How I bake bread on weekends.'},
]


def get_json(url):
    with urllib.request.urlopen(url, timeout=classify.TIMEOUT_SECONDS, context=tls_context()) as response:
        return json.loads(response.read())


def per_million(price):
    return round(float(price or 0) * 1_000_000, 4)


def listing(get=None):
    """Every decision model in OpenRouter's catalog, cheapest first. Needs no key."""
    rows = []
    for model in (get or get_json)(CATALOG_URL)['data']:
        if ENDPOINT not in (model.get('endpoints') or [ENDPOINT]):
            continue
        pricing = model.get('pricing') or {}
        rows.append({'id': model['id'], 'name': model.get('name'),
                     'usd_per_million_input_tokens': per_million(pricing.get('prompt')),
                     **({'usd_per_call': float(pricing['request'])} if float(pricing.get('request') or 0) else {}),
                     **({'alias': True} if model['id'].startswith('~') else {})})
    return sorted(rows, key=lambda r: (r.get('usd_per_call', 0), r['usd_per_million_input_tokens'], r['id']))


def classifier_of(contract_id, name):
    """A contract's classifier, and the content kind its questions depend on."""
    doc = config.load('contract', contract_id)
    require(name in doc['classifiers'], f'{contract_id} has no classifier {name}. It has: ' + ', '.join(doc['classifiers']))
    kinds = {config.load('source', thread['source'])['content'] for thread in doc['coverage_threads'].values()
             if any(spec.get('classify') == name for spec in thread['lists'].values())}
    return doc['classifiers'][name], 'public_posts' if 'public_posts' in kinds else next(iter(kinds), 'public_posts')


def attempt(classifier, content, http):
    judged, charged, errors = classify.judge(classifier, content, ITEMS, http, fallback=False)  # this model alone
    names = {q['name'] for q in classify.questions(classifier, content)}
    if not errors and any(s is None or names - set(s['answers']) for _, s in judged):
        errors = ['The model left a question unanswered']
    return judged, charged, errors


def test(model, classifier=None, content='public_posts', http=None):
    """Ask a model a classifier's questions about two fictional items. Nothing is saved."""
    own = classifier is not None
    classifier = {**(classifier or SAMPLE), 'model': model}
    judged, charged, errors = attempt(classifier, content, http)
    out = {'model': model, 'works': not errors}
    if errors:
        out['error'] = errors[0]
        if any(q['kind'] == 'evidence' for q in classify.questions(classifier, content)):
            plain = {k: v for k, v in classifier.items() if k != 'rubric'}
            _, more, failed = attempt({**plain, 'evidence': False}, content, http)
            charged += more
            if not failed:
                out['works_without_evidence'] = True
    elif not own:
        fits, other = (s['relevance'] for _, s in judged)
        out['relevance'] = {'fitting_item': fits, 'other_item': other}
        if fits <= other:
            out.update(works=False, error='The model did not score the fitting item above the other one')
    out['charged_usd'] = charged / 1_000_000
    return out


def main():
    parser = argparse.ArgumentParser(description='Decision models for classifiers.', prog='start.py model')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('list', help='decision models OpenRouter offers now, cheapest first')
    tester = commands.add_parser('test', help='ask a model about two fictional items (needs its key: OPENROUTER_API_KEY, or TYPESAFE_API_KEY for typesafe:MODEL)')
    tester.add_argument('model')
    tester.add_argument('--contract', help="with --classifier: ask this contract's questions")
    tester.add_argument('--classifier')
    args = parser.parse_args()
    if args.action == 'list':
        print(json.dumps(listing(), indent=2))
        return
    require(bool(args.contract) == bool(args.classifier), '--contract and --classifier go together')
    key = classify.route(args.model)[1]
    require(classify.api_key(key), f'{key} is not set (environment or {classify.key_file()})')
    result = test(args.model, *(classifier_of(args.contract, args.classifier) if args.contract else ()))
    print(json.dumps(result, indent=2))
    if not result['works']:
        sys.exit(1)
