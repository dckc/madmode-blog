"""Read experience, education, and roles from an h-resume.

Dates are in the title attribute of dt-start / dt-end, as in
office-admin's professional-networking/resume.html. An end of "Present"
means ongoing; no end at all means a point in time.

@see https://microformats.org/wiki/h-resume
"""

from html.parser import HTMLParser

VOID = {'br', 'meta', 'img', 'hr', 'link', 'input', 'source', 'wbr'}


class _Node:
    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = dict(attrs)
        self.classes = set((self.attrs.get('class') or '').split())
        self.children = []

    def text(self):
        parts = [c if isinstance(c, str) else c.text() for c in self.children]
        return ' '.join(' '.join(parts).split())


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = _Node('#root', [])
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse(html):
    """Element tree of an HTML document.

    >>> parse('<p class="a b">x<br>y</p>').children[0].text()
    'x y'
    """
    b = _Builder()
    b.feed(html)
    b.close()
    return b.root


def _find(node, cls, skip=('h-event', 'h-card')):
    """First descendant with class cls, not looking inside nested items."""
    for c in node.children:
        if isinstance(c, str):
            continue
        if cls in c.classes:
            return c
        if not (c.classes & set(skip)):
            hit = _find(c, cls, skip)
            if hit is not None:
                return hit
    return None


def _date(node):
    if node is None:
        return None
    return node.attrs.get('title') or node.text()


def _event(node, kind, parent):
    loc = _find(node, 'p-location', skip=('h-event',))
    org = _find(loc, 'p-name', skip=()) if loc is not None else None
    return {
        'kind': kind,
        'name': _find(node, 'p-name').text(),
        'org': org.text() if org is not None else parent,
        'start': _date(_find(node, 'dt-start')),
        'end': _date(_find(node, 'dt-end')),
    }


def events(html):
    """Events of an h-resume, in document order.

    kind is experience, education, or role (any other h-event);
    a role inside an experience gets that experience's org.

    >>> doc = '''<body class="h-resume">
    ...  <li class="h-event"><span class="p-name">office hours</span>
    ...   <span class="dt-start" title="2018">since 2018</span></li>
    ...  <div class="p-experience h-event"><h3 class="p-name">Staff</h3>
    ...   <span class="dt-start" title="1995-03">March 1995</span> -
    ...   <span class="dt-end" title="Present">Present</span>
    ...   <p class="p-location h-card"><span class="p-name">W3C</span></p>
    ...   <ul><li class="h-event"><span class="p-name">Chair</span>
    ...    <span class="dt-start" title="1995">1995</span></li></ul>
    ...  </div></body>'''
    >>> for e in events(doc): print(e)
    {'kind': 'role', 'name': 'office hours', 'org': None, 'start': '2018', 'end': None}
    {'kind': 'experience', 'name': 'Staff', 'org': 'W3C', 'start': '1995-03', 'end': 'Present'}
    {'kind': 'role', 'name': 'Chair', 'org': 'W3C', 'start': '1995', 'end': None}
    """
    out = []

    def walk(node, parent):
        for c in node.children:
            if isinstance(c, str):
                continue
            if 'h-event' in c.classes:
                kind = ('experience' if 'p-experience' in c.classes else
                        'education' if 'p-education' in c.classes else 'role')
                ev = _event(c, kind, parent)
                out.append(ev)
                walk(c, ev['org'])
            else:
                walk(c, parent)

    walk(parse(html), None)
    return out
