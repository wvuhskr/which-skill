"""Minimal GitHub client with a hard request budget. Standard library only."""
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request

API = 'https://api.github.com'
UA = 'which-skill-catalog-builder (+https://github.com/wvuhskr/which-skill)'


NET_ERRORS = (urllib.error.URLError, http.client.HTTPException, OSError, ValueError)


class BudgetExhausted(Exception):
    pass


class DiscoveryFailed(Exception):
    pass


class GitHub:
    def __init__(self, token, core_cap=700, floor=50, search_cap=40, sleep=time.sleep, opener=urllib.request.urlopen):
        self.token, self.core_cap, self.floor, self.search_cap = token, core_cap, floor, search_cap
        self.sleep, self.opener = sleep, opener
        self.core_calls = self.search_calls = 0
        self.remaining = None

    def _get(self, url, accept='application/vnd.github+json', limit=None):
        headers = {'User-Agent': UA, 'Accept': accept, 'X-GitHub-Api-Version': '2022-11-28'}
        if self.token and url.startswith(API):
            headers['Authorization'] = 'Bearer ' + self.token
        with self.opener(urllib.request.Request(url, headers=headers), timeout=30) as resp:
            body = resp.read(limit + 1 if limit else -1)
            return body, resp.headers

    def core(self, path, params=None):
        if self.core_calls >= self.core_cap or (self.remaining is not None and self.remaining < self.floor):
            raise BudgetExhausted('core budget reached (%d calls, %s remaining)' % (self.core_calls, self.remaining))
        self.core_calls += 1
        url = API + path + ('?' + urllib.parse.urlencode(params) if params else '')
        body, headers = self._get(url)
        rem = headers.get('X-RateLimit-Remaining')
        if rem is not None:
            self.remaining = int(rem)
        return json.loads(body)

    def search(self, q, page):
        """One search page. Retries twice; raises DiscoveryFailed if still bad."""
        url = API + '/search/repositories?' + urllib.parse.urlencode(
            {'q': q, 'sort': 'stars', 'order': 'desc', 'per_page': 100, 'page': page})
        for attempt in range(3):
            if self.search_calls >= self.search_cap:
                raise DiscoveryFailed('search cap reached')
            if self.search_calls:
                self.sleep(3)
            self.search_calls += 1
            try:
                data = json.loads(self._get(url)[0])
                if not data.get('incomplete_results'):
                    return data
            except NET_ERRORS:
                pass
            self.sleep(10 * (attempt + 1))
        raise DiscoveryFailed('search failed or incomplete after retries: %s page %d' % (q, page))

    def raw(self, repo, sha, path):
        url = 'https://raw.githubusercontent.com/%s/%s/%s' % (repo, sha, urllib.parse.quote(path))
        body, _ = self._get(url, accept='text/plain', limit=200000)
        if len(body) > 200000:
            raise ValueError('SKILL.md too large')
        return body.decode('utf-8', errors='replace')

    def page(self, url):
        body, _ = self._get(url, accept='text/html', limit=3000000)
        return body.decode('utf-8', errors='replace')
