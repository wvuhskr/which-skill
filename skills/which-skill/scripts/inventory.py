#!/usr/bin/env python3
"""List installed Agent Skills for Claude Code and Codex. Standard library only."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import guard, match_score, parse_frontmatter, tokens

DESC_LIMIT = 400
CLAUDE_ORDER = {'personal': 0, 'synced': 1, 'app': 2, 'project': 3, 'command': 4, 'plugin': 5}
APP_DIR = Path('Library') / 'Application Support' / 'Claude' / 'local-agent-mode-sessions' / 'skills-plugin'


def _read(path):
    try:
        return Path(path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None


def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def record(md, tool, source, warnings, prefix='', enabled=True):
    """Build one registration dict from a SKILL.md (or legacy command .md). None if unusable."""
    text = _read(md)
    if text is None:
        warnings.append('unreadable: %s' % md)
        return None
    fields, err = parse_frontmatter(text)
    if err and md.name == 'SKILL.md':
        warnings.append('%s: %s' % (md, err))
    name = fields.get('name') or (md.parent.name if md.name == 'SKILL.md' else md.stem)
    desc = fields.get('description', '')
    if fields.get('when_to_use'):
        desc = (desc + ' ' + fields['when_to_use']).strip()
    if tool == 'codex' and (err or not desc):
        warnings.append('%s: Codex would not load this skill (no header or empty description)' % md)
        return None
    full = prefix + name
    return {'name': full, 'description': desc, 'source': source, 'tool': tool,
            'invocation': ('/' if tool == 'claude' else '$') + full,
            'path': str(md), 'realpath': str(md.resolve()), 'enabled': enabled,
            'shadowed_by': None, 'ambiguous_name': False}


def find_skills(root, max_depth):
    """Yield SKILL.md paths under root. Stops descending at a skill; skips dot-folders."""
    root = Path(root)
    if not root.is_dir():
        return
    stack = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        md = d / 'SKILL.md'
        if depth > 0 and md.is_file():
            yield md
            continue
        if depth >= max_depth:
            continue
        try:
            kids = sorted(p for p in d.iterdir() if p.is_dir() and not p.name.startswith('.'))
        except OSError:
            continue
        stack.extend((k, depth + 1) for k in reversed(kids))


def project_chain(project_dir):
    """Project dir and its parents up to the repo root (folder holding .git), nearest first."""
    p = Path(project_dir).resolve()
    chain = []
    for q in [p] + list(p.parents):
        chain.append(q)
        if (q / '.git').exists():
            return chain
    return [p]


def claude_enabled_plugins(home, chain):
    merged = {}
    files = [home / '.claude' / 'settings.json']
    for q in reversed(chain):
        files += [q / '.claude' / 'settings.json', q / '.claude' / 'settings.local.json']
    for f in files:
        data = _json(f)
        if isinstance(data, dict) and isinstance(data.get('enabledPlugins'), dict):
            merged.update(data['enabledPlugins'])
    return merged


def claude_regs(home, project_dir, env, warnings):
    regs, chain = [], project_chain(project_dir)
    base = home / '.claude'
    for md in find_skills(base / 'skills', 1):
        regs.append(record(md, 'claude', 'personal', warnings))
    for md in find_skills(base / 'skills' / 'synced', 1):
        regs.append(record(md, 'claude', 'synced', warnings))
    for q in chain:
        for md in find_skills(q / '.claude' / 'skills', 1):
            regs.append(record(md, 'claude', 'project', warnings))
    for d in [base / 'commands'] + [q / '.claude' / 'commands' for q in chain]:
        if d.is_dir():
            for md in sorted(d.glob('*.md')):
                regs.append(record(md, 'claude', 'command', warnings))
    proot = Path(env.get('CLAUDE_CODE_PLUGIN_CACHE_DIR') or base / 'plugins')
    installed = _json(proot / 'installed_plugins.json')
    plugins = installed.get('plugins', {}) if isinstance(installed, dict) else {}
    states = claude_enabled_plugins(home, chain)
    for pid, entries in sorted(plugins.items()):
        if isinstance(entries, dict):
            entries = [entries]
        state = states.get(pid)
        enabled = state if isinstance(state, bool) else 'unknown'
        for e in entries or []:
            ip = Path(str(e.get('installPath', '')))
            if not ip.is_dir() or (ip / '.orphaned_at').exists():
                continue
            mds = list(find_skills(ip / 'skills', 1))
            if (ip / 'SKILL.md').is_file():
                mds.append(ip / 'SKILL.md')
            if (ip / 'commands').is_dir():
                mds += sorted((ip / 'commands').glob('*.md'))
            for md in mds:
                regs.append(record(md, 'claude', 'plugin', warnings, pid.split('@')[0] + ':', enabled))
    regs += claude_app_regs(Path(env.get('WHICH_SKILL_CLAUDE_APP_DIR') or home / APP_DIR), warnings)
    return [r for r in regs if r]


def claude_app_regs(app_dir, warnings):
    """Skills the Claude desktop app supplies itself (macOS). Uses the most recently updated bundle."""
    try:
        bundles = [b for b in app_dir.glob('*/*') if (b / '.claude-plugin' / 'plugin.json').is_file()]
    except OSError:
        return []
    if not bundles:
        return []
    newest = max(bundles, key=lambda b: b.stat().st_mtime)
    meta = _json(newest / '.claude-plugin' / 'plugin.json') or {}
    prefix = (str(meta['name']) + ':') if meta.get('name') else ''
    return [record(md, 'claude', 'app', warnings, prefix) for md in find_skills(newest / 'skills', 1)]


def finalize(regs, tool):
    """Collapse duplicate realpaths, mark shadowing (Claude) or ambiguity (Codex), set eligible."""
    seen, out = set(), []
    for r in regs:
        if r['realpath'] not in seen:
            seen.add(r['realpath'])
            out.append(r)
    by_name = {}
    for r in out:
        by_name.setdefault(r['name'], []).append(r)
    for group in by_name.values():
        if len(group) < 2:
            continue
        if tool == 'claude':
            group.sort(key=lambda r: CLAUDE_ORDER[r['source']])
            for r in group[1:]:
                r['shadowed_by'] = group[0]['path']
        else:
            for r in group:
                r['ambiguous_name'] = True
    for r in out:
        r['eligible'] = r['enabled'] is True and not r['shadowed_by'] and not r['ambiguous_name']
    return out


_HDR = re.compile(r'^\s*(\[\[?)\s*(.+?)\s*\]\]?\s*(#.*)?$')
_KV = re.compile(r'^\s*([A-Za-z_][\w-]*)\s*=\s*(.+?)\s*(#.*)?$')


def _toml_fallback(text):
    """Python < 3.11: read only [[skills.config]] and [plugins."x"] tables. Line-based."""
    entries, plugins, cur = [], {}, None
    for line in text.splitlines():
        h = _HDR.match(line)
        if h:
            name = h.group(2)
            if h.group(1) == '[[' and name == 'skills.config':
                cur = {}
                entries.append(cur)
            elif h.group(1) == '[' and name.startswith('plugins.'):
                cur = {}
                plugins[name[len('plugins.'):].strip('"\'')] = cur
            else:
                cur = None
            continue
        kv = _KV.match(line)
        if kv and cur is not None:
            v = kv.group(2)
            cur[kv.group(1)] = True if v == 'true' else False if v == 'false' else v.strip('"\'')
    return entries, {k: v.get('enabled') for k, v in plugins.items()}


def codex_config(path):
    """Return (disabled_paths, disabled_names, plugin_states, ok).

    ok is None when there is no config file (Codex defaults apply), False when it
    exists but cannot be parsed, True otherwise.
    """
    text = _read(path)
    if text is None:
        return set(), set(), {}, None
    try:
        import tomllib
        data = tomllib.loads(text)
        entries = (data.get('skills') or {}).get('config') or []
        plugins = {k: v.get('enabled') for k, v in (data.get('plugins') or {}).items() if isinstance(v, dict)}
    except ImportError:
        entries, plugins = _toml_fallback(text)
    except Exception:
        return set(), set(), {}, False
    off = [e for e in entries if isinstance(e, dict) and e.get('enabled') is False]
    paths = {str(Path(os.path.expanduser(str(e['path']))).resolve()) for e in off if e.get('path')}
    names = {str(e['name']) for e in off if e.get('name')}
    return paths, names, plugins, True


def codex_regs(home, project_dir, env, warnings):
    regs, chain = [], project_chain(project_dir)
    ch = Path(env.get('CODEX_HOME') or home / '.codex')
    dpaths, dnames, plugin_states, ok = codex_config(ch / 'config.toml')
    if ok is False:
        warnings.append('could not parse %s; Codex on/off state is unknown' % (ch / 'config.toml'))

    def add(root, source, prefix='', enabled=None):
        for md in find_skills(root, 6):
            r = record(md, 'codex', source, warnings, prefix)
            if not r:
                continue
            if enabled is not None:
                r['enabled'] = enabled
            elif ok is False:
                r['enabled'] = 'unknown'
            else:
                rp = Path(r['realpath'])
                r['enabled'] = not (str(rp) in dpaths or str(rp.parent) in dpaths or r['name'] in dnames)
            regs.append(r)

    add(home / '.agents' / 'skills', 'personal')
    add(ch / 'skills', 'personal')
    add(ch / 'skills' / '.system', 'system')
    for q in chain:
        add(q / '.agents' / 'skills', 'project')
        add(q / '.codex' / 'skills', 'project')
    add(Path(env.get('WHICH_SKILL_ETC_CODEX') or '/etc/codex/skills'), 'system')
    cache = ch / 'plugins' / 'cache'
    if cache.is_dir():
        for market in sorted(p for p in cache.iterdir() if p.is_dir()):
            for plugin in sorted(p for p in market.iterdir() if p.is_dir()):
                versions = sorted(p for p in plugin.iterdir() if p.is_dir())
                if not versions:
                    continue
                state = plugin_states.get('%s@%s' % (plugin.name, market.name))
                add(versions[-1] / 'skills', 'plugin', plugin.name + ':',
                    'unknown' if ok is False else state is True)
    return regs


def inventory(tool, project_dir, home=None, env=None):
    home = Path(home) if home else Path.home()
    env = os.environ if env is None else env
    warnings, regs = [], []
    for t, fn in (('claude', claude_regs), ('codex', codex_regs)):
        regs += finalize(fn(home, project_dir, env, warnings), t)
    for r in regs:
        r['eligible'] = r['eligible'] and r['tool'] == tool
    return {'tool': tool, 'project_dir': str(Path(project_dir).resolve()),
            'registrations': regs, 'warnings': warnings}


def _compact(r):
    d = r['description']
    return {'name': r['name'], 'description': d if len(d) <= DESC_LIMIT else d[:DESC_LIMIT] + '...',
            'source': r['source'], 'invocation': r['invocation'], 'path': r['path'], 'enabled': r['enabled'],
            'eligible': r['eligible'], 'shadowed_by': r['shadowed_by'], 'ambiguous_name': r['ambiguous_name']}


def shortlist(out, query, top=40):
    """Keep output small: ranked keyword matches in full, every other eligible skill by name only."""
    toks, tool = tokens(query), out['tool']
    regs = out['registrations']

    def ranked(rs, n):
        scored = [(match_score(toks, r['name'], r['description']), r) for r in rs]
        scored = [x for x in scored if x[0] > 0]
        scored.sort(key=lambda x: (-x[0], not x[1]['eligible'], x[1]['name']))
        return [r for _, r in scored[:n]]

    active = [r for r in regs if r['tool'] == tool]
    matches = ranked(active, top)
    picked = {id(r) for r in matches}
    return {'tool': tool, 'project_dir': out['project_dir'], 'warnings': out['warnings'],
            'counts': {'claude': sum(r['tool'] == 'claude' for r in regs),
                       'codex': sum(r['tool'] == 'codex' for r in regs),
                       'eligible': sum(r['eligible'] for r in active)},
            'matches': [_compact(r) for r in matches],
            'other_tool_matches': [_compact(r) for r in ranked([r for r in regs if r['tool'] != tool], 5)],
            'eligible_names': sorted({r['name'] for r in active if r['eligible'] and id(r) not in picked})}


def installed_index(project_dir, home=None, env=None):
    """Short skill name (plugin prefix removed) -> how to start each installed copy, both tools."""
    idx = {}
    for r in inventory('claude', project_dir, home, env)['registrations']:
        idx.setdefault(r['name'].split(':')[-1].lower(), set()).add(r['invocation'])
    return {k: sorted(v) for k, v in sorted(idx.items())}


def installed_names(project_dir, home=None, env=None):
    """Every skill name installed in either tool, for leaving them out of public suggestions."""
    return sorted({r['name'] for r in inventory('claude', project_dir, home, env)['registrations']})


def main():
    guard()
    ap = argparse.ArgumentParser(description='List installed Agent Skills for Claude Code and Codex.')
    ap.add_argument('--tool', required=True, choices=['claude', 'codex'], help='the tool you are running in')
    ap.add_argument('--project-dir', required=True, help="the user's working folder")
    ap.add_argument('--json', action='store_true', help='accepted for clarity; output is always JSON')
    ap.add_argument('--query', help='task keywords; returns a short ranked list instead of everything')
    ap.add_argument('--top', type=int, default=40, help='how many matches to return with --query')
    args = ap.parse_args()
    out = inventory(args.tool, args.project_dir)
    json.dump(shortlist(out, args.query, args.top) if args.query else out, sys.stdout)
    sys.stdout.write('\n')


if __name__ == '__main__':
    main()
