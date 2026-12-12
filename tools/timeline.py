"""Render a career timeline SVG from an h-resume, after mnot's résumé timeline.

Jobs are blocks above a year axis; roles are thin bars below it.
The facts come from the h-resume; timeline.json says only how to draw them.

Usage: python timeline.py [--simple] timeline.json resume.html > timeline.svg

--simple draws only the employer and school bars, named, over the axis.

timeline.json keys:

- start, end: the years the axis spans
- now: YYYY-MM where ongoing bars end
- orgs: by organization name, as in the h-resume's h-card:
  - short: the name to show
  - title: the job title to show, in place of the h-resume's
  - color; logo: an SVG file, relative to timeline.json
  - hide: leave the experience out
  - below: draw the experience as a role under the axis, not a job above it
  - above: draw education as a job above the axis
  - late: put its roles in lanes after all the others
  - titles: {title: {key: value}}, the keys above for one title at that org
- lane_groups: [{match: [substring], label}]: roles whose labels contain
  a match share one lane, labeled once, after the last bar
- first: role labels that get the top lanes
- omit: role and milestone labels to leave out
- label_left: milestone labels to put left of the mark

@see https://mnot.net/personal/resume/
"""

import base64
import json
import re
from typing import NamedTuple
from xml.sax.saxutils import escape

from hresume import events

WIDTH = 800
MARGIN = 12
FONT = 9
JOB_H = 30
LANE_H = 13
AXIS_LABEL_H = 16
TOP = 4


def year(ym):
    """Fractional year from 'YYYY' or 'YYYY-MM' (month start).

    >>> year('1995')
    1995.0
    >>> year('1990-07')
    1990.5
    """
    y, _, m = ym.partition('-')
    return int(y) + (int(m) - 1) / 12 if m else float(y)


def text_width(s, size=FONT):
    """Rough Helvetica width estimate, in px, by character class.

    Average advance widths from Helvetica's AFM, in em.

    >>> text_width('W3C')
    19.17
    >>> text_width('ill')
    6.48
    """
    def em(c):
        if c in 'ijlI.,:;\'|!':
            return 0.24
        if c in ' ()[]ft-/':
            return 0.31
        if c.isupper() or c in 'mw':
            return 0.72 if c not in 'MW' else 0.86
        return 0.55
    return round(sum(em(c) for c in s) * size, 2)


def pack(spans):
    """Greedy lane assignment so spans in one lane don't overlap.

    spans: (lo, hi) pairs, in drawing order. Returns lane per span.

    >>> pack([(0, 10), (5, 15), (11, 20), (16, 30)])
    [0, 1, 0, 1]
    """
    return pack_groups([[sp] for sp in spans])


def pack_dated(items):
    """Like pack, for (span, left) items in date order.

    A left-labeled item never goes above an earlier left-labeled item
    it overlaps, so a cluster of them reads top-down in date order.

    >>> pack([(10, 20), (0, 30), (25, 40)])
    [0, 1, 0]
    >>> pack_dated([((10, 20), True), ((0, 30), True), ((25, 40), True)])
    [0, 1, 2]
    """
    lanes, out, prev = [], [], []
    for (lo, hi), left in items:
        floor = max((lane for (plo, phi), lane in prev
                     if lo < phi and plo < hi), default=-1) + 1 if left else 0
        for i in range(floor, len(lanes) + 1):
            if i == len(lanes):
                lanes.append([])
            if all(hi <= lo2 or hi2 <= lo for lo2, hi2 in lanes[i]):
                lanes[i].append((lo, hi))
                out.append(i)
                break
        if left:
            prev.append(((lo, hi), out[-1]))
    return out


def pack_groups(groups):
    """Like pack, but each group of spans shares one lane.

    >>> pack_groups([[(0, 10), (50, 60)], [(5, 15)], [(20, 40)]])
    [0, 1, 0]
    >>> pack_groups([[(0, 10)], [(20, 30)], [(5, 25)]])
    [0, 0, 1]
    """
    lanes, out = [], []
    for spans in groups:
        for i, taken in enumerate(lanes):
            if all(hi <= lo2 or hi2 <= lo
                   for lo, hi in spans for lo2, hi2 in taken):
                taken.extend(spans)
                out.append(i)
                break
        else:
            lanes.append(list(spans))
            out.append(len(lanes) - 1)
    return out


LOGO_MIN_H = 9
MARK_FONT = 8
MARK_H = 10
OVERLAP_YEARS = 0.75


