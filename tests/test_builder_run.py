import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from builder import build_catalog as bc
from builder.gh import BudgetExhausted, DiscoveryFailed

TODAY = '2026-11-30'
SEED = (ROOT / 'tests' / 'fixtures' / 'seed-catalog.json').read_text()


def item(repo, stars=100):
    return {'full_name': repo, 'owner': {'login': repo.split('/')[0]}, 'stargazers_count': stars, 'fork': False,
            'archived': False, 'license': {'spdx_id': 'MIT'}, 'pushed_at': '2026-11-01T00:00:00Z',
            'created_at': '2026-01-01T00:00:00Z', 'default_branch': 'main'}


class FakeGitHub:
    def __init__(self, repos, junk=(), cap=10000, fail_search=False):
        self.repos, self.junk, self.cap, self.fail_search = repos, set(junk), cap, fail_search
        self.core_calls, self.search_calls, self.verified = 0, 0, []

    def search(self, q, page):
        self.search_calls += 1
        if self.fail_search:
            raise DiscoveryFailed('incomplete_results')
        items = [item(r) for r in sorted(self.repos)] if 'pushed:' not in q and 'agent-skills' in q and page == 1 else []
        return {'total_count': len(items), 'incomplete_results': False, 'items': items}

    def core(self, path, params=None):
        if self.core_calls >= self.cap:
            raise BudgetExhausted('cap')
        self.core_calls += 1
        parts = path.strip('/').split('/')
        repo = '/'.join(parts[1:3])
        if parts[3] == 'commits':
            self.verified.append(repo)
            return {'sha': 'c' * 40, 'commit': {'tree': {'sha': 't' * 40}}}
        if parts[3] == 'git':
            name = repo.split('/')[1]
            return {'truncated': False, 'tree': [{'type': 'blob', 'path': 'skills/%s/SKILL.md' % name},
                                                 {'type': 'blob', 'path': 'README.md'}]}
        raise AssertionError(path)

    def raw(self, repo, sha, path):
        name = repo.split('/')[1]
        if repo in self.junk:
            return '# not a skill\n'
        return '---\nname: %s\ndescription: Skill %s.\n---\n' % (name, name)

    def page(self, url):
        return '<div class="blankslate">none</div>'


