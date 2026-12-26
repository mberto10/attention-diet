"""Proposals: the only way skills change a contract, with its history and undo.

prepare turns a patch into a proposal the reader looks at; apply installs it as a new revision,
together with what view_sync planned for the views; discard drops it. Every revision is kept:
history lists them, and undo prepares a proposal that reverses one revision while keeping
unrelated later edits. Nothing here applies without the reader's approval. contract.py is the
command line for all of it.
"""
import copy
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import PLUGIN, digest, home, nonempty, read_json, require, state_home, write_json  # noqa: E402
import contract as contract_api  # noqa: E402
import view_sync as views_of  # noqa: E402


# Proposals: the only way skills change a contract.
def proposal_path(proposal_id):
    require(isinstance(proposal_id, str) and bool(re.fullmatch('[a-f0-9]{32}', proposal_id)), 'Invalid proposal ID')
    return home() / 'proposals' / (proposal_id + '.json')


def blank(contract_id):
    base = read_json(PLUGIN / 'templates' / 'contract.json')
    base.update(id=contract_id, revision=1)
    # A profile of its own (ATTENTION_DIET_STATE) keeps its own memory; the usual one stays readable as ~.
    base['memory']['directory'] = (str(state_home() / contract_id) if os.environ.get('ATTENTION_DIET_STATE')
                                   else '~/.local/state/attention-diet/' + contract_id)
    return base


def prepare(payload, contract_id, new=False, expected_digest=None, only_views=None, section_labels=None, restore=False):
    require(isinstance(payload, dict) and set(payload) == {'reason', 'patch'} and nonempty(payload.get('reason')),
            'Supply reason (the user correction) and patch only')
    require(contract_id, '--id is required')
    if new:
        require(not contract_api.path_for('contract', contract_id).exists(), 'Contract already exists; use tune')
        require(expected_digest is None, 'A new contract has no base digest')
        base = blank(contract_id)
    else:
        base = contract_api.load('contract', contract_id)
        require(expected_digest is not None and expected_digest == digest(base),
                'Contract changed or base digest missing; resolve again before preparing')
    document = contract_api.apply_patch(base, payload['patch'])
    document['revision'] = 1 if new else base['revision'] + 1
    contract_api.check('contract', document)
    for view_id in only_views or ():
        contract_api.load('view', view_id)
    require(set(section_labels or {}) <= set(views_of.list_keys(document)), 'A label names a list the changed contract has')
    changes = [c for c in contract_api.differences(base, document) if c['path'] != '/revision'] if new else contract_api.diff(base, document)
    require(changes, 'No contract change to prepare')
    view_sync = ({'updates': [], 'omissions': [], 'conflicts': []} if new
                 else views_of.plan_view_sync(base, document, only_views=only_views, section_labels=section_labels, restore=restore))
    proposal_id = uuid.uuid4().hex
    write_json(proposal_path(proposal_id), {'contract': document, 'base_digest': None if new else digest(base),
                                            'document_digest': digest(document), 'reason': payload['reason'],
                                            'changes': changes, 'view_sync': view_sync,
                                            'only_views': list(only_views) if only_views is not None else None,
                                            'section_labels': section_labels or None, 'restore': restore})
    result = {'proposal': proposal_id, 'id': document['id'], 'revision': document['revision'],
              'changes': changes, 'installed': False}
    if any(view_sync.values()):
        result['view_sync'] = view_sync
    result['next'] = next_step(proposal_id, view_sync)
    return result


