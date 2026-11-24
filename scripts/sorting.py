"""Sort rules: decide some items of a list by what they say, without a decision model.

A list's `sort` is an ordered list of rules. The first rule whose match fits an item decides it:
`keep` shows it, `drop` holds it back. Items no rule matches go on to the list's classifier and keep
rule. A match names one or more fields; each named field must contain one of its words or phrases,
compared without case.
"""

FIELDS = {'from': 'author', 'subject': 'title', 'text': 'text', 'url': 'url'}


def matches(rule, item):
    """The (field, word) pairs that made the rule fit, or None when it does not."""
    hits = []
    for field, words in rule['match'].items():
        value = str(item.get(FIELDS[field]) or '').casefold()
        word = next((w for w in words if w.casefold() in value), None)
        if word is None:
            return None
        hits.append((field, word))
    return hits


def decision(rule, hits):
    because = ', '.join(f'{field} has "{word}"' for field, word in hits)
    if rule['then'] == 'keep':
        return {'kept': True, 'reason': f'Sorted by {rule["name"]}: {because}', 'sorted': rule['name']}
    return {'kept': False, 'reason': f'Sorted out by {rule["name"]}: {because}', 'held': 'Sorted out',
            'sorted': rule['name']}


def apply(rules, entries):
    """[decision or None] in input order; None means no rule matched and the model decides."""
    out = []
    for item in entries:
        found = None
        for rule in rules or ():
            hits = matches(rule, item)
            if hits is not None:
                found = decision(rule, hits)
                break
        out.append(found)
    return out
