import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from builder.gh import BudgetExhausted, DiscoveryFailed, GitHub


class Resp:
    def __init__(self, body, remaining=4000):
        self.body, self.headers = json.dumps(body).encode(), {'X-RateLimit-Remaining': str(remaining)}

    def read(self, n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Client(unittest.TestCase):
    def test_core_cap_and_floor(self):
        gh = GitHub('t', core_cap=2, opener=lambda req, timeout: Resp({'ok': 1}))
        gh.core('/a'), gh.core('/b')
        with self.assertRaises(BudgetExhausted):
            gh.core('/c')
        gh = GitHub('t', opener=lambda req, timeout: Resp({'ok': 1}, remaining=10))
        gh.core('/a')
        with self.assertRaises(BudgetExhausted):
            gh.core('/b')

    def test_token_sent_only_to_api(self):
        seen = []
        gh = GitHub('secret', opener=lambda req, timeout: seen.append(req) or Resp({}))
        gh.core('/x')
        gh.page('https://github.com/trending')
        self.assertEqual(seen[0].get_header('Authorization'), 'Bearer secret')
        self.assertIsNone(seen[1].get_header('Authorization'))

    def test_search_retries_then_fails(self):
        sleeps = []
        gh = GitHub('t', sleep=sleeps.append, opener=lambda req, timeout: Resp({'incomplete_results': True, 'items': []}))
        with self.assertRaises(DiscoveryFailed):
            gh.search('topic:x', 1)
        self.assertEqual(gh.search_calls, 3)
        calls = iter([Resp({'incomplete_results': True}), Resp({'incomplete_results': False, 'items': [1]})])
        gh = GitHub('t', sleep=lambda s: None, opener=lambda req, timeout: next(calls))
        self.assertEqual(gh.search('topic:x', 1)['items'], [1])

    def test_search_retries_on_cut_off_response(self):
        import http.client
        calls = iter([http.client.IncompleteRead(b'x', 5), Resp({'incomplete_results': False, 'items': [2]})])

        def opener(req, timeout):
            r = next(calls)
            if isinstance(r, Exception):
                raise r
            return r
        gh = GitHub('t', sleep=lambda s: None, opener=opener)
        self.assertEqual(gh.search('topic:x', 1)['items'], [2])

    def test_search_cap(self):
        gh = GitHub('t', search_cap=1, sleep=lambda s: None, opener=lambda req, timeout: Resp({'items': []}))
        gh.search('q', 1)
        with self.assertRaises(DiscoveryFailed):
            gh.search('q', 2)


if __name__ == '__main__':
    unittest.main()