def next_step(proposal_id, view_sync):
    """What to do with a prepared proposal, said with the proposal, so no skill has to carry the cases."""
    conflicts = view_sync.get('conflicts') or []
    if any(c.get('kind') == 'empties_view' for c in conflicts):
        return ('Stop: applying would leave a view without streams. Tell the user which view; it must be edited or removed '
                f'first. `contract.py discard --proposal {proposal_id}` leaves everything as it is.')
    if conflicts:
        return ('Stop and ask the user: a view of their own names a stream this change removes (see view_sync.conflicts). '
                f'If they agree to update that view: `contract.py apply --proposal {proposal_id} --approve-conflicts`. '
                f'If not: `contract.py discard --proposal {proposal_id}`.')
    told = ' Tell them which views will not show the new stream (view_sync.omissions).' if view_sync.get('omissions') else ''
    return ('Show the user the changes in plain words, with the views that follow (view_sync.updates).' + told +
            f' Apply with `contract.py apply --proposal {proposal_id}` when they asked for this change directly; '
            f'when they asked for options, wait for their answer. `contract.py discard --proposal {proposal_id}` drops it.')


def apply_proposal(proposal_id, approve_conflicts=False):
    with contract_api.edit_lock():
        path = proposal_path(proposal_id)
        require(not path.is_symlink(), 'Proposal must be a helper-owned file')
        proposal = read_json(path)
        document = contract_api.check('contract', proposal['contract'])
        require(digest(document) == proposal['document_digest'], 'Prepared contract changed; prepare again')
        target = contract_api.path_for('contract', document['id'])
        current = read_json(target) if target.exists() else None
        current_digest = digest(current) if current is not None else None
        recovering = proposal.get('applying') is True and current_digest == proposal['document_digest']
        require(current_digest == proposal['base_digest'] or recovering,
                'Contract changed since preparation; resolve and prepare again')

        # Re-check view synchronization and validate all resulting views before writing anything.
        sync = proposal.get('view_sync') or {'updates': [], 'omissions': [], 'conflicts': []}
        views_to_write = []
        if not recovering and current is not None:
            fresh_sync = views_of.plan_view_sync(
                current, document,
                only_views=proposal.get('only_views'),
                section_labels=proposal.get('section_labels'), restore=proposal.get('restore', False),
            )
            hard = [c for c in fresh_sync['conflicts'] if not c.get('resolvable')]
            require(not hard, '; '.join(c['reason'] for c in hard))
            soft = [c for c in fresh_sync['conflicts'] if c.get('resolvable')]
            if soft and not approve_conflicts:
                reasons = '; '.join(c['reason'] for c in soft)
                raise ValueError(f'View conflict requires approval ({reasons}). Discard or apply with --approve-conflicts.')
            planned_digests = {u['view']: u['digest'] for u in sync.get('updates', [])}
            planned_digests.update({c['view']: c['digest'] for c in sync.get('conflicts', []) if c.get('digest')})
            by_view = {}
            for entry in fresh_sync['updates']:
                by_view[entry['view']] = entry['sections']
            for entry in soft:
                by_view[entry['view']] = entry['proposed_sections']
            # Reject any unreviewed view that appeared or changed between prepare and apply.
            for view_id, sections in by_view.items():
                require(view_id in planned_digests,
                        f'View {view_id} was added or changed since preparation; resolve and prepare again')
                current_view = contract_api.load('view', view_id)
                require(digest(current_view) == planned_digests[view_id],
                        f'View {view_id} changed since preparation; resolve and prepare again')
                updated_view = dict(current_view, sections=sections)
                contract_api.check('view', updated_view)
                contract_api.check_view_against(updated_view, views_of.contracts_for_view(updated_view, document))
                views_to_write.append(updated_view)
            # Also ensure no untouched installed view is left broken by this contract revision.
            written_ids = {v['id'] for v in views_to_write}
            for view_id in contract_api.listed('view'):
                if view_id in written_ids:
                    continue
                try:
                    existing_view = contract_api.load('view', view_id)
                except (ValueError, OSError):
                    continue
                if any(s['from'].startswith(document['id'] + '.') for s in existing_view['sections']):
                    contract_api.check_view_against(existing_view, views_of.contracts_for_view(existing_view, document))

        updated_views = []
        if not recovering:
            proposal['applying'] = True
            proposal['target_views'] = {v['id']: v for v in views_to_write}
            write_json(path, proposal)
            result = contract_api.install_document('contract', document)
            for updated_view in views_to_write:
                v_res = contract_api.install_document('view', updated_view)
                contract_api.log_change('view', updated_view['id'], None, proposal['reason'], v_res['changes'],
                           '<!-- attention-edit:' + proposal_id + ' -->')
                updated_views.append(updated_view['id'])
        else:
            result = {'kind': 'contract', 'id': document['id'], 'path': str(target), 'revision': document['revision']}
            for view_id, updated_view in (proposal.get('target_views') or {}).items():
                current_view = contract_api.load('view', view_id) if contract_api.path_for('view', view_id).is_file() else None
                if current_view is None or digest(current_view) != digest(updated_view):
                    v_res = contract_api.install_document('view', updated_view)
                    contract_api.log_change('view', view_id, None, proposal['reason'], v_res['changes'],
                               '<!-- attention-edit:' + proposal_id + ' -->')
                    updated_views.append(view_id)
        changelog = contract_api.log_change('contract', document['id'], document['revision'], proposal['reason'], proposal['changes'],
                               '<!-- attention-edit:' + proposal_id + ' -->')
        path.unlink()
        out = {**result, 'changes': proposal['changes'], 'changelog': str(changelog), 'proposal_removed': True}
        if updated_views:
            out['updated_views'] = updated_views
        return out


