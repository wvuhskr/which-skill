"""Admission rules, the needs-work rule and the per-run verification queue."""
from datetime import date

CAPS = {'A': 200, 'B': 50, 'C': 50}
# Bump when verification rules change; older ledger entries are then re-checked through the normal queue.
# v2 (2026-11-30): per-skill licenses accepted; skills in hidden folders (except .git) found.
CHECKER_VERSION = 2
TOTAL = 300


def _days(day, today):
    return (date.fromisoformat(today) - date.fromisoformat(day[:10])).days


def repo_licensed(meta):
    return bool(meta.get('license')) and meta['license'] != 'NOASSERTION'


def admit(meta, today):
    """Reason the repo cannot be listed at all, or None."""
    if meta.get('fork'):
        return 'fork'
    if meta.get('archived'):
        return 'archived'
    if (meta.get('stars') or 0) < 50:
        return 'few_stars'
    if _days(meta['created_at'], today) < 14:
        return 'too_new'
    return None


def needs_work(meta, entry, today):
    if not entry or entry.get('checker') != CHECKER_VERSION:
        return True
    if entry.get('default_branch') != meta['default_branch'] or entry.get('pushed_at') != meta['pushed_at']:
        return True
    if _days(entry['checked_on'], today) > 30:
        return True
    return entry.get('result') == 'ok' and not entry.get('skills')


def plan_queue(metas, led, published, today, caps=CAPS, total=TOTAL):
    """Repos to verify this run. A: published, B: known but unpublished, C: never checked.

    Each class gets its reserved slots; leftover slots go to A, then B, then C.
    """
    classes = {'A': [], 'B': [], 'C': []}
    for repo, meta in metas.items():
        entry = led.get(repo)
        if not needs_work(meta, entry, today):
            continue
        cls = 'C' if not entry else 'A' if repo in published else 'B'
        classes[cls].append(repo)
    classes['A'].sort(key=lambda r: (led[r]['checked_on'], r))
    classes['B'].sort(key=lambda r: (led[r]['checked_on'], r))
    classes['C'].sort(key=lambda r: (-(metas[r].get('stars') or 0), r))
    picked = {k: v[:caps[k]] for k, v in classes.items()}
    left = total - sum(len(v) for v in picked.values())
    for k in 'ABC':
        extra = classes[k][len(picked[k]):len(picked[k]) + max(left, 0)]
        picked[k] += extra
        left -= len(extra)
    return picked['A'] + picked['B'] + picked['C']
