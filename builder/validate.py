"""SKILL.md validation (agentskills.io rules) and description sanitizing."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills' / 'which-skill' / 'scripts'))
from common import parse_frontmatter  # noqa: E402

NAME = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')


def sanitize(text, limit=300):
    text = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', text)
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'<[^>]*>', '', text)
    text = re.sub(r'https?://\S+', '', text)
    return re.sub(r'\s+', ' ', text).strip()[:limit]


def validate_skill(text, folder):
    """Return ({'name', 'description'}, None) or (None, reason)."""
    if not text.startswith('---'):
        return None, 'no_frontmatter'
    fields, err = parse_frontmatter(text)
    if err:
        return None, 'no_frontmatter'
    name, desc = fields.get('name', ''), fields.get('description', '')
    if not (1 <= len(name) <= 64 and NAME.match(name)):
        return None, 'bad_name'
    if name != folder:
        return None, 'name_folder_mismatch'
    if not 1 <= len(desc) <= 1024:
        return None, 'bad_description'
    rec = {'name': name, 'description': sanitize(desc)}
    if fields.get('license'):
        rec['license'] = sanitize(fields['license'], 80)
    return rec, None
