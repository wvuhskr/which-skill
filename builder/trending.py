"""Parse github.com/trending (daily page only; robots.txt disallows ?since=)."""
from html.parser import HTMLParser


class BrokenPage(Exception):
    pass


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.names, self.blank = [], False
        self.in_row = self.in_h2 = self.got = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get('class') or '').split()
        if 'blankslate' in cls:
            self.blank = True
        if tag == 'article' and 'Box-row' in cls:
            self.in_row, self.got = True, False
        elif tag == 'h2' and self.in_row:
            self.in_h2 = True
        elif tag == 'a' and self.in_h2 and not self.got:
            href = (a.get('href') or '').strip('/')
            if href.count('/') == 1:
                self.names.append(href)
                self.got = True

    def handle_endtag(self, tag):
        if tag == 'h2':
            self.in_h2 = False
        elif tag == 'article':
            self.in_row = False


def parse(html):
    """Return owner/repo names. Empty list for a genuinely empty page; BrokenPage otherwise."""
    p = _Parser()
    p.feed(html)
    if not p.names and not p.blank:
        raise BrokenPage('no trending rows and no empty-page marker')
    return p.names
