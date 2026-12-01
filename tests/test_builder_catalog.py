import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'skills' / 'which-skill' / 'scripts'))
from builder import catalog
from search_catalog import valid

TODAY = '2026-11-30'


def meta(repo, stars=100):
    return {'repo': repo, 'owner': repo.split('/')[0], 'stars': stars, 'fork': False, 'archived': False,
            'license': 'MIT', 'pushed_at': '2026-11-01T00:00:00Z', 'created_at': '2026-01-01T00:00:00Z',
            'default_branch': 'main'}


def ok(repo, n_skills=1, checked='2026-11-29', missing=0):
    m = meta(repo)
    return {'default_branch': 'main', 'pushed_at': m['pushed_at'], 'checked_commit': 'b' * 40,
            'checked_on': checked, 'result': 'ok', 'missing_builds': missing, 'meta': m,
            'skills': [{'path': 'skills/s%d/SKILL.md' % i, 'name': '%s-s%d' % (repo.replace('/', '-'), i),
                        'description': 'Skill %d of %s.' % (i, repo)}
                       for i in range(n_skills)]}


class Project(unittest.TestCase):
    def test_entries_scores_and_schema(self):
        led = {'o/big': ok('o/big'), 'o/small': ok('o/small'), 'o/bad': {'result': 'rejected:no_valid_skill'}}
        metas = {'o/big': meta('o/big', 5000), 'o/small': meta('o/small', 60)}
        cat = catalog.project(led, metas, {}, TODAY, None, 'run1', True)
        self.assertTrue(valid(cat))
        self.assertEqual([s['repo'] for s in cat['skills']], ['o/big', 'o/small'])
        s = cat['skills'][0]
        self.assertEqual((s['stars'], s['checked_commit'], s['check_overdue'], s['flags']), (5000, 'b' * 40, False, []))
        self.assertEqual(sorted(s), sorted(['repo', 'owner', 'path', 'name', 'description', 'stars', 'pushed_at',
                                            'license', 'checked_commit', 'checked_on', 'check_overdue', 'score',
                                            'deltas', 'flags']))
        self.assertEqual(cat['repo_count'], 2)

    def test_cap_overdue_missing_and_reentry_from_ledger(self):
        n_repos = catalog.MAX_SKILLS // catalog.MAX_PER_REPO + 20
        led = {'o/%03d' % i: ok('o/%03d' % i, n_skills=catalog.MAX_PER_REPO) for i in range(n_repos)}
        led['o/old'] = ok('o/old', checked='2026-10-01')
        led['o/gone'] = ok('o/gone', missing=7)
        cat = catalog.project(led, {}, {}, TODAY, None, 'r', True)
        self.assertEqual(len(cat['skills']), catalog.MAX_SKILLS)
        self.assertEqual((catalog.MAX_SKILLS, catalog.MAX_PER_REPO, catalog.MAX_BYTES), (2000, 10, 2000000))
        cat = catalog.project({'o/old': led['o/old'], 'o/gone': led['o/gone']}, {}, {}, TODAY, None, 'r', True)
        self.assertEqual([(s['repo'], s['check_overdue']) for s in cat['skills']], [('o/old', True)])

    def test_per_repo_cap_keeps_the_list_diverse(self):
        led = {'o/huge': ok('o/huge', n_skills=40), 'o/small': ok('o/small', n_skills=2)}
        cat = catalog.project(led, {'o/huge': meta('o/huge', 9000)}, {}, TODAY, None, 'r', True)
        per = {}
        for s in cat['skills']:
            per[s['repo']] = per.get(s['repo'], 0) + 1
        self.assertEqual(per, {'o/huge': catalog.MAX_PER_REPO, 'o/small': 2})

    def test_archived_today_is_dropped(self):
        m = dict(meta('o/r'), archived=True)
        self.assertEqual(catalog.project({'o/r': ok('o/r')}, {'o/r': m}, {}, TODAY, None, 'r', True)['skills'], [])


