"""The standard-library schema checks: what they refuse, and that they agree with jsonschema."""
import copy
import json
import ssl
import unittest
from unittest import mock

from helpers import ROOT, common
import validation

try:
    import jsonschema
    from referencing import Registry, Resource
except ImportError:
    jsonschema = None

KINDS = {'contracts': 'contract', 'views': 'view', 'runs': 'run'}
WRONG = [None, True, False, 0, 1, 1.0, 0.5, -1, 10 ** 6, '', ' ', 'x', 'A b', 'every_post', 'a\n', 'x' * 30000,
         [], ['x'], ['x', 'x'], [1, True], {}, {'x': 1}, {'threshold': 0.5}, {'threshold': 0.5, 'top': 2}]


def documents():
    for folder, kind in KINDS.items():
        for path in sorted((ROOT / 'examples' / folder).glob('*.json')):
            yield kind + '.schema.json', json.loads(path.read_text())
    yield 'contract.schema.json', json.loads((ROOT / 'templates/contract.json').read_text())
    for pattern, kind in (('sources/*.json', 'source'), ('presets/*/preset.json', 'preset'),
                          ('presets/classifiers.json', 'classifiers')):
        for path in sorted(ROOT.glob(pattern)):
            yield kind + '.schema.json', json.loads(path.read_text())
    yield 'interfaces.schema.json', json.loads((ROOT / 'interfaces/catalog.json').read_text())
    yield 'interface.schema.json', json.loads((ROOT / 'interfaces/runtime/starter/interface.json').read_text())
    for path in sorted(ROOT.rglob('themes/*.json')):
        yield 'theme.schema.json', json.loads(path.read_text())


def places(value, path=()):
    yield path
    for key, child in (value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()):
        yield from places(child, (*path, key))


def variants(document):
    """The document with one place replaced, removed or given an extra field."""
    for path in places(document):
        for wrong in WRONG if path else ():
            changed = copy.deepcopy(document)
            parent = changed
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = wrong
            yield changed
        changed = copy.deepcopy(document)
        target = changed
        for key in path[:-1]:
            target = target[key]
        if path:
            spot = target[path[-1]]
            if isinstance(spot, dict):
                spot['Not allowed'] = 1
                yield copy.deepcopy(changed)
            del target[path[-1]]
            yield changed


class ValidationTests(unittest.TestCase):
    def test_every_bundled_schema_uses_supported_keywords(self):
        def walk(schema, where):
            if isinstance(schema, bool):
                return
            self.assertLessEqual(schema.keys(), validation.KEYWORDS, where)
            if '$ref' in schema:
                validation.resolve(schema['$ref'], where)
            for key in ('properties', '$defs'):
                for child in schema.get(key, {}).values():
                    walk(child, where)
            for key in ('items', 'additionalProperties', 'propertyNames', 'not', 'if', 'then'):
                if key in schema:
                    walk(schema[key], where)
            for key in ('allOf', 'anyOf', 'oneOf'):
                for child in schema.get(key, ()):
                    walk(child, where)
        for path in validation.SCHEMAS.glob('*.schema.json'):
            walk(json.loads(path.read_text()), path.name)

    def test_unknown_keyword_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'unsupported schema keywords: multipleOf'):
            list(validation.errors(3, {'multipleOf': 2}, 'x'))

    def test_bundled_documents_pass(self):
        seen = set()
        for schema, document in documents():
            seen.add(schema)
            self.assertIs(validation.validate(document, schema), document)
        self.assertEqual(seen, {p.name for p in validation.SCHEMAS.glob('*.schema.json')})

    def test_errors_name_the_place(self):
        document = json.loads((ROOT / 'templates/contract.json').read_text())
        for change, expected in (
                (lambda d: d.update(revision=True), "contract.schema.json/revision: True is not of type 'integer'"),
                (lambda d: d.pop('memory'), "contract.schema.json/: 'memory' is a required property"),
                (lambda d: d['coverage_threads']['feeds'].update(extra=1),
                 "contract.schema.json/coverage_threads/feeds: 'extra' is not an allowed property"),
                (lambda d: d['coverage_threads']['feeds']['lists']['reading']['keep'].update(threshold=2),
                 'contract.schema.json/coverage_threads/feeds/lists/reading/keep/threshold: '
                 '2 is greater than the maximum of 1')):
            changed = copy.deepcopy(document)
            change(changed)
            with self.assertRaises(ValueError) as caught:
                validation.validate(changed, 'contract.schema.json')
            self.assertEqual(str(caught.exception), expected)

    @unittest.skipUnless(jsonschema, 'needs requirements-dev.txt')
    def test_agrees_with_jsonschema(self):
        paths = list(validation.SCHEMAS.glob('*.schema.json'))
        registry = Registry().with_resources(
            (p.as_uri(), Resource.from_contents(json.loads(p.read_text()))) for p in paths)
        reference = {p.name: jsonschema.Draft202012Validator({'$ref': p.as_uri()}, registry=registry) for p in paths}
        accepted = refused = 0
        for schema, document in documents():
            for variant in variants(document):
                valid = reference[schema].is_valid(variant)
                accepted, refused = accepted + valid, refused + (not valid)
                if validation.passes(variant, validation.load(schema), schema) != valid:
                    self.fail(f'{schema}: jsonschema says {valid} for {json.dumps(variant)[:2000]}')
        self.assertGreater(min(accepted, refused), 100)


class CertificateTests(unittest.TestCase):
    def test_a_python_without_certificates_uses_the_system_bundle(self):
        empty = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        paths = mock.Mock(capath=None)
        with mock.patch.object(common.ssl, 'create_default_context', return_value=empty), \
                mock.patch.object(common.ssl, 'get_default_verify_paths', return_value=paths):
            with mock.patch.object(common, 'SYSTEM_ROOTS', '/nonexistent/cert.pem'):
                with self.assertRaisesRegex(ValueError, 'SSL_CERT_FILE'):
                    common.tls_context()
            if common.Path(common.SYSTEM_ROOTS).is_file():
                self.assertGreater(common.tls_context().cert_store_stats()['x509_ca'], 0)


if __name__ == '__main__':
    unittest.main()
