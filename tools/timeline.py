"""Render a career timeline SVG from an h-resume, after mnot's résumé timeline.

Jobs are blocks above a year axis; roles are thin bars below it.
The facts come from the h-resume; timeline.json says only how to draw them.

Usage: python timeline.py [--simple] timeline.json resume.html > timeline.svg

--simple draws only the employer and school bars, named, over the axis.
Logo paths in timeline.json are relative to timeline.json.

@see https://mnot.net/personal/resume/
"""

import base64
import json
import re
import posixpath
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


def job_lanes(jobs):
    """Lanes for job blocks: (x0, x1, fte) triples, in drawing order.

    A part-time job (fte < 1) shares the lane of the job it overlaps,
    drawn over the top fraction of that job's block.

    >>> job_lanes([(0, 10, 1), (5, 15, 1), (6, 8, 0.4)])
    [0, 1, 1]
    """
    full = [(i, (x0, x1)) for i, (x0, x1, fte) in enumerate(jobs) if fte == 1]
    lanes = dict(zip([i for i, _ in full], pack([sp for _, sp in full])))
    for i, (x0, x1, fte) in enumerate(jobs):
        if fte < 1:
            hosts = [j for j, (h0, h1) in full if h0 <= x0 < h1]
            lanes[i] = lanes[hosts[-1]] if hosts else 0
    return [lanes[i] for i in range(len(jobs))]


