import argparse
import math
import zipfile
from pathlib import Path

from defusedxml import ElementTree


def pcb(source):
    import sexpdata

    board = sexpdata.loads(source.read_text(encoding='utf-8-sig'))

    def prop(part, key):
        return next((item[1:] for item in part if isinstance(item, list) and str(item[0]) == key), [])

    for item in board[1:]:
        if not isinstance(item, list):
            continue
        tag = str(item[0])
        layer = str((prop(item, 'layer') or [''])[0])
        color = {'F.Cu': '#f4b877', 'B.Cu': '#6baafa', 'Edge.Cuts': '#ebf7ff'}.get(layer, '#6ad6bd')
        if tag in ('gr_line', 'gr_rect', 'segment'):
            start, end = prop(item, 'start'), prop(item, 'end')
            if tag == 'gr_rect':
                yield [start, [start[0], end[1]], end, [end[0], start[1]], start], color
            else:
                yield [start, end], color
        elif tag == 'via':
            yield circle(*prop(item, 'at')[:2], prop(item, 'size')[0] / 2), '#ffdf89'
        elif tag in ('zone', 'gr_poly'):
            polygon = prop(item, 'polygon') or item
            points = [point[1:3] for point in prop(polygon, 'pts') if str(point[0]) == 'xy']
            if points:
                yield points + [points[0]], color
        elif tag in ('gr_circle', 'gr_arc'):
            start, end = prop(item, 'center') or prop(item, 'start'), prop(item, 'end')
            if tag == 'gr_circle':
                yield circle(*start, math.dist(start, end)), color
            elif prop(item, 'mid'):
                yield [start, prop(item, 'mid'), end], color


def circle(cx, cy, radius):
    return [
        (cx + radius * math.cos(angle * math.pi / 32), cy + radius * math.sin(angle * math.pi / 32))
        for angle in range(65)
    ]


def xml_curves(source):
    if source.suffix.lower() == '.fcstd':
        with zipfile.ZipFile(source) as archive:
            root = ElementTree.fromstring(archive.read('Document.xml'))
    else:
        root = ElementTree.parse(source).getroot()
    for item in root.iter():
        item.tag = item.tag.split('}')[-1]
    for item in root.iter():
        attrs = item.attrib
        if item.tag == 'LineSegment' and 'StartX' in attrs:
            yield (
                [(float(attrs[label + 'X']), float(attrs[label + 'Y'])) for label in ('Start', 'End')],
                '#84e2cb',
            )
        elif item.tag == 'Circle' and 'Radius' in attrs:
            yield circle(float(attrs['CenterX']), float(attrs['CenterY']), float(attrs['Radius'])), '#93b7ff'
        elif item.tag == 'pointList':
            axis = 'z' if item.findtext('z') else 'y'

            def values(key, node=item):
                return list(map(float, (node.findtext(key) or '').replace(';', ' ').split()))

            yield list(zip(values('x'), values(axis))), '#84e2cb'
    for wing in root.iter('Geom'):
        offset = 0.0
        sweep = 0.0
        for section in wing.iter('XSec'):
            params = {
                node.tag: float(node.get('Value'))
                for node in section.iter()
                if node.tag in {'Span', 'Root_Chord', 'Tip_Chord', 'Sweep'} and node.get('Value')
            }
            if not {'Span', 'Root_Chord', 'Tip_Chord'} <= params.keys():
                continue
            span = params['Span']
            delta = span * math.tan(math.radians(params.get('Sweep', 0)))
            yield (
                [
                    (offset, sweep),
                    (offset + span, sweep + delta),
                    (offset + span, sweep + delta + params['Tip_Chord']),
                    (offset, sweep + params['Root_Chord']),
                    (offset, sweep),
                ],
                '#84e2cb',
            )
            offset += span
            sweep += delta


def render_svg(source, dest):
    curves = list(pcb(source) if source.suffix.lower() == '.kicad_pcb' else xml_curves(source))
    points = [point for curve, _ in curves for point in curve]
    if not points:
        raise ValueError('no supported drawing primitives')
    horizontal, vertical = zip(*points)
    left, top = min(horizontal), min(vertical)
    width, height = max(horizontal) - left, max(vertical) - top
    margin = max(width, height, 0.01) * 0.07
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{left - margin} {top - margin} {width + 2 * margin} {height + 2 * margin}" fill="none" stroke-width="{margin / 32}">'
    ]
    for curve, color in curves:
        coords = ' '.join(f'{float(horizontal)},{float(vertical)}' for horizontal, vertical in curve)
        svg.append(f'<polyline points="{coords}" stroke="{color}"/>')
    dest.write_text('\n'.join(svg + ['</svg>']), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    render_svg(args.source, args.out)
