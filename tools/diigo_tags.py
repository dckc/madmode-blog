"""Recent Diigo bookmarks for a blog tag, and the link to all of them.

Diigo's own per-tag RSS isn't used: on 2026-12-29 it lacked everything
bookmarked since July, and robots.txt disallows /rss.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode
from urllib.request import Request

USER = 'dckc-madmode'


def tag_query(tag):
    """Diigo tags have no spaces, so a multi-word tag asks for each word.

    >>> tag_query('cloud-services')
    '#cloud-services'
    >>> tag_query('semantic web'), tag_query('web+architecture')
    ('#semantic #web', '#web #architecture')
    """
    return ' '.join('#' + word for word in _words(tag))


def tag_url(tag):
    """
    >>> tag_url('cloud-services')
    'https://www.diigo.com/user/dckc-madmode?query=%23cloud-services'
    """
    return f'https://www.diigo.com/user/{USER}?' + urlencode({'query': tag_query(tag)})


def tagged(bookmarks, tag):
    """Bookmarks that `tag_query(tag)` finds; like Diigo, ignoring case.

    >>> bs = [{'tags': ['Semantic', 'web']}, {'tags': ['web']}]
    >>> tagged(bs, 'semantic web')
    [{'tags': ['Semantic', 'web']}]
    """
    want = {word.lower() for word in _words(tag)}
    return [b for b in bookmarks if want <= {t.lower() for t in b['tags']}]


def match_tag(tag, blog_tags):
    """The blog's spelling of a Diigo tag, or None if the blog doesn't have it.

    >>> [match_tag(t, ['IndieWeb', 'KC', 'kc']) for t in ['indieweb', 'kc', 'tv']]
    ['IndieWeb', 'kc', None]
    """
    if tag in blog_tags:
        return tag
    return next((t for t in blog_tags if t.lower() == tag.lower()), None)


def recent(bookmarks, now, days=90, at_least=16):
    """The last `days` of bookmarks or the last `at_least`, whichever is longer; newest first.

    >>> now = datetime(2026, 12, 29, tzinfo=UTC)
    >>> def ages(*days): return [_bookmark(i) for i in _items(now, days)]
    >>> [b['title'] for b in recent(ages(1, 2, 3, 4, 30), now, days=7, at_least=3)]
    ['1 days old', '2 days old', '3 days old', '4 days old']
    >>> [b['title'] for b in recent(ages(90, 1, 30, 60), now, days=7, at_least=3)]
    ['1 days old', '30 days old', '60 days old']
    """
    newest = _by_date(bookmarks)
    since = _iso(now - timedelta(days=days))
    in_window = sum(b['created'] >= since for b in newest)
    return newest[:max(in_window, at_least)]


def snapshot(tags, search, now):
    """The bookmarks that are recent for any of the tags, each once, newest first.

    One list by date, not a list per tag, so that a new bookmark is one
    insertion in the diff however many tags it has.

    `search` takes a query such as '#cloud-services' and returns bookmark items.

    >>> now = datetime(2026, 12, 29, tzinfo=UTC)
    >>> found = {'#scm': _items(now, [1]), '#web': _items(now, [2, 1])}
    >>> for b in snapshot(['scm', 'web', 'angst'], lambda q: found.get(q, []), now):
    ...     print(b)
    {'title': '1 days old', 'url': 'https://example.com/1', 'created': '2026-12-28T00:00:00Z', 'tags': ['scm', 'Web']}
    {'title': '2 days old', 'url': 'https://example.com/2', 'created': '2026-12-27T00:00:00Z', 'tags': ['scm', 'Web']}

    Private bookmarks and odd URL schemes are left out.

    >>> snapshot(['scm'], lambda q: [dict(i, private=True) for i in _items(now, [1])], now)
    []
    """
    by_tag = {tag: [_bookmark(i) for i in search(tag_query(tag))
                    if not i['private'] and i['url'].startswith(('http://', 'https://'))]
              for tag in tags}
    keep = {b['url']: b for found in by_tag.values() for b in recent(found, now)}
    return _by_date(keep.values())


def cache_search(urlopen, base):
    """Search a diigo-cache at `base` for USER's 100 newest public bookmarks.

    By creation date, since the default, by update, lets a batch of edits
    to old bookmarks crowd new ones off the first page.

    >>> cache_search(_fake_urlopen, 'http://cache.example')('#scm')
    ['http://cache.example/public/dckc-madmode?q=%23scm&by=created']
    """
    def search(query):
        req = Request(f'{base}/public/{USER}?' + urlencode({'q': query, 'by': 'created'}),
                      headers={'Accept': 'application/json'})
        with urlopen(req) as resp:
            return json.load(resp)['items']
    return search


def _words(tag):
    return re.split(r'[ +]+', tag)


def _by_date(bookmarks):
    return sorted(bookmarks, key=lambda b: (b['created'], b['url']), reverse=True)


def _iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def _bookmark(item):
    return {'title': item['title'], 'url': item['url'],
            'created': _iso(datetime.fromtimestamp(item['created_at'], UTC)),
            'tags': [t.strip() for t in item['tags'].split(',') if t.strip()]}


def _fake_urlopen(req):
    """Answers with the URL it was asked for."""
    from io import StringIO
    return StringIO(json.dumps({'items': [req.full_url]}))


def _items(now, ages):
    return [{'title': f'{n} days old', 'url': f'https://example.com/{n}', 'private': False,
             'tags': 'scm,Web',
             'created_at': int((now - timedelta(days=n)).timestamp())}
            for n in ages]