def aspect(svg):
    """Width / height of an SVG, from its viewBox.

    >>> aspect('<svg viewBox="0 0 1000 294">')
    3.401360544217687
    >>> aspect('<svg width="5in" height="5in" viewBox="0 0 360 360">')
    1.0
    """
    _, _, w, h = re.search(r'viewBox="([^"]*)"', svg)[1].replace(',', ' ').split()
    return float(w) / float(h)


def badge(svg, x0, top, width):
    """A logo on a white badge centered in a job block, if it fits.

    >>> logo = '<svg viewBox="0 0 30 10"/>'
    >>> len(badge(logo, 0, 0, 200)), badge(logo, 0, 0, 20)
    (2, [])
    """
    pad = 2
    h = min(JOB_H - 2 - 4 * pad, (width - 4 * pad) / aspect(svg))
    if h < LOGO_MIN_H:
        return []
    w = h * aspect(svg)
    data = base64.b64encode(svg.encode('utf-8')).decode('ascii')
    bx, by = x0 + (width - w) / 2 - pad, top + (JOB_H - 2 - h) / 2 - pad
    return [f'<rect x="{bx:.1f}" y="{by:.1f}" width="{w + 2 * pad:.1f}" '
            f'height="{h + 2 * pad:.1f}" rx="2" fill="#fff"/>',
            f'<image x="{bx + pad:.1f}" y="{by + pad:.1f}" width="{w:.1f}" '
            f'height="{h:.1f}" href="data:image/svg+xml;base64,{data}"/>']


def flips(x1, label):
    """Does a role label put after its bar overflow the right edge?

    >>> flips(700, 'short'), flips(700, 'a much longer label here')
    (False, True)
    """
    return x1 + 6 + text_width(label) > WIDTH - MARGIN


def role_span(x0, x1, label, flip, size=FONT):
    """Horizontal extent of a role bar and its label, for lane packing.

    >>> role_span(100, 200, 'abc', False), role_span(100, 200, 'abc', True)
    ((96, 224.85), (75.15, 204))
    """
    w = text_width(label, size) + 6
    return (x0 - 4 - w, x1 + 4) if flip else (x0 - 4, x1 + 4 + w)


class Bar(NamedTuple):
    """A job block, with its leader line and label lines above it."""
    x0: float
    x1: float
    top: float
    color: str
    tip: str
    ongoing: bool
    logo_svg: str | None
    leader_y: float
    lines: list  # (text, y, bold)


class Mark(NamedTuple):
    """A milestone: a triangle under the axis and an italic label."""
    x: float
    y: float
    label: str
    flip: bool


class RoleBar(NamedTuple):
    """A role: a thin bar (a dot, if it has no length) and maybe a label."""
    x0: float
    x1: float
    y: float
    label: str | None
    flip: bool


class Chart(NamedTuple):
    height: float
    axis_y: float
    ticks: list  # (x, year)
    bars: list
    marks: list
    roles: list


def place_jobs(jobs, x, now, simple):
    """Bars for jobs above the axis, and the axis's y.

    Labels sit above each block, left-aligned at its start; simple
    leaves out the title line.

    >>> x = lambda t: (t - 2000) * 10
    >>> jobs = [{'org': 'Acme', 'title': 'Hacker', 'from': '2001',
    ...          'to': '2005', 'color': '#123'}]
    >>> bars, axis_y = place_jobs(jobs, x, 2009, False)
    >>> [t for t, _, _ in bars[0].lines], axis_y
    (['HACKER', 'Acme'], 64)
    >>> bars, axis_y = place_jobs(jobs, x, 2009, True)
    >>> [t for t, _, _ in bars[0].lines], axis_y
    (['Acme'], 53)
    """
    spans = [(j, x(year(j['from'])), x(year(j['to']) if 'to' in j else now))
             for j in jobs]
    lines = [([] if simple else [(j['title'].upper(), False)]) + [(j['org'], True)]
             for j in jobs]
    label_lanes = pack([(x0, x0 + 4 + max(text_width(t) for t, _ in ls) + 6)
                        for (_, x0, _), ls in zip(spans, lines)])
    overlap = x(OVERLAP_YEARS) - x(0)  # drawn over the previous job's tail
    block_lanes = pack([(x0 + overlap, x1) for _, x0, x1 in spans])
    n_label, n_block = max(label_lanes) + 1, max(block_lanes) + 1
    label_h = (2 - simple) * (FONT + 2)
    axis_y = TOP + n_label * label_h + n_block * JOB_H + 8
    bars = []
    for (j, x0, x1), ls, bl, ll in zip(spans, lines, block_lanes, label_lanes):
        ty = TOP + (n_label - 1 - ll) * label_h + FONT
        bars.append(Bar(x0, x1, TOP + n_label * label_h + (n_block - 1 - bl) * JOB_H,
                        j['color'], f"{j['title']}, {j['org']}", 'to' not in j,
                        j.get('logo_svg'), ty - FONT,
                        [(t, ty + i * (FONT + 2), b) for i, (t, b) in enumerate(ls)]))
    return bars, axis_y


