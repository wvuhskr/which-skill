#!/usr/bin/env python3
"""Daily catalog build: discover, verify, save ledger (stage 1), publish catalog + history (stage 2).

Exit codes: 0 published, 1 aborted (nothing written), 3 already built today, 4 ledger saved but publish blocked.
"""
import argparse
import collections
import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from builder import catalog, ledger, stars  # noqa: E402
from builder.gh import NET_ERRORS, BudgetExhausted, DiscoveryFailed, GitHub  # noqa: E402
from builder.trending import BrokenPage, parse  # noqa: E402
from builder.validate import validate_skill  # noqa: E402

CATALOG = 'skills/which-skill/catalog.json'
LEDGER = 'data/checks.json'
HISTORY = 'data/stars-history.json'
TOPICS = ('agent-skills', 'claude-skills', 'claude-code-skills', 'codex-skills')
# Repos with no topic tag (for example the best-known official skills repos) are found by name/description.
TEXT_QUERIES = ('skills in:name stars:>=200 fork:false archived:false',
                '"agent skills" in:description stars:>=200 fork:false archived:false')
PAGES = 4  # 8 topic queries x 4 + 2 text queries x 2 = 36 planned searches, under the 40 cap
MAX_SKILL_FILES = 25


def _load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _write(path, data, text=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix='.tmp-')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text if text is not None else json.dumps(data, indent=1, sort_keys=True) + '\n')
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def to_meta(it):
    lic = (it.get('license') or {}).get('spdx_id')
    return {'repo': it['full_name'], 'owner': it['owner']['login'], 'stars': it['stargazers_count'],
            'fork': it['fork'], 'archived': it['archived'], 'license': lic, 'pushed_at': it['pushed_at'],
            'created_at': it['created_at'], 'default_branch': it['default_branch']}


def discover(gh, today):
    metas, since = {}, (date.fromisoformat(today) - timedelta(days=30)).isoformat()
    for topic in TOPICS:
        for extra in ('', ' pushed:>' + since):
            q = 'topic:%s stars:>=50 fork:false archived:false%s' % (topic, extra)
            for page in range(1, PAGES + 1):
                items = gh.search(q, page).get('items') or []
                for it in items:
                    metas[it['full_name']] = to_meta(it)
                if len(items) < 100:
                    break
    for q in TEXT_QUERIES:
        for page in range(1, 3):
            items = gh.search(q, page).get('items') or []
            for it in items:
                metas[it['full_name']] = to_meta(it)
            if len(items) < 100:
                break
    return metas


def add_trending(gh, metas, log):
    try:
        names = parse(gh.page('https://github.com/trending'))
    except (BrokenPage,) + NET_ERRORS as e:
        log('trending unavailable: %s' % e)
        return False
    for name in names:
        if name in metas:
            continue
        try:
            metas[name] = to_meta(gh.core('/repos/' + name))
        except BudgetExhausted:
            break
        except NET_ERRORS + (KeyError,):
            continue
    return True


def verify(gh, meta, today):
    repo = meta['repo']
    c = gh.core('/repos/%s/commits/%s' % (repo, meta['default_branch']))
    sha, tree_sha = c['sha'], c['commit']['tree']['sha']
    tree = gh.core('/repos/%s/git/trees/%s' % (repo, tree_sha), {'recursive': '1'})
    entry = {'default_branch': meta['default_branch'], 'pushed_at': meta['pushed_at'], 'checked_commit': sha,
             'checked_on': today, 'missing_builds': 0, 'meta': meta, 'checker': ledger.CHECKER_VERSION}
    if tree.get('truncated'):
        return dict(entry, result='rejected:tree_too_large')
    paths = [t['path'] for t in tree.get('tree', []) if t.get('type') == 'blob'
             and (t['path'] == 'SKILL.md' or t['path'].endswith('/SKILL.md')) and t['path'].count('/') <= 6
             and '.git' not in t['path'].split('/')][:MAX_SKILL_FILES]
    skills = []
    for p in paths:
        folder = p.split('/')[-2] if '/' in p else repo.split('/')[1]
        try:
            text = gh.raw(repo, sha, p)
        except ValueError:  # oversized file: skip just this one
            continue
        rec, _ = validate_skill(text, folder)
        if rec:
            skills.append(dict(rec, path=p))
    if skills and not ledger.repo_licensed(meta):
        skills = [s for s in skills if s.get('license')]  # no project license: each skill must state its own
        if not skills:
            return dict(entry, result='rejected:no_license')
    return dict(entry, result='ok', skills=skills) if skills else dict(entry, result='rejected:no_valid_skill')


