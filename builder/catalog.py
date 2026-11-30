"""Project the ledger into catalog.json and check the publish safety valves."""
import json
import math
from datetime import date

from builder import ledger, stars

MAX_SKILLS = 2000
MAX_PER_REPO = 10
MAX_BYTES = 2000000
OVERDUE_DAYS = 45
MISSING_LIMIT = 7
KEYS = ('repo', 'owner', 'path', 'name', 'description', 'stars', 'pushed_at', 'license',
        'checked_commit', 'checked_on', 'check_overdue', 'score', 'deltas', 'flags')


def dumps(cat):
    """The exact bytes written to disk; the size valve measures this."""
    return json.dumps(cat, separators=(',', ':'), sort_keys=True) + '\n'


def _days(day, today):
    return (date.fromisoformat(today) - date.fromisoformat(day[:10])).days


def score(meta, d, today):
    s = 10 * math.log10((meta.get('stars') or 0) + 1)
    if _days(meta['pushed_at'], today) > 182:
        s -= 5
    d7 = d.get('d7') or {}
    if d7.get('mature') and d7['value'] > 0:
        s += 3 * math.log10(1 + d7['value'])
    return round(s, 3)


def project(led, metas, history, today, previous, run_id, trending_ok):
    """Build a catalog dict from the ledger. metas = today's discovery; falls back to the ledger snapshot."""
    skills = []
    for repo, e in led.items():
        if e.get('result') != 'ok' or not e.get('skills') or e.get('missing_builds', 0) >= MISSING_LIMIT:
            continue
        meta = metas.get(repo) or e.get('meta')
        if not meta or ledger.admit(meta, today):
            continue
        d = stars.deltas(history, repo, today)
        base = {'repo': repo, 'owner': meta['owner'], 'stars': meta['stars'], 'pushed_at': meta['pushed_at'],
                'license': meta['license'], 'checked_commit': e['checked_commit'], 'checked_on': e['checked_on'],
                'check_overdue': _days(e['checked_on'], today) > OVERDUE_DAYS, 'score': score(meta, d, today),
                'deltas': d, 'flags': stars.flags(meta, d, today)}
        licensed = ledger.repo_licensed(meta)
        for s in [s for s in e['skills'] if licensed or s.get('license')][:MAX_PER_REPO]:
            skills.append(dict(base, path=s['path'], name=s['name'], description=s['description'],
                               license=meta['license'] if licensed else s['license']))
    skills.sort(key=lambda s: (-s['score'], s['repo'], s['path']))
    skills = skills[:MAX_SKILLS]
    count = len({s['repo'] for s in skills})
    prev_recent = previous.get('recent_counts', []) if previous and previous.get('high_water') else []
    recent = (prev_recent + [count])[-14:]
    return {'schema_version': 1, 'built_at': today + 'T00:00:00Z', 'source_run_id': run_id,
            'trending_ok': trending_ok, 'high_water': max(recent), 'recent_counts': recent,
            'repo_count': count, 'stats': {}, 'skills': skills}


def _schema_ok(cat):
    if not (isinstance(cat, dict) and cat.get('schema_version') == 1 and isinstance(cat.get('skills'), list)):
        return False
    return all(isinstance(s, dict) and all(k in s for k in KEYS) for s in cat['skills'])


def valves(new, previous, discovery_ok, accept_shrink=False, bootstrap=False, today=None, run_id=None):
    """Return the reason publishing must be blocked, or None. Applies an accepted shrink reset to new."""
    if not discovery_ok:
        return 'discovery_incomplete'
    if not _schema_ok(new):
        return 'schema'
    if len(dumps(new).encode('utf-8')) > MAX_BYTES:
        return 'too_large'
    if not previous or not previous.get('high_water'):
        return None if bootstrap else 'bootstrap_needs_review'
    if new['repo_count'] < 0.9 * previous['high_water']:
        if not accept_shrink:
            return 'shrink'
        new['high_water_reset'] = {'date': today, 'run_id': run_id, 'old': previous['high_water'],
                                   'new': new['repo_count']}
        new['high_water'], new['recent_counts'] = new['repo_count'], [new['repo_count']]
    return None