def role_lanes(spans, keys, late):
    """Lane per role.

    spans: (lo, hi) per role, label included; keys: its lane group
    label, or its index if it has none; late: whether its group goes
    below all the others. A group shares one lane.

    >>> role_lanes([(0, 50), (10, 20), (60, 70), (0, 5)],
    ...            [0, 'g', 'g', 3], [False, False, False, True])
    [0, 1, 1, 2]
    """
    order = list(dict.fromkeys(keys))
    is_late = {k: late[keys.index(k)] for k in order}

    def pack_part(ks):
        return pack_groups([[sp for sp, k2 in zip(spans, keys) if k2 == k]
                            for k in ks])

    early = [k for k in order if not is_late[k]]
    behind = [k for k in order if is_late[k]]
    early_lanes = pack_part(early)
    floor = max(early_lanes, default=-1) + 1
    lane_of = dict(zip(early + behind,
                       early_lanes + [floor + n for n in pack_part(behind)]))
    return [lane_of[k] for k in keys]


def place_marks(milestones, x, label_left, top):
    """Marks for milestones, packed into lanes below top; and their height."""
    items = []
    for m in milestones:
        mx = x(year(m['at']))
        flip = (m['label'] in label_left
                or mx + 6 + text_width(m['label'], MARK_FONT) > WIDTH - MARGIN)
        items.append((m['label'], mx, flip))
    lanes = pack_dated([(role_span(mx, mx, label, flip, MARK_FONT), flip)
                        for label, mx, flip in items])
    marks = [Mark(mx, top + lane * MARK_H, label, flip)
             for (label, mx, flip), lane in zip(items, lanes)]
    return marks, (max(lanes) + 1) * MARK_H if lanes else 0


def place_roles(roles, x, top):
    """RoleBars for roles, in lanes below top; and their height.

    A lane group is labeled once, after its last bar.
    """
    xs = [(x(year(r['from'])), x(year(r['to']))) for r in roles]
    labels = [r.get('group', r['label']) for r in roles]
    flip = [flips(x1, label) for (_, x1), label in zip(xs, labels)]
    keys = [r.get('group', i) for i, r in enumerate(roles)]
    last = {k: i for i, k in enumerate(keys)}
    shown = [last[k] == i for i, k in enumerate(keys)]
    spans = [role_span(x0, x1, label, f) if s else (x0 - 4, x1 + 4)
             for (x0, x1), label, f, s in zip(xs, labels, flip, shown)]
    lanes = role_lanes(spans, keys, [r.get('late', False) for r in roles])
    bars = [RoleBar(x0, x1, top + lane * LANE_H, label if s else None, f)
            for (x0, x1), label, f, lane, s in zip(xs, labels, flip, lanes, shown)]
    return bars, (max(lanes) + 1) * LANE_H if lanes else 0


def place(data, simple=False):
    """Where everything goes, for timeline data from layout().

    simple: just the job bars, named, over the axis.
    """
    t0, t1 = data['start'], data['end']

    def x(t):
        return MARGIN + (t - t0) / (t1 - t0) * (WIDTH - 2 * MARGIN)

    bars, axis_y = place_jobs(data['jobs'], x, year(data['now']), simple)
    ticks = [(x(yr), yr) for yr in range(t0, t1 + 1, 2)]
    if simple:
        return Chart(axis_y + AXIS_LABEL_H, axis_y, ticks, bars, [], [])
    marks_y = axis_y + AXIS_LABEL_H + 2
    marks, marks_h = place_marks(data['milestones'], x,
                                 data.get('label_left', []), marks_y)
    roles_y = marks_y + marks_h + 6
    roles, roles_h = place_roles(data['roles'], x, roles_y)
    return Chart(roles_y + roles_h + 4, axis_y, ticks, bars, marks, roles)