def discard_proposal(proposal_id):
    with contract_api.edit_lock():
        path = proposal_path(proposal_id)
        proposal = read_json(path)
        require(not proposal.get('applying'), 'Application started; retry apply to finish, then prepare an undo if needed')
        path.unlink()
    return {'discarded': proposal_id}


class UndoConflictError(ValueError):
    def __init__(self, message, conflicts):
        super().__init__(message)
        self.conflicts = conflicts


def load_revision(contract_id, revision):
    """Load an exact historical or current revision of a contract."""
    require(isinstance(revision, int) and not isinstance(revision, bool) and revision >= 1,
            'Revision must be a positive integer')
    current = contract_api.load('contract', contract_id)
    if revision == current['revision']:
        return current
    path = contract_api.history_dir('contract', contract_id) / f'{revision}.json'
    require(path.is_file() and not path.is_symlink(), f'No saved history for {contract_id} revision {revision}')
    doc = read_json(path)
    require(doc.get('id') == contract_id and doc.get('revision') == revision,
            f'Corrupt history file for {contract_id} revision {revision}')
    return doc


def _changelog_by_revision(contract_id):
    path = contract_api.history_dir('contract', contract_id) / 'changelog.md'
    if not path.is_file():
        return {}
    entries = {}
    pat = re.compile(r'^- (\d{4}-\d{2}-\d{2}) · revision (\d+): (.*?)(?: \(([^)]*)\))?(?: <!--.*-->)?$')
    for line in path.read_text().splitlines():
        m = pat.match(line.strip())
        if m:
            entries[int(m.group(2))] = {
                'date': m.group(1),
                'reason': m.group(3).strip(),
                'paths': [p.strip() for p in (m.group(4) or '').split(',') if p.strip()],
            }
    return entries


def history(contract_id):
    """List saved revisions of a contract with changelog notes and per-revision diffs."""
    current = contract_api.load('contract', contract_id)
    hdir = contract_api.history_dir('contract', contract_id)
    saved = {current['revision']: current}
    if hdir.is_dir():
        for p in hdir.glob('*.json'):
            if p.stem.isdigit() and not p.is_symlink():
                try:
                    doc = read_json(p)
                    rev_num = doc.get('revision')
                    if (doc.get('id') == contract_id and isinstance(rev_num, int)
                            and rev_num == int(p.stem) and rev_num != current['revision']):
                        saved[rev_num] = doc
                except (ValueError, OSError):
                    continue
    notes = _changelog_by_revision(contract_id)
    rows = []
    for rev in sorted(saved):
        entry = {'revision': rev, 'current': rev == current['revision']}
        if rev in notes:
            entry['date'] = notes[rev]['date']
            entry['reason'] = notes[rev]['reason']
            entry['paths'] = notes[rev]['paths']
        if rev >= 2 and (rev - 1) in saved:
            changes = [c for c in contract_api.differences(saved[rev - 1], saved[rev]) if c['path'] != '/revision']
            entry['changes'] = changes
            entry.setdefault('paths', list(dict.fromkeys(c['path'] for c in changes)))
            try:
                undo_plan = plan_undo(contract_id, rev)
                entry['can_undo'] = bool(undo_plan['can_undo'])
                if undo_plan['conflicts']:
                    entry['undo_conflicts'] = len(undo_plan['conflicts'])
            except ValueError:
                entry['can_undo'] = False
        else:
            entry['can_undo'] = False
        rows.append(entry)
    return {'id': contract_id, 'current_revision': current['revision'], 'digest': digest(current), 'revisions': rows}


