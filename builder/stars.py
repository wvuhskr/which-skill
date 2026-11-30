"""Daily star snapshots, 1/7/30-day deltas with maturity, and anti-gaming flags."""
from datetime import date, timedelta

KEEP_DAYS = 35


def record(history, repo, day, stars):
    history.setdefault(repo, {})[day] = stars


def prune(history, today, keep=KEEP_DAYS):
    cutoff = (date.fromisoformat(today) - timedelta(days=keep)).isoformat()
    for repo in list(history):
        history[repo] = {d: s for d, s in history[repo].items() if d >= cutoff}
        if not history[repo]:
            del history[repo]


def deltas(history, repo, today):
    days = history.get(repo, {})
    now = days.get(today)
    out = {}
    for key, n in (('d1', 1), ('d7', 7), ('d30', 30)):
        then = days.get((date.fromisoformat(today) - timedelta(days=n)).isoformat())
        out[key] = {'value': now - then, 'mature': True} if now is not None and then is not None \
            else {'value': 0, 'mature': False}
    return out


def flags(meta, d, today):
    young = (date.fromisoformat(today) - date.fromisoformat(meta['created_at'][:10])).days < 30
    d7 = d.get('d7') or {}
    spiky = d7.get('mature') and d7['value'] > 0.8 * (meta.get('stars') or 0)
    return ['unproven'] if young or spiky else []