STYLE = (
    '<style>.ink{fill:#222}.halo{paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round}'
    '.rule{stroke:#222}.role{fill:#666}'
    '@media (prefers-color-scheme: dark){.ink{fill:#ddd}'
    '.rule{stroke:#ddd}.role{fill:#aaa}.halo{stroke:#0d1117}}</style>\n'
    '<defs><linearGradient id="ongoing"><stop offset="0.7" '
    'stop-color="#fff" stop-opacity="1"/><stop offset="1" '
    'stop-color="#fff" stop-opacity="0"/></linearGradient>'
    '<mask id="fade" maskContentUnits="objectBoundingBox">'
    '<rect width="1" height="1" fill="url(#ongoing)"/></mask></defs>')


def svg(chart):
    """SVG text for a placed Chart."""
    h, axis_y = chart.height, chart.axis_y
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
           f'height="{h:.0f}" viewBox="0 0 {WIDTH} {h:.0f}" '
           f'font-family="Helvetica, Arial, sans-serif" font-size="{FONT}">',
           STYLE]
    leaders, labels = [], []
    for b in chart.bars:
        fade = ' mask="url(#fade)"' if b.ongoing else ''
        out.append(f'<rect x="{b.x0:.1f}" y="{b.top:.1f}" width="{b.x1 - b.x0 - 1:.1f}"'
                   f' height="{JOB_H - 2:.1f}" fill="{b.color}"{fade}>'
                   f'<title>{escape(b.tip)}</title></rect>')
        if b.logo_svg:
            out += badge(b.logo_svg, b.x0, b.top, b.x1 - b.x0 - 1)
        leaders.append(f'<line class="rule" x1="{b.x0 + 0.5:.1f}" y1="{b.leader_y:.1f}"'
                       f' x2="{b.x0 + 0.5:.1f}" y2="{axis_y:.1f}" stroke-width="1"/>')
        for text, y, bold in b.lines:
            weight = ' font-weight="bold"' if bold else ''
            labels.append(f'<text class="ink halo" x="{b.x0 + 4:.1f}" y="{y:.1f}"'
                          f'{weight}>{escape(text)}</text>')
    out += leaders + labels

    out.append(f'<line class="rule" x1="{MARGIN}" y1="{axis_y:.1f}" '
               f'x2="{WIDTH - MARGIN}" y2="{axis_y:.1f}" stroke-width="1"/>')
    for xx, yr in chart.ticks:
        out.append(f'<line class="rule" x1="{xx:.1f}" y1="{axis_y:.1f}" '
                   f'x2="{xx:.1f}" y2="{axis_y + 4:.1f}"/>')
        out.append(f'<text class="ink" x="{xx:.1f}" y="{axis_y + 13:.1f}" '
                   f'text-anchor="middle" font-size="8">{yr}</text>')

    for m in chart.marks:
        out.append(f'<line x1="{m.x:.1f}" y1="{axis_y - 7:.1f}" x2="{m.x:.1f}" '
                   f'y2="{axis_y - 1:.1f}" stroke="#fff" stroke-width="1.5"/>')
        out.append(f'<path class="ink" d="M{m.x:.1f},{m.y:.1f} l3,6 h-6 z"/>')
        tx, anchor = (m.x - 5, ' text-anchor="end"') if m.flip else (m.x + 5, '')
        out.append(f'<text class="ink" x="{tx:.1f}" y="{m.y + 7:.1f}"{anchor} '
                   f'font-size="{MARK_FONT}" font-style="italic">'
                   f'{escape(m.label)}</text>')

    for r in chart.roles:
        if r.x1 == r.x0:
            out.append(f'<circle class="role" cx="{r.x0:.1f}" cy="{r.y + 4:.1f}" r="3"/>')
            tx = r.x0 + 6
        else:
            out.append(f'<rect class="role" x="{r.x0:.1f}" y="{r.y + 2:.1f}" '
                       f'width="{r.x1 - r.x0:.1f}" height="5" rx="2"/>')
            tx = r.x1 + 4
        anchor = ''
        if r.flip:
            tx, anchor = r.x0 - 4, ' text-anchor="end"'
        if r.label is not None:
            out.append(f'<text class="ink" x="{tx:.1f}" y="{r.y + 8:.1f}"{anchor}>'
                       f'{escape(r.label)}</text>')

    out.append('</svg>')
    return '\n'.join(out) + '\n'