def _same_val(a, b):
    return type(a) is type(b) and a == b


def _reverse_merge_list(before, after, current, revision, path):
    """Reverse a list change from `before -> after` onto `current`, preserving unrelated later edits
    or flagging conflicts when touched elements were modified/removed/re-added later."""
    key_of = lambda v: json.dumps(v, sort_keys=True)
    bk, ak = [key_of(v) for v in before], [key_of(v) for v in after]
    opcodes = SequenceMatcher(None, bk, ak, autojunk=False).get_opcodes()
    tags = {t for t, *_ in opcodes}
    out = copy.deepcopy(current)
    conflicts = []

    if tags <= {'equal', 'insert'}:
        # Revision only added elements: remove those exact elements if still present beyond `before`'s count.
        added = [after[j] for tag, _, _, j1, j2 in opcodes if tag == 'insert' for j in range(j1, j2)]
        for item in reversed(added):
            ik = key_of(item)
            matches = [idx for idx, val in enumerate(out) if key_of(val) == ik]
            before_count = sum(key_of(v) == ik for v in before)
            if len(matches) <= before_count:
                conflicts.append({
                    'path': path, 'before': before, 'after': after, 'current': current,
                    'reason': f'Item added in revision {revision} was already modified or removed by a later revision',
                })
                return copy.deepcopy(current), conflicts
            out.pop(matches[-1])
        return out, []

    if tags <= {'equal', 'delete'}:
        # Revision only removed elements: restore them unless re-added by a later revision.
        for tag, i1, i2, _, _ in opcodes:
            if tag != 'delete':
                continue
            removed = before[i1:i2]
            for item in removed:
                ik = key_of(item)
                if sum(key_of(v) == ik for v in out) > sum(key_of(v) == ik for v in after):
                    conflicts.append({
                        'path': path, 'before': before, 'after': after, 'current': current,
                        'reason': f'Item removed in revision {revision} was already re-added by a later revision',
                    })
                    return copy.deepcopy(current), conflicts
            insert_at = min(i1, len(out))
            if i1 > 0:
                prev_k = key_of(before[i1 - 1])
                idxs = [idx for idx, val in enumerate(out) if key_of(val) == prev_k]
                if idxs:
                    insert_at = idxs[0] + 1
            elif i2 < len(before):
                next_k = key_of(before[i2])
                idxs = [idx for idx, val in enumerate(out) if key_of(val) == next_k]
                if idxs:
                    insert_at = idxs[0]
            for offset, item in enumerate(removed):
                out.insert(insert_at + offset, copy.deepcopy(item))
        return out, []

    if tags <= {'equal', 'replace'} and all((i2 - i1) == (j2 - j1) for tag, i1, i2, j1, j2 in opcodes if tag == 'replace'):
        # 1-to-1 element replacements
        for tag, i1, i2, j1, j2 in opcodes:
            if tag != 'replace':
                continue
            for old_v, new_v, pos in zip(before[i1:i2], after[j1:j2], range(j1, j2)):
                nk = key_of(new_v)
                if pos < len(out) and key_of(out[pos]) == nk:
                    out[pos] = copy.deepcopy(old_v)
                else:
                    matches = [idx for idx, val in enumerate(out) if key_of(val) == nk]
                    if len(matches) == 1:
                        out[matches[0]] = copy.deepcopy(old_v)
                    else:
                        conflicts.append({
                            'path': f'{path}/{pos}', 'before': old_v, 'after': new_v,
                            'current': out[pos] if pos < len(out) else None,
                            'reason': f'Element changed in revision {revision} was modified or removed by a later revision',
                        })
                        return copy.deepcopy(current), conflicts
        return out, []

    conflicts.append({
        'path': path, 'before': before, 'after': after, 'current': current,
        'reason': f'List at {path} changed again after revision {revision}; resolve manually',
    })
    return copy.deepcopy(current), conflicts


