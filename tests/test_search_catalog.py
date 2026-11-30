import calendar
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills' / 'which-skill' / 'scripts'))
import search_catalog as sc

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'catalog.json'
NOW = calendar.timegm((2026, 11, 30, 12, 0, 0))  # 2026-11-30 12:00 UTC


def cat():
    return json.loads(FIXTURE.read_text())


class Search(unittest.TestCase):
    def names(self, query, **kw):
        return [s['name'] for s in sc.search(cat(), query, **kw)]

    def test_name_match_beats_description_and_overdue_ranks_last(self):
        self.assertEqual(self.names('merge some pdf'), ['pdf-merge', 'pdf-forms', 'pdf-evil', 'pdf-old'])

    def test_unproven_never_returned(self):
        self.assertNotIn('pdf-hype', self.names('pdf'))

    def test_exclude_installed_names_case_insensitive(self):
        self.assertNotIn('pdf-merge', self.names('pdf', exclude=['PDF-Merge']))

    def test_limit_and_no_match(self):
        self.assertEqual(len(self.names('pdf', limit=2)), 2)
        self.assertEqual(self.names('quantum chemistry'), [])

    def test_stopwords_and_short_tokens_do_not_match(self):
        self.assertEqual(self.names('help me with the of'), [])


class MarkInstalled(unittest.TestCase):
    def test_same_name_results_are_kept_and_marked(self):
        r = sc.report(cat(), 'merge pdf', [], 10, NOW, installed={'pdf-merge': ['/x:pdf-merge']})
        merged = [x for x in r['results'] if x['name'] == 'pdf-merge'][0]
        self.assertEqual(merged['installed_as'], ['/x:pdf-merge'])
        others = [x for x in r['results'] if x['name'] != 'pdf-merge']
        self.assertTrue(others and all(x['installed_as'] == [] for x in others))


class Present(unittest.TestCase):
    def test_fields_and_pinned_url(self):
        p = sc.present(cat()['skills'][0])
        self.assertEqual(p['url'], 'https://github.com/example-org/pdf-tools/tree/0123456789abcdef0123456789abcdef01234567/skills/pdf-merge')
        self.assertEqual((p['publisher'], p['stars'], p['last_push'], p['license']), ('example-org', 900, '2026-11-20', 'MIT'))
        self.assertEqual((p['rising_7d'], p['rising_30d']), (40, 'building'))

    def test_root_level_skill_url(self):
        e = dict(cat()['skills'][0], path='SKILL.md')
        self.assertTrue(sc.present(e)['url'].endswith('/tree/0123456789abcdef0123456789abcdef01234567'))

    def test_entry_with_bad_repo_or_commit_is_dropped(self):
        self.assertIsNone(sc.present(cat()['skills'][4]))
        self.assertIsNone(sc.present(dict(cat()['skills'][0], repo='a/b/../../c')))


class Report(unittest.TestCase):
    def test_report_shape_and_staleness(self):
        r = sc.report(cat(), 'merge pdf', [], 10, NOW)
        self.assertEqual(sorted(r), ['built_at', 'catalog_empty', 'notice', 'results', 'stale', 'stale_days', 'trending_ok'])
        self.assertIn('UNTRUSTED', r['notice'])
        self.assertEqual((r['stale_days'], r['stale'], r['catalog_empty']), (1, False, False))
        self.assertEqual([x['name'] for x in r['results']], ['pdf-merge', 'pdf-forms', 'pdf-old'])
        self.assertTrue(sc.report(cat(), 'pdf', [], 10, NOW + 5 * 86400)['stale'])

    def test_bundled_catalog_is_valid(self):
        self.assertTrue(sc.valid(json.loads((sc.SKILL_DIR / 'catalog.json').read_text())))

    def test_empty_catalog(self):
        seed = json.loads((FIXTURE.parent / 'seed-catalog.json').read_text())
        self.assertTrue(sc.valid(seed))
        r = sc.report(seed, 'pdf', [], 10, NOW)
        self.assertTrue(r['catalog_empty'])
        self.assertEqual(r['results'], [])

    def test_valid_rejects_wrong_shapes(self):
        for bad in ([], {}, {'schema_version': 2, 'built_at': 'x', 'skills': []}, {'schema_version': 1, 'built_at': 'x', 'skills': {}}):
            self.assertFalse(sc.valid(bad))


class Refresh(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self._tmp.name) / 'cache.json'
        p = mock.patch.object(sc, 'cache_path', return_value=self.cache)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)

    def _serve(self, body):
        resp = mock.MagicMock()
        resp.read.return_value = body
        resp.__enter__.return_value = resp
        return mock.patch.object(sc.urllib.request, 'urlopen', return_value=resp)

    def test_fetch_writes_cache_then_reuses_it_for_24h(self):
        body = FIXTURE.read_bytes()
        with self._serve(body) as net:
            self.assertEqual(sc.refresh('https://example.invalid/c.json', NOW)['source_run_id'], 'fixture')
            self.assertEqual(net.call_count, 1)
            self.assertTrue(self.cache.exists())
            sc.refresh('https://example.invalid/c.json', time.time() + 60)
            self.assertEqual(net.call_count, 1)

    def test_network_error_or_bad_payload_returns_none(self):
        with mock.patch.object(sc.urllib.request, 'urlopen', side_effect=OSError('down')):
            self.assertIsNone(sc.refresh('https://example.invalid/c.json', NOW))
        with self._serve(b'{"schema_version": 9}'):
            self.assertIsNone(sc.refresh('https://example.invalid/c.json', NOW))
        with self._serve(b'x' * (sc.MAX_BYTES + 1)):
            self.assertIsNone(sc.refresh('https://example.invalid/c.json', NOW))
        self.assertFalse(self.cache.exists())

    def test_download_limit_fits_the_builder_size_cap(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from builder import catalog
        self.assertGreater(sc.MAX_BYTES, catalog.MAX_BYTES)

    def test_symlinked_cache_is_ignored(self):
        os.symlink(FIXTURE, self.cache)
        with mock.patch.object(sc.urllib.request, 'urlopen', side_effect=OSError('down')):
            self.assertIsNone(sc.refresh('https://example.invalid/c.json', time.time()))



class NoTempDir(unittest.TestCase):
    def test_refresh_survives_when_no_temp_dir_is_usable(self):
        with mock.patch.object(sc.tempfile, 'gettempdir', side_effect=FileNotFoundError('no temp')), \
                mock.patch.object(sc.urllib.request, 'urlopen', side_effect=OSError('offline')):
            self.assertIsNone(sc.refresh('https://example.invalid/c.json', NOW))


if __name__ == '__main__':
    unittest.main()
