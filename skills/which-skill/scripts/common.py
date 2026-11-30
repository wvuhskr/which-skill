"""Shared helpers for which-skill scripts. Standard library only, Python 3.9+."""
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
STOP = set('the and for with that this from into your you are was how what when want need help make use '
           'using get can some any all not but have has its out our their them then than'.split())


def tokens(query):
    """Lowercase keywords from a task description, minus short words and stopwords."""
    out = []
    for t in re.findall(r'[a-z0-9]+', query.lower()):
        if len(t) <= 2 or t in STOP:
            continue
        for suffix in ('ing', 'ed', 'es', 's'):
            if t.endswith(suffix) and len(t) - len(suffix) >= 4:
                t = t[:-len(suffix)]
                break
        out.append(t)
    return out


def match_score(toks, name, desc):
    name, desc = name.lower(), desc.lower()
    return sum(3 if t in name else 1 if t in desc else 0 for t in toks)


_KEY = re.compile(r'^([A-Za-z_][\w-]*):\s*(.*)$')


def _unquote(val):
    if len(val) >= 2 and val[0] == val[-1] and val[0] in '"\'':
        return val[1:-1]
    return re.sub(r'\s+#.*$', '', val)


def parse_frontmatter(text):
    """Return (fields, error). Reads top-level scalar keys only.

    Handles plain, quoted, folded (>) and literal (|) scalars. A key whose value
    is a nested mapping is stored as ''. Never raises on odd input.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != '---':
        return {}, 'no frontmatter on line 1'
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
    if end is None:
        return {}, 'frontmatter not closed'
    fields, i = {}, 1
    while i < end:
        m = _KEY.match(lines[i])
        i += 1
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        block = []
        while i < end and (not lines[i].strip() or lines[i][0] in ' \t'):
            block.append(lines[i].strip())
            i += 1
        if val[:1] in ('>', '|'):
            sep = '\n' if val[0] == '|' else ' '
            val = sep.join(b for b in block if b or sep == '\n').strip()
        elif val:
            val = _unquote(' '.join([val] + [b for b in block if b]))
        fields[key] = val
    return fields, None


def guard():
    """Exit 2 unless this file lives inside the which-skill skill folder."""
    try:
        fields, _ = parse_frontmatter((SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8'))
    except OSError:
        fields = {}
    if fields.get('name') != 'which-skill':
        sys.stderr.write('which-skill: refusing to run; %s is not inside the which-skill skill folder\n' % __file__)
        sys.exit(2)