def reverse_merge(before, after, current, revision, path=''):
    """Three-way reverse merge: undo changes made in `before -> after` against `current` while
    preserving unrelated later edits and reporting any conflicting later edits."""
    if _same_val(before, after):
        return copy.deepcopy(current), []
    if _same_val(current, after):
        return copy.deepcopy(before), []
    if isinstance(before, dict) and isinstance(after, dict) and isinstance(current, dict):
        merged = {}
        conflicts = []
        for key in sorted(set(before) | set(after) | set(current)):
            if path == '' and key == 'revision':
                merged['revision'] = current['revision']
                continue
            loc = path + '/' + contract_api.pointer_part(key)
            in_b, in_a, in_c = key in before, key in after, key in current
            if in_b == in_a and (not in_b or _same_val(before[key], after[key])):
                if in_c:
                    merged[key] = copy.deepcopy(current[key])
                continue
            if not in_b and in_a:
                # Key was added in `revision`
                if not in_c:
                    conflicts.append({'path': loc, 'before': None, 'after': after[key], 'current': None,
                                      'reason': f'Field {loc} added in revision {revision} was removed by a later revision'})
                elif _same_val(current[key], after[key]):
                    continue  # cleanly remove it
                else:
                    conflicts.append({'path': loc, 'before': None, 'after': after[key], 'current': current[key],
                                      'reason': f'Field {loc} added in revision {revision} was modified by a later revision'})
                    merged[key] = copy.deepcopy(current[key])
            elif in_b and not in_a:
                # Key was removed in `revision`
                if not in_c:
                    merged[key] = copy.deepcopy(before[key])
                else:
                    conflicts.append({'path': loc, 'before': before[key], 'after': None, 'current': current[key],
                                      'reason': f'Field {loc} removed in revision {revision} was re-added by a later revision'})
                    merged[key] = copy.deepcopy(current[key])
            else:
                # Key was modified in `revision`
                if not in_c:
                    conflicts.append({'path': loc, 'before': before[key], 'after': after[key], 'current': None,
                                      'reason': f'Field {loc} changed in revision {revision} was removed by a later revision'})
                else:
                    val, sub = reverse_merge(before[key], after[key], current[key], revision, loc)
                    merged[key] = val
                    conflicts.extend(sub)
        return merged, conflicts
    if isinstance(before, list) and isinstance(after, list) and isinstance(current, list):
        return _reverse_merge_list(before, after, current, revision, path)
    return copy.deepcopy(current), [{
        'path': path, 'before': before, 'after': after, 'current': current,
        'reason': f'Field {path} changed in revision {revision} was modified again by a later revision',
    }]


def patch_from_diff(old, new, path=''):
    """Generate RFC 6902 JSON Patch operations (add/replace/remove) turning `old` into `new`,
    skipping top-level /revision (owned by prepare)."""
    if _same_val(old, new):
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        ops = []
        for key in sorted(set(old) | set(new)):
            if path == '' and key == 'revision':
                continue
            loc = path + '/' + contract_api.pointer_part(key)
            if key not in new:
                ops.append({'op': 'remove', 'path': loc})
            elif key not in old:
                ops.append({'op': 'add', 'path': loc, 'value': copy.deepcopy(new[key])})
            else:
                ops.extend(patch_from_diff(old[key], new[key], loc))
        return ops
    return [{'op': 'replace', 'path': path, 'value': copy.deepcopy(new)}]