def render(data, simple=False):
    """SVG text for timeline data from layout().

    >>> data = {'start': 2000, 'end': 2010, 'now': '2009',
    ...   'jobs': [{'org': 'Acme', 'title': 'Hacker', 'from': '2001',
    ...             'color': '#123456'}],
    ...   'roles': [{'label': 'Chair', 'from': '2002', 'to': '2004'}],
    ...   'milestones': [{'label': 'RFC', 'at': '2003'}]}
    >>> svg = render(data)
    >>> [w in svg for w in ('<svg', 'Acme', 'HACKER', 'Chair', 'RFC')]
    [True, True, True, True, True]
    >>> svg = render(data, simple=True)
    >>> [w in svg for w in ('Acme', 'HACKER', 'Chair', 'RFC')]
    [True, False, False, False]
    """
    return svg(place(data, simple))


def layout(evs, config):
    """Jobs, roles, and milestones for render(), from h-resume events and config.

    >>> evs = [
    ...   {'kind': 'experience', 'name': 'Eng', 'org': 'Acme Corp',
    ...    'start': '2001', 'end': 'Present'},
    ...   {'kind': 'role', 'name': 'Chair', 'org': 'Acme Corp',
    ...    'start': '2002', 'end': '2004'},
    ...   {'kind': 'experience', 'name': 'Dev', 'org': 'Side',
    ...    'start': '2003', 'end': '2004'},
    ...   {'kind': 'education', 'name': 'BS', 'org': 'U',
    ...    'start': '1996', 'end': '2000'},
    ...   {'kind': 'role', 'name': 'RFC', 'org': None, 'start': '2005',
    ...    'end': None}]
    >>> cfg = {'start': 1995, 'end': 2010, 'now': '2009',
    ...        'orgs': {'Acme Corp': {'short': 'Acme', 'color': '#123'},
    ...                 'Side': {'titles': {'Dev': {'below': True}}}}}
    >>> d = layout(evs, cfg)
    >>> d['jobs']
    [{'org': 'Acme', 'title': 'Eng', 'from': '2001', 'color': '#123'}]
    >>> [r['label'] for r in d['roles']]
    ['BS, U', 'Chair', 'Dev, Side']
    >>> d['milestones']
    [{'label': 'RFC', 'at': '2005'}]
    """
    orgs = config.get('orgs', {})
    jobs, roles, milestones = [], [], []
    for ev in evs:
        cfg = orgs.get(ev['org'], {})
        cfg = dict(cfg, **cfg.get('titles', {}).get(ev['name'], {}))
        short = cfg.get('short', ev['org'])
        if ev['kind'] == 'experience' and cfg.get('hide'):
            continue
        main_row = (ev['kind'] == 'experience' and not cfg.get('below')
                    or ev['kind'] == 'education' and cfg.get('above'))
        if main_row:
            job = {'org': short, 'title': cfg.get('title', ev['name']),
                   'from': ev['start']}
            if ev['end'] != 'Present':
                job['to'] = ev['end']
            job['color'] = cfg.get('color', '#888')
            if 'logo' in cfg:
                job['logo'] = cfg['logo']
            jobs.append(job)
            continue
        label = (ev['name'] if ev['kind'] == 'role'
                 else f"{cfg.get('title', ev['name'])}, {short}")
        label = label[:1].upper() + label[1:]
        if label in config.get('omit', []):
            continue
        if ev['end'] is None:
            milestones.append({'label': label, 'at': ev['start']})
        else:
            end = config['now'] if ev['end'] == 'Present' else ev['end']
            role = {'label': label, 'from': ev['start'], 'to': end}
            for g in config.get('lane_groups', []):
                if any(m in label for m in g['match']):
                    role['group'] = g['label']
            if cfg.get('late'):
                role['late'] = True
            if label in config.get('first', []):
                role['first'] = True
            roles.append(role)
    def by_start(item):
        return year(item.get('from') or item['at'])

    return dict(config, jobs=sorted(jobs, key=by_start),
                roles=sorted(roles, key=lambda r: (r.get('late', False),
                                                   not r.get('first', False),
                                                   by_start(r), year(r['to']))),
                milestones=sorted(milestones, key=by_start))


def main(argv, cwd, stdout):
    simple = '--simple' in argv
    config_name, resume_name = [a for a in argv[1:] if a != '--simple']
    config_path = cwd / config_name
    config = json.loads(config_path.read_text(encoding='utf-8'))
    data = layout(events((cwd / resume_name).read_text(encoding='utf-8')), config)
    for job in data['jobs']:
        if 'logo' in job:
            job['logo_svg'] = (config_path.parent / job['logo']).read_text(encoding='utf-8')
    stdout.write(render(data, simple))


if __name__ == '__main__':
    def _script_io():
        from pathlib import Path
        from sys import argv, stdout

        return main(argv=list(argv), cwd=Path.cwd(), stdout=stdout)

    raise SystemExit(_script_io())