class Run(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        (self.dir / 'skills' / 'which-skill').mkdir(parents=True)
        (self.dir / 'skills' / 'which-skill' / 'catalog.json').write_text(SEED)
        self.repos = {'o/r%03d' % i for i in range(20)}

    def tearDown(self):
        self._tmp.cleanup()

    def files(self):
        out = {}
        for p in (bc.CATALOG, bc.LEDGER, bc.HISTORY):
            f = self.dir / p
            out[p] = f.read_bytes() if f.exists() else None
        return out

    def run_bc(self, gh, today=TODAY, **kw):
        return bc.run(gh, self.dir, today, 'run-' + today, log=lambda *a: None, sleep=lambda s: None, **kw)

    def test_bootstrap_requires_flag_then_publishes(self):
        code, summary = self.run_bc(FakeGitHub(self.repos))
        self.assertEqual((code, summary['blocked']), (4, 'bootstrap_needs_review'))
        self.assertIsNotNone(self.files()[bc.LEDGER])
        self.assertEqual(self.files()[bc.CATALOG], SEED.encode())
        gh = FakeGitHub(self.repos)
        code, summary = self.run_bc(gh, bootstrap=True)
        self.assertEqual(code, 0)
        self.assertEqual(gh.verified, [], 'ledger from the blocked run is reused, no re-verification')
        cat = json.loads(self.files()[bc.CATALOG])
        self.assertEqual(cat['repo_count'], 20)
        self.assertEqual(cat['skills'][0]['checked_commit'], 'c' * 40)
        self.assertIn('o/r000', json.loads(self.files()[bc.HISTORY]))

    def test_catalog_on_disk_is_exactly_what_the_size_valve_measured(self):
        self.run_bc(FakeGitHub(self.repos), bootstrap=True)
        from builder import catalog
        raw = self.files()[bc.CATALOG]
        self.assertEqual(raw, catalog.dumps(json.loads(raw)).encode())

    def test_oversized_skill_file_skips_only_that_file(self):
        gh = FakeGitHub(self.repos)
        orig = gh.raw

        def raw(repo, sha, path):
            if repo == 'o/r000':
                raise ValueError('SKILL.md too large')
            return orig(repo, sha, path)
        gh.raw = raw
        code, summary = self.run_bc(gh, bootstrap=True)
        self.assertEqual(summary['errors'], 0)
        self.assertEqual(json.loads(self.files()[bc.LEDGER])['o/r000']['result'], 'rejected:no_valid_skill')

    def test_discovery_also_finds_repos_without_topic_tags(self):
        queries = []
        gh = FakeGitHub(self.repos)
        orig = gh.search

        def search(q, page):
            queries.append(q)
            res = orig(q, page)
            if 'in:name' in q and page == 1:
                res['items'] = res['items'] + [item('official/skills', 5000)]
            return res
        gh.search = search
        self.run_bc(gh, bootstrap=True)
        self.assertTrue(any('skills in:name' in q for q in queries))
        self.assertTrue(any('in:description' in q for q in queries))
        self.assertIn('official/skills', json.loads(self.files()[bc.LEDGER]))
        self.assertLessEqual(len(queries), 40)

    def test_repo_without_license_listed_only_with_per_skill_licenses(self):
        gh = FakeGitHub({'off/skills', 'bare/skills'})
        orig_search, orig_raw = gh.search, gh.raw

        def search(q, page):
            res = orig_search(q, page)
            for it in res['items']:
                it['license'] = None
            return res

        def raw(repo, sha, path):
            text = orig_raw(repo, sha, path)
            return text.replace('---\n', '---\nlicense: Complete terms in LICENSE.txt\n', 1) if repo == 'off/skills' else text
        gh.search, gh.raw = search, raw
        self.run_bc(gh, bootstrap=True)
        led = json.loads(self.files()[bc.LEDGER])
        self.assertEqual(led['bare/skills']['result'], 'rejected:no_license')
        cat = json.loads(self.files()[bc.CATALOG])
        self.assertEqual([(s['repo'], s['license']) for s in cat['skills']],
                         [('off/skills', 'Complete terms in LICENSE.txt')])

    def test_skills_in_hidden_folders_are_found_but_git_folders_are_not(self):
        gh = FakeGitHub({'o/hidden'})

        def core(path, params=None):
            if '/git/trees/' in path:
                gh.core_calls += 1
                return {'truncated': False, 'tree': [
                    {'type': 'blob', 'path': '.claude/skills/hidden/SKILL.md'},
                    {'type': 'blob', 'path': '.git/hooks/hidden/SKILL.md'}]}
            return FakeGitHub.core(gh, path, params)
        gh.core = core
        self.run_bc(gh, bootstrap=True)
        e = json.loads(self.files()[bc.LEDGER])['o/hidden']
        self.assertEqual([s['path'] for s in e['skills']], ['.claude/skills/hidden/SKILL.md'])
        self.assertEqual(e['checker'], bc.ledger.CHECKER_VERSION)

    def test_incomplete_search_aborts_with_files_identical(self):
        before = self.files()
        code, summary = self.run_bc(FakeGitHub(self.repos, fail_search=True))
        self.assertEqual(code, 1)
        self.assertEqual(self.files(), before)

    def test_junk_repos_rejected_and_not_rechecked(self):
        gh = FakeGitHub(self.repos, junk={'o/r000'})
        self.run_bc(gh, bootstrap=True)
        led = json.loads(self.files()[bc.LEDGER])
        self.assertEqual(led['o/r000']['result'], 'rejected:no_valid_skill')
        gh2 = FakeGitHub(self.repos, junk={'o/r000'})
        self.assertEqual(self.run_bc(gh2, today='2026-12-01')[0], 0)
        self.assertEqual(gh2.verified, [])

    def test_budget_exhaustion_saves_progress_publishes_nothing_and_retry_finishes(self):
        self.run_bc(FakeGitHub(set(list(sorted(self.repos))[:10])), bootstrap=True)
        before_cat = self.files()[bc.CATALOG]
        gh = FakeGitHub(self.repos, cap=6)  # 3 repos verified (2 requests each)
        code, summary = self.run_bc(gh, today='2026-12-01')
        self.assertEqual((code, summary['blocked'], summary['verified']), (4, 'budget_exhausted', 3))
        self.assertEqual(self.files()[bc.CATALOG], before_cat)
        self.assertEqual(len(json.loads(self.files()[bc.LEDGER])), 13)
        gh2 = FakeGitHub(self.repos)
        code, summary = self.run_bc(gh2, today='2026-12-01', force=True)
        self.assertEqual(code, 0)
        self.assertEqual(len(gh2.verified), 7, 'only the remaining work')

    def test_shrink_blocks_publish_but_keeps_ledger(self):
        self.run_bc(FakeGitHub(self.repos), bootstrap=True)
        before_cat = self.files()[bc.CATALOG]
        led = json.loads(self.files()[bc.LEDGER])
        for r in list(sorted(self.repos))[:5]:  # 5 repos now archived -> drop 25%
            led[r]['meta']['archived'] = True
        (self.dir / bc.LEDGER).write_text(json.dumps(led))
        gh = FakeGitHub(set(list(sorted(self.repos))[5:]))
        for r in list(sorted(self.repos))[:5]:
            gh.repos.add(r)
        orig = gh.search

        def search(q, page):
            res = orig(q, page)
            for it in res['items']:
                if it['full_name'] in list(sorted(self.repos))[:5]:
                    it['archived'] = True
            return res
        gh.search = search
        code, summary = self.run_bc(gh, today='2026-12-01')
        self.assertEqual((code, summary['blocked']), (4, 'shrink'))
        self.assertEqual(self.files()[bc.CATALOG], before_cat)
        code, _ = self.run_bc(gh, today='2026-12-01', force=True, accept_shrink=True)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.files()[bc.CATALOG])['high_water'], 15)

    def test_already_built_today_and_force(self):
        self.run_bc(FakeGitHub(self.repos), bootstrap=True)
        self.assertEqual(self.run_bc(FakeGitHub(self.repos))[0], 3)
        self.assertEqual(self.run_bc(FakeGitHub(self.repos), force=True)[0], 0)
        cat = json.loads(self.files()[bc.CATALOG])
        self.assertEqual(cat['recent_counts'], [20], 'forced same-day rebuild replaces, not appends')
        hist = json.loads(self.files()[bc.HISTORY])
        self.assertEqual(list(hist['o/r000']), [TODAY])


if __name__ == '__main__':
    unittest.main()