class Valves(unittest.TestCase):
    def build(self, n, previous=None):
        led = {'o/%03d' % i: ok('o/%03d' % i) for i in range(n)}
        return catalog.project(led, {}, {}, TODAY, previous, 'r', True)

    def test_bootstrap_then_high_water(self):
        first = self.build(100)
        self.assertEqual(catalog.valves(first, None, discovery_ok=True), 'bootstrap_needs_review')
        self.assertIsNone(catalog.valves(first, None, discovery_ok=True, bootstrap=True))
        self.assertEqual(first['high_water'], 100)
        second = self.build(95, first)
        self.assertIsNone(catalog.valves(second, first, discovery_ok=True))
        self.assertEqual(second['high_water'], 100)
        third = self.build(80, second)
        self.assertEqual(catalog.valves(third, second, discovery_ok=True), 'shrink')
        self.assertEqual(catalog.valves(second, first, discovery_ok=False), 'discovery_incomplete')

    def test_accept_shrink_resets_and_next_build_passes(self):
        first = self.build(100)
        small = self.build(50, first)
        self.assertIsNone(catalog.valves(small, first, discovery_ok=True, accept_shrink=True, today=TODAY))
        self.assertEqual((small['high_water'], small['recent_counts']), (50, [50]))
        self.assertEqual(small['high_water_reset']['old'], 100)
        nxt = self.build(50, small)
        self.assertIsNone(catalog.valves(nxt, small, discovery_ok=True))

    def test_seed_catalog_counts_as_no_previous(self):
        seed = json.loads((ROOT / 'tests' / 'fixtures' / 'seed-catalog.json').read_text())
        self.assertEqual(catalog.valves(self.build(10, seed), seed, discovery_ok=True), 'bootstrap_needs_review')

    def test_size_cap(self):
        cat = self.build(10)
        cat['skills'][0]['description'] = 'x' * (catalog.MAX_BYTES + 1)
        self.assertEqual(catalog.valves(cat, None, discovery_ok=True, bootstrap=True), 'too_large')


def entry(repo, skills, stars=100):
    e = ok(repo)
    e['meta'] = meta(repo, stars)
    e['skills'] = [{'path': path, 'name': name, 'description': desc} for path, name, desc in skills]
    return e


PDF = 'Use this skill whenever the user wants to do anything with PDF files: merge, split, extract text.'


class Duplicates(unittest.TestCase):
    def build(self, led):
        return [(s['repo'], s['path']) for s in catalog.project(led, {}, {}, TODAY, None, 'r', True)['skills']]

    def test_copy_in_another_repo_keeps_the_more_popular_one(self):
        led = {'orig/skills': entry('orig/skills', [('skills/pdf/SKILL.md', 'pdf', PDF)], stars=200000),
               'copy/awesome': entry('copy/awesome', [('pdf/SKILL.md', 'pdf', PDF + ' Use it a lot.'),
                                                      ('other/SKILL.md', 'other', 'Something else entirely.')],
                                     stars=80000)}
        self.assertEqual(self.build(led), [('orig/skills', 'skills/pdf/SKILL.md'),
                                           ('copy/awesome', 'other/SKILL.md')])

    def test_same_name_different_skill_is_kept(self):
        led = {'a/x': entry('a/x', [('s/review/SKILL.md', 'review', 'Review a pull request for bugs.')], 500),
               'b/y': entry('b/y', [('s/review/SKILL.md', 'review', 'Score a restaurant menu for a food blog.')])}
        self.assertEqual(len(self.build(led)), 2)

    def test_same_name_twice_in_one_repo_keeps_shortest_path(self):
        led = {'a/x': entry('a/x', [('plugins/codex/skills/plan/SKILL.md', 'plan', 'Plan with files.'),
                                    ('skills/plan/SKILL.md', 'plan', 'Plan with files, for any agent.')])}
        self.assertEqual(self.build(led), [('a/x', 'skills/plan/SKILL.md')])

    def test_test_fixture_skills_are_dropped(self):
        led = {'a/x': entry('a/x', [('tests/fixtures/sample/SKILL.md', 'sample', 'A fixture.'),
                                    ('internal/testdata/skills/demo/SKILL.md', 'demo', 'Demo.'),
                                    ('src/__tests__/t/SKILL.md', 't', 'T.'),
                                    ('skills/contest-helper/SKILL.md', 'contest-helper', 'Real skill.')])}
        self.assertEqual(self.build(led), [('a/x', 'skills/contest-helper/SKILL.md')])

    def test_removed_copies_free_slots_for_the_repos_other_skills(self):
        copies = [('c%d/SKILL.md' % i, 'n%d' % i, 'Shared text number %d for a copied skill.' % i) for i in range(10)]
        led = {'orig/o': entry('orig/o', copies, stars=9000),
               'copy/c': entry('copy/c', copies + [('own/SKILL.md', 'own', 'Its own skill.')], stars=60)}
        self.assertIn(('copy/c', 'own/SKILL.md'), self.build(led))


if __name__ == '__main__':
    unittest.main()
