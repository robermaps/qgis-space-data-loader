"""Request a small sample of every catalogue layer and list the ones that fail.

    python3 scripts/check_sources.py [text to filter ids]
"""
import concurrent.futures
import json
import os
import sys
import urllib.parse
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
AGENT = {'User-Agent': 'planetary-data-loader-check/1.0'}
SRS = {'geographic': 'EPSG:4326', 'north': 'EPSG:32661', 'south': 'EPSG:32761'}


def urls(entry):
    """Sample requests of one layer: deepest zoom for tiles, one image or feature for the rest."""
    service = entry['service']
    if service == 'tiles':
        for zoom in (0, entry['max_zoom']):
            # A tile near the centre of the map, valid in both grids and with both y axes
            column = 2 ** zoom // 2 if entry['grid'] == 'mercator' else 2 ** zoom
            row = 2 ** zoom // 2
            yield entry['url'].format(z=zoom, x=column, y=row)
    elif service == 'wms':
        west, north, east, south = entry['bounds']
        yield entry['url'] + urllib.parse.urlencode({
            'SERVICE': 'WMS', 'VERSION': '1.1.1', 'REQUEST': 'GetMap', 'LAYERS': entry['layer'], 'STYLES': '',
            'SRS': SRS[entry['crs']], 'BBOX': '{},{},{},{}'.format(west, south, east, north),
            'WIDTH': 256, 'HEIGHT': 256, 'FORMAT': 'image/png', 'TRANSPARENT': 'TRUE'})
    elif service == 'wfs':
        yield entry['url'] + '&SERVICE=WFS&VERSION=1.0.0&REQUEST=GetFeature&MAXFEATURES=1&TYPENAME=' + entry['layer']
    elif service == 'carto':
        yield 'https://opmbuilder.carto.com/api/v2/sql?' + urllib.parse.urlencode(
            {'format': 'geojson', 'q': 'select * from {} limit 1'.format(entry['table'])})  # nosec B608
    elif service == 'ogcapi':
        yield entry['url'] + '/items?f=json&limit=1'


def check(entry):
    """Return the id and the problem found, or None."""
    for url in urls(entry):
        for attempt in (0, 1):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as answer:  # nosec B310
                    kind, size = answer.headers.get('content-type', ''), len(answer.read())
                problem = None
                if entry['type'] == 'raster' and not kind.startswith('image/'):
                    problem = 'not an image: ' + kind
                elif size < (1500 if entry['service'] == 'wms' else 100):  # an image without content
                    problem = 'empty answer ({} bytes)'.format(size)
            except OSError as error:
                problem = str(error)
            if not problem:
                break
        if problem:
            return entry['id'], problem, url
    return None


def main():
    """Check the layers and exit with an error if any fails."""
    with open(os.path.join(ROOT, 'planetary_data_loader', 'catalog.json'), encoding='utf-8') as source:
        layers = json.load(source)['layers']
    layers = [entry for entry in layers if not sys.argv[1:] or sys.argv[1] in entry['id']]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        failures = [result for result in pool.map(check, layers) if result]
    for failure in failures:
        print('FAIL', *failure)
    print('{} of {} layers answer'.format(len(layers) - len(failures), len(layers)))
    sys.exit(bool(failures))


if __name__ == '__main__':
    main()
