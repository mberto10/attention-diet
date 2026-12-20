"""Validates documents against schemas/ with the standard library only; not a separate command-line helper.

It covers the JSON Schema 2020-12 keywords the bundled schemas use and refuses any other keyword, so a
schema can never ask for a check that is silently skipped. tests/test_validation.py compares it with jsonschema."""
from functools import lru_cache
import json
from pathlib import Path
import re

SCHEMAS = Path(__file__).resolve().parents[1] / 'schemas'
NOTES = {'$schema', '$id', '$defs', 'title', 'description'}
TYPES = {'object': dict, 'array': list, 'string': str, 'boolean': bool}


class Invalid(Exception):
    def __init__(self, path, message):
        super().__init__(message)
        self.path, self.message = path, message


@lru_cache(maxsize=None)
def load(name):
    path = SCHEMAS / name
    if path.parent != SCHEMAS or not path.is_file():
        raise ValueError('Unknown bundled schema: ' + name)
    return json.loads(path.read_text())


def resolve(ref, name):
    """The schema a local $ref names, and the file it lives in. Never the network."""
    file, _, pointer = ref.partition('#')
    name = file or name
    schema = load(name)
    for part in pointer.split('/')[1:]:
        schema = schema[part.replace('~1', '/').replace('~0', '~')]
    return schema, name


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_type(value, kind):
    if kind == 'number':
        return is_number(value)
    if kind == 'integer':
        return is_number(value) and (isinstance(value, int) or value.is_integer())
    return isinstance(value, TYPES[kind])


def same(a, b):
    """JSON equality: 1 equals 1.0, but true is not 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return a == b


def passes(value, schema, name):
    return next(errors(value, schema, name), None) is None


# Keyword checks by the kind of value they apply to: (test that must hold, message).
NUMBER = {
    'minimum': (lambda v, n: not v < n, 'is less than the minimum of {}'),
    'maximum': (lambda v, n: not v > n, 'is greater than the maximum of {}'),
    'exclusiveMinimum': (lambda v, n: not v <= n, 'must be greater than {}'),
}
STRING = {
    'minLength': (lambda v, n: len(v) >= n, 'is shorter than {} characters'),
    'maxLength': (lambda v, n: len(v) <= n, 'is longer than {} characters'),
    'pattern': (lambda v, p: re.search(p, v), 'does not match {!r}'),
}
ARRAY = {
    'minItems': (lambda v, n: len(v) >= n, 'has fewer than {} items'),
    'maxItems': (lambda v, n: len(v) <= n, 'has more than {} items'),
    'uniqueItems': (lambda v, on: not on or not any(same(a, b) for i, a in enumerate(v) for b in v[:i]),
                    'has repeated items'),
}
OBJECT = {
    'minProperties': (lambda v, n: len(v) >= n, 'has fewer than {} entries'),
    'maxProperties': (lambda v, n: len(v) <= n, 'has more than {} entries'),
}
KEYWORDS = {*NOTES, *NUMBER, *STRING, *ARRAY, *OBJECT, '$ref', 'type', 'const', 'enum', 'items', 'required', 'properties',
            'additionalProperties', 'propertyNames', 'allOf', 'anyOf', 'oneOf', 'not', 'if', 'then'}


def errors(value, schema, name, path=()):
    """Every way value breaks schema, outermost first."""
    if isinstance(schema, bool):
        if not schema:
            yield Invalid(path, f'{value!r} is not allowed')
        return
    unknown = schema.keys() - KEYWORDS
    if unknown:
        raise ValueError(f'{name} uses unsupported schema keywords: ' + ', '.join(sorted(unknown)))
    if '$ref' in schema:
        target, file = resolve(schema['$ref'], name)
        yield from errors(value, target, file, path)
    if 'type' in schema and not is_type(value, schema['type']):
        yield Invalid(path, f'{value!r} is not of type {schema["type"]!r}')
    if 'const' in schema and not same(value, schema['const']):
        yield Invalid(path, f'{schema["const"]!r} was expected, not {value!r}')
    if 'enum' in schema and not any(same(value, option) for option in schema['enum']):
        yield Invalid(path, f'{value!r} is not one of {schema["enum"]!r}')
    limits = (NUMBER if is_number(value) else STRING if isinstance(value, str) else ARRAY if isinstance(value, list)
              else OBJECT if isinstance(value, dict) else {})
    for keyword, (holds, message) in limits.items():
        if keyword in schema and not holds(value, schema[keyword]):
            yield Invalid(path, f'{value!r} ' + message.format(schema[keyword]))
    if isinstance(value, list) and 'items' in schema:
        for i, item in enumerate(value):
            yield from errors(item, schema['items'], name, (*path, i))
    if isinstance(value, dict):
        yield from object_errors(value, schema, name, path)
    for part in schema.get('allOf', ()):
        yield from errors(value, part, name, path)
    for keyword in ('anyOf', 'oneOf'):
        if keyword in schema:
            found = [list(errors(value, part, name, path)) for part in schema[keyword]]
            fits = sum(not f for f in found)
            if not fits:
                yield closest(found)
            elif fits > 1 and keyword == 'oneOf':
                yield Invalid(path, f'{value!r} fits more than one of the allowed forms')
    if 'not' in schema and passes(value, schema['not'], name):
        yield Invalid(path, f'{value!r} combines fields that exclude each other')
    if 'if' in schema and 'then' in schema and passes(value, schema['if'], name):
        yield from errors(value, schema['then'], name, path)


def object_errors(value, schema, name, path):
    for key in schema.get('required', ()):
        if key not in value:
            yield Invalid(path, f'{key!r} is a required property')
    if 'propertyNames' in schema:
        for key in value:
            yield from errors(key, schema['propertyNames'], name, path)
    known = schema.get('properties', {})
    for key in known.keys() & value.keys():
        yield from errors(value[key], known[key], name, (*path, key))
    extra = schema.get('additionalProperties', True)
    for key in value.keys() - known.keys():
        if extra is False:
            yield Invalid(path, f'{key!r} is not an allowed property')
        else:
            yield from errors(value[key], extra, name, (*path, key))


def closest(found):
    """The error of the alternative that fits best: fewest errors, then the one deepest inside the value."""
    return min(found, key=lambda f: (len(f), -len(f[0].path)))[0]


def validate(value, name):
    """Return value, or raise ValueError naming the place that breaks the bundled schema."""
    first = min(errors(value, load(name), name), key=lambda e: (len(e.path), str(e.path), e.message), default=None)
    if first:
        raise ValueError(f'{name}/{"/".join(map(str, first.path))}: {first.message}')
    return value