def render(data, simple=False):
    """SVG text for timeline data (see timeline.json).

    simple: just the employer and school bars, named, over the axis.

    >>> svg = render({'start': 2000, 'end': 2010, 'now': '2009',
    ...   'jobs': [{'org': 'Acme', 'title': 'Hacker', 'from': '2001',
    ...             'color': '#123456'}],
    ...   'roles': [{'label': 'Chair', 'from': '2002', 'to': '2004'},
    ...             {'label': 'BS', 'at': '2000-06'}]})
    >>> svg.startswith('<svg') and 'Acme' in svg and 'HACKER' in svg
    True
    >>> svg = render({'start': 2000, 'end': 2010, 'now': '2009',
    ...   'jobs': [{'org': 'Acme', 'title': 'Hacker', 'from': '2001',
    ...             'color': '#123456'}],
    ...   'roles': [{'label': 'Chair', 'from': '2002', 'to': '2004'}]},
    ...   simple=True)
    >>> 'Acme' in svg, 'HACKER' in svg, 'Chair' in svg
    (True, False, False)
    """
    if simple:
        data = dict(data, roles=[], milestones=[])
    t0, t1 = data['start'], data['end']
    now = year(data['now'])

    def x(t):
        return MARGIN + (t - t0) / (t1 - t0) * (WIDTH - 2 * MARGIN)

    jobs = [(j, x(year(j['from'])), x(year(j['to']) if 'to' in j else now))
            for j in data['jobs']]
    # labels sit above each block, left-aligned at its start
    label_spans = [(x0, x0 + 4 + max(0 if simple else text_width(j['title'].upper()),
                                     text_width(j['org'])) + 6)
                   for j, x0, _ in jobs]
    overlap = x(t0 + OVERLAP_YEARS) - x(t0)  # drawn over the previous job's tail
    block_lanes = job_lanes([(x0 + overlap, x1, j.get('fte', 1))
                             for j, x0, x1 in jobs])
    label_lanes = pack(label_spans)
    n_label = max(label_lanes) + 1
    n_block = max(block_lanes) + 1

    label_h = (1 if simple else 2) * (FONT + 2)
    axis_y = TOP + n_label * label_h + n_block * JOB_H + 8

    roles = []
    for r in data['roles']:
        if 'at' in r:
            x0 = x1 = x(year(r['at']))
        else:
            x0, x1 = x(year(r['from'])), x(year(r['to']))
        roles.append((r, x0, x1, flips(x1, r['label'])))
    # a lane group's bars share one lane and one label, after its last bar
    keys = [r.get('group') or i for i, (r, *_) in enumerate(roles)]
    order = list(dict.fromkeys(keys))
    last = {k: i for i, k in enumerate(keys)}
    shown = [last[k] == i if isinstance(k, str) else True
             for i, k in enumerate(keys)]

    def span(i):
        r, x0, x1, flip = roles[i]
        label = keys[i] if isinstance(keys[i], str) else r['label']
        return (role_span(x0, x1, label, flip) if shown[i]
                else (x0 - 4, x1 + 4))

    def pack_part(ks):
        return pack_groups([[span(i) for i, k2 in enumerate(keys) if k2 == k]
                            for k in ks])

    # late roles go below all the others
    is_late = {k: roles[keys.index(k)][0].get('late', False) for k in order}
    early = [k for k in order if not is_late[k]]
    late = [k for k in order if is_late[k]]
    early_lanes = pack_part(early)
    floor = max(early_lanes, default=-1) + 1
    group_lanes = early_lanes + [floor + n for n in pack_part(late)]
    order = early + late
    lane_of = dict(zip(order, group_lanes))
    role_lanes = [lane_of[k] for k in keys]
    marks = []
    for m in data.get('milestones', []):
        mx = x(year(m['at']))
        w = text_width(m['label'], MARK_FONT)
        left = m['label'] in data.get('label_left', [])
        marks.append((m, mx, left or mx + 6 + w > WIDTH - MARGIN))
    mark_lanes = pack_dated([(role_span(mx, mx, m['label'], flip, MARK_FONT),
                              flip)
                             for m, mx, flip in marks])
    marks_y = axis_y + AXIS_LABEL_H + 2
    n_mark = max(mark_lanes) + 1 if marks else 0
    roles_y = marks_y + n_mark * MARK_H + 6
    height = (roles_y + (max(role_lanes) + 1) * LANE_H + 4 if roles
              else axis_y + AXIS_LABEL_H)

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
        f'height="{height:.0f}" viewBox="0 0 {WIDTH} {height:.0f}" '
        f'font-family="Helvetica, Arial, sans-serif" font-size="{FONT}">',
        '<style>.ink{fill:#222}.halo{paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round}'
        '.rule{stroke:#222}.role{fill:#666}'
        '@media (prefers-color-scheme: dark){.ink{fill:#ddd}'
        '.rule{stroke:#ddd}.role{fill:#aaa}.halo{stroke:#0d1117}}</style>',
        '<defs><linearGradient id="ongoing"><stop offset="0.7" '
        'stop-color="#fff" stop-opacity="1"/><stop offset="1" '
        'stop-color="#fff" stop-opacity="0"/></linearGradient>'
        '<mask id="fade" maskContentUnits="objectBoundingBox">'
        '<rect width="1" height="1" fill="url(#ongoing)"/></mask></defs>',
    ]

    leaders, labels = [], []
    for (j, x0, x1), bl, ll in zip(jobs, block_lanes, label_lanes):
        top = TOP + n_label * label_h + (n_block - 1 - bl) * JOB_H
        fade = '' if 'to' in j else ' mask="url(#fade)"'
        out.append(f'<rect x="{x0:.1f}" y="{top:.1f}" width="{x1 - x0 - 1:.1f}"'
                   f' height="{(JOB_H - 2) * j.get("fte", 1):.1f}" fill="{j["color"]}"{fade}>'
                   f'<title>{escape(j["title"])}, {escape(j["org"])}</title>'
                   f'</rect>')
        if 'logo_svg' in j:
            out += badge(j['logo_svg'], x0, top, x1 - x0 - 1)
        ty = TOP + (n_label - 1 - ll) * label_h + FONT
        leaders.append(f'<line class="rule" x1="{x0 + 0.5:.1f}" y1="{ty - FONT:.1f}"'
                       f' x2="{x0 + 0.5:.1f}" y2="{axis_y:.1f}" stroke-width="1"/>')
        if not simple:
            labels.append(f'<text class="ink halo" x="{x0 + 4:.1f}" y="{ty:.1f}">'
                          f'{escape(j["title"].upper())}</text>')
        org_y = ty if simple else ty + FONT + 2
        labels.append(f'<text class="ink halo" x="{x0 + 4:.1f}" y="{org_y:.1f}"'
                      f' font-weight="bold">{escape(j["org"])}</text>')

    out += leaders + labels
    out.append(f'<line class="rule" x1="{MARGIN}" y1="{axis_y:.1f}" '
               f'x2="{WIDTH - MARGIN}" y2="{axis_y:.1f}" stroke-width="1"/>')
    for yr in range(t0, t1 + 1, 2):
        xx = x(yr)
        out.append(f'<line class="rule" x1="{xx:.1f}" y1="{axis_y:.1f}" '
                   f'x2="{xx:.1f}" y2="{axis_y + 4:.1f}"/>')
        out.append(f'<text class="ink" x="{xx:.1f}" y="{axis_y + 13:.1f}" '
                   f'text-anchor="middle" font-size="8">{yr}</text>')

    for (m, mx, flip), lane in zip(marks, mark_lanes):
        out.append(f'<line x1="{mx:.1f}" y1="{axis_y - 7:.1f}" x2="{mx:.1f}" '
                   f'y2="{axis_y - 1:.1f}" stroke="#fff" stroke-width="1.5"/>')
        y = marks_y + lane * MARK_H
        out.append(f'<path class="ink" d="M{mx:.1f},{y:.1f} l3,6 h-6 z"/>')
        tx, anchor = (mx - 5, ' text-anchor="end"') if flip else (mx + 5, '')
        out.append(f'<text class="ink" x="{tx:.1f}" y="{y + 7:.1f}"{anchor} '
                   f'font-size="{MARK_FONT}" font-style="italic">'
                   f'{escape(m["label"])}</text>')

    for (r, x0, x1, flip), lane, show in zip(roles, role_lanes, shown):
        y = roles_y + lane * LANE_H
        if x1 == x0:
            out.append(f'<circle class="role" cx="{x0:.1f}" cy="{y + 4:.1f}" r="3"/>')
            tx = x0 + 6
        else:
            out.append(f'<rect class="role" x="{x0:.1f}" y="{y + 2:.1f}" '
                       f'width="{x1 - x0:.1f}" height="5" rx="2"/>')
            tx = x1 + 4
        anchor = ''
        if flip:
            tx, anchor = x0 - 4, ' text-anchor="end"'
        if show:
            out.append(f'<text class="ink" x="{tx:.1f}" y="{y + 8:.1f}"{anchor}>'
                       f'{escape(r.get("group", r["label"]))}</text>')

    out.append('</svg>')
    return '\n'.join(out) + '\n'


def layout(evs, config):
    """Jobs and roles for render(), from h-resume events and config.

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
            for k in ('fte', 'logo'):
                if k in cfg:
                    job[k] = cfg[k]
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


def main(argv, read_text, stdout):
    simple = '--simple' in argv
    config_path, resume_path = [a for a in argv[1:] if a != '--simple']
    config = json.loads(read_text(config_path))
    data = layout(events(read_text(resume_path)), config)
    for job in data['jobs']:
        if 'logo' in job:
            job['logo_svg'] = read_text(posixpath.join(
                posixpath.dirname(config_path), job['logo']))
    stdout.write(render(data, simple))


if __name__ == '__main__':
    import sys

    from pathlib import Path

    main(sys.argv, lambda p: Path(p).read_text(encoding='utf-8'), sys.stdout)