def in_old_order(before, restored):
    """Operations that put streams an undo brought back in their old place: of two streams that find one item, the
    first in the contract takes it."""
    ops = []
    for thread_id, thread in restored['coverage_threads'].items():
        old = list((before['coverage_threads'].get(thread_id) or {}).get('lists') or {})
        now = list(thread['lists'])
        back = [n for n in now if n in old]
        if back == [n for n in old if n in now]:
            continue
        order = sorted(back, key=old.index)
        merged = [order.pop(0) if n in old else n for n in now]
        ops.append({'op': 'replace', 'path': f'/coverage_threads/{contract_api.pointer_part(thread_id)}/lists',
                    'value': {n: thread['lists'][n] for n in merged}})
    return ops


def plan_undo(contract_id, revision, only_views=None, section_labels=None):
    """Inspect a conflict-safe reversal of `revision` without mutating any file or creating a proposal."""
    current = contract_api.load('contract', contract_id)
    require(isinstance(revision, int) and not isinstance(revision, bool) and 2 <= revision <= current['revision'],
            f'Revision must be between 2 and {current["revision"]} (cannot undo initial revision 1)')
    before_doc = load_revision(contract_id, revision - 1)
    after_doc = load_revision(contract_id, revision)
    merged, conflicts = reverse_merge(before_doc, after_doc, current, revision)
    if conflicts:
        return {'can_undo': False, 'id': contract_id, 'revision': revision,
                'current_revision': current['revision'], 'digest': digest(current),
                'conflicts': conflicts, 'changes': []}
    patch = patch_from_diff(current, merged)
    patch += in_old_order(before_doc, contract_api.apply_patch(current, patch))
    require(patch, f'Revision {revision} has no remaining changes to undo')
    candidate = contract_api.apply_patch(current, patch)
    candidate['revision'] = current['revision'] + 1
    try:
        contract_api.check('contract', candidate)
    except ValueError as err:
        return {
            'can_undo': False, 'id': contract_id, 'revision': revision,
            'current_revision': current['revision'], 'digest': digest(current),
            'conflicts': [{'path': '', 'before': None, 'after': None, 'current': None,
                           'reason': f'Reversing revision {revision} conflicts with a later edit: {err}'}],
            'changes': [],
        }
    changes = contract_api.diff(current, candidate)
    view_sync = views_of.plan_view_sync(current, candidate, only_views=only_views, section_labels=section_labels,
                                        restore=True)
    out = {'can_undo': True, 'id': contract_id, 'revision': revision,
           'current_revision': current['revision'], 'next_revision': candidate['revision'],
           'digest': digest(current), 'conflicts': [], 'changes': changes, 'patch': patch}
    if any(view_sync.values()):
        out['view_sync'] = view_sync
    return out


def prepare_undo(contract_id, revision, expected_digest, reason=None, only_views=None, section_labels=None):
    """Turn a saved revision into a reviewed reversal proposal; refuses stale digests or conflicting later edits."""
    current = contract_api.load('contract', contract_id)
    require(expected_digest is not None and expected_digest == digest(current),
            'Contract changed or base digest missing; resolve again before preparing undo')
    plan = plan_undo(contract_id, revision, only_views=only_views, section_labels=section_labels)
    if not plan['can_undo']:
        reasons = '; '.join(c['reason'] for c in plan['conflicts'])
        raise UndoConflictError(f'Cannot undo revision {revision} cleanly: {reasons}', plan['conflicts'])
    label = (reason or f'Undo revision {revision}').strip()
    proposal = prepare({'reason': label, 'patch': plan['patch']}, contract_id, new=False,
                       expected_digest=expected_digest, only_views=only_views, section_labels=section_labels, restore=True)
    proposal['undoes_revision'] = revision
    return proposal