def run(gh, repo_dir, today, run_id, force=False, accept_shrink=False, bootstrap=False, log=print, sleep=time.sleep):
    d = Path(repo_dir)
    previous = _load(d / CATALOG, None)
    led = _load(d / LEDGER, {})
    history = _load(d / HISTORY, {})
    summary = collections.OrderedDict(today=today, run_id=run_id, blocked=None)
    real_prev = previous if previous and previous.get('high_water') else None
    if real_prev and previous['built_at'][:10] == today and not force:
        summary['blocked'] = 'already_built_today'
        return 3, summary
    try:
        metas = discover(gh, today)
    except DiscoveryFailed as e:
        summary['blocked'] = 'discovery_failed: %s' % e
        return 1, summary
    trending_ok = add_trending(gh, metas, log)
    admitted = {r: m for r, m in metas.items() if ledger.admit(m, today) is None}
    for repo, e in led.items():
        if e.get('result') != 'ok':
            continue
        if repo in admitted:
            e['missing_builds'] = 0
            e.pop('missing_day', None)
        elif e.get('missing_day') != today:
            e['missing_builds'], e['missing_day'] = e.get('missing_builds', 0) + 1, today
    published = {s['repo'] for s in (previous or {}).get('skills', [])}
    queue = ledger.plan_queue(admitted, led, published, today)
    verified, errors, budget_hit = 0, 0, False
    reasons = collections.Counter()
    for repo in queue:
        try:
            led[repo] = verify(gh, admitted[repo], today)
            verified += 1
            reasons[led[repo]['result']] += 1
        except BudgetExhausted:
            budget_hit = True
            break
        except NET_ERRORS + (KeyError, TypeError) as e:
            errors += 1
            log('verify %s failed: %s' % (repo, e))
    _write(d / LEDGER, led)  # stage 1: progress is never thrown away
    for repo in admitted:
        if led.get(repo, {}).get('result') == 'ok':
            stars.record(history, repo, today, admitted[repo]['stars'])
    stars.prune(history, today)
    base = previous
    if real_prev and previous['built_at'][:10] == today:
        base = dict(previous, recent_counts=previous.get('recent_counts', [])[:-1])
        base['high_water'] = max(base['recent_counts']) if base['recent_counts'] else 0
        if not base['high_water']:
            base = None
            bootstrap = True
    new = catalog.project(led, admitted, history, today, base, run_id, trending_ok)
    summary.update(search_requests=getattr(gh, 'search_calls', None), core_requests=getattr(gh, 'core_calls', None),
                   candidates=len(metas), admitted=len(admitted), queued=len(queue), verified=verified,
                   results=dict(reasons), errors=errors, budget_hit=budget_hit, trending_ok=trending_ok,
                   repo_count=new['repo_count'], skills=len(new['skills']))
    new['stats'] = {k: summary[k] for k in ('candidates', 'admitted', 'queued', 'verified', 'errors', 'trending_ok')}
    reason = 'budget_exhausted' if budget_hit else catalog.valves(
        new, base, discovery_ok=True, accept_shrink=accept_shrink, bootstrap=bootstrap, today=today, run_id=run_id)
    summary['high_water'] = new['high_water']
    if reason:
        summary['blocked'] = reason
        return 4, summary
    _write(d / HISTORY, history)  # stage 2
    _write(d / CATALOG, new, catalog.dumps(new))
    return 0, summary


def main():
    ap = argparse.ArgumentParser(description='Build the which-skill catalog.')
    ap.add_argument('--repo-dir', default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument('--today', default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument('--run-id', default=os.environ.get('GITHUB_RUN_ID', 'local'))
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--accept-shrink', action='store_true')
    ap.add_argument('--bootstrap', action='store_true')
    ap.add_argument('--core-cap', type=int, default=700)
    args = ap.parse_args()
    token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    if not token:
        sys.exit('GITHUB_TOKEN or GH_TOKEN is required')
    gh = GitHub(token, core_cap=args.core_cap)
    code, summary = run(gh, args.repo_dir, args.today, args.run_id, args.force, args.accept_shrink, args.bootstrap,
                        log=lambda m: print(m, file=sys.stderr))
    text = '## which-skill catalog build\n\n' + '\n'.join('- %s: %s' % kv for kv in summary.items()) + \
           '\n- exit: %d\n' % code
    print(text)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(text)
    sys.exit(code)


if __name__ == '__main__':
    main()
