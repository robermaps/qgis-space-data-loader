"""Online search in NASA Solar System Treks and the USGS STAC catalogue.

Results have the same form as the entries of the bundled catalogue.
"""
import re
from urllib.parse import quote, urlencode

from . import net
from .catalog import summary

TREK = 'https://trek.nasa.gov/'
STAC = 'https://stac.astrogeology.usgs.gov/api/'
LIMIT = 100

# Bodies with a search service in Treks, and their folder in the tile server
TREK_BODIES = {'moon': 'Moon', 'mars': 'Mars', 'mercury': 'Mercury', 'venus': 'Venus', 'vesta': 'Vesta',
               'ceres': 'Ceres', 'titan': 'Titan', 'io': 'Io', 'europa': 'Europa', 'ganymede': 'Ganymede'}
STAC_BODIES = ('moon', 'mars', 'europa')


def _bbox(value):
    try:
        numbers = [float(v) for v in value.split(',')]
    except (AttributeError, ValueError):
        return None
    return numbers if len(numbers) == 4 else None


def _overlap(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _has_words(doc, words):
    fields = ('title', 'productLabel', 'description', 'mission', 'instrument', 'productCat1', 'productCat2', 'coverage')
    text = ' '.join(str(doc.get(field) or '') for field in fields).lower()
    # A number has to be the whole number: the 17 of Apollo 17 is not in 2017
    return all(re.search(r'(?<!\d){}(?!\d)'.format(word) if word.isdigit() else re.escape(word), text)
               for word in words)


def trek(body_id, text='', bbox=None, feedback=None):
    """Tiled products of NASA Treks whose text matches."""
    # facetValues is a list separated by "|" that the service expects encoded
    params = {'start': 0, 'rows': 2000, 'facetKeys': 'itemType|serviceTypes',
              'facetValues': 'product|Mosaic'}
    if text.strip():  # an empty key makes the service fail
        params['key'] = text.strip()
    url = '{}{}/TrekServices/ws/index/eq/searchItems?{}'.format(TREK, body_id, urlencode(params, quote_via=quote))
    docs, words = net.get_json(url, feedback)['response']['docs'], text.lower().split()
    if len(words) > 1:  # the service answers with the products that have any of them
        docs = [doc for doc in docs if _has_words(doc, words)]
    results = []
    for doc in docs:
        extent = _bbox(doc.get('bbox'))
        if 'Mosaic' not in doc.get('serviceTypes', ()) or (bbox and extent and not _overlap(bbox, extent)):
            continue
        label = doc['productLabel']
        results.append({
            'id': 'trek:' + label, 'name': doc.get('title') or label, 'body': body_id, 'provider': 'trek',
            'type': 'raster', 'service': 'trek', 'extent': extent,
            'credit': doc.get('mission') or doc.get('instrument'),
            'url': '{}tiles/{}/EQ/{}'.format(TREK, TREK_BODIES[body_id], quote(label)),
            'description': summary(doc.get('description'))})
        if len(results) == LIMIT:
            break
    return results


def resolve_trek(entry, feedback=None):
    """Complete a Treks result with the image format and zoom levels of its tiles."""
    missing = 'NASA Treks lists this product but does not serve its tiles'
    try:
        text = net.get(entry['url'] + '/1.0.0/WMTSCapabilities.xml', feedback).decode('utf-8', 'replace')
    except net.DownloadError as error:
        raise net.DownloadError('{} ({})'.format(missing, error)) from error
    extension = re.search(r'\{TileCol\}\.(\w+)', text)
    levels = [int(z) for z in re.findall(r'<TileMatrix>\s*<ows:Identifier>(\d+)<', text)]
    if not extension or not levels:
        raise net.DownloadError(missing)
    return dict(entry, service='tiles', grid='geographic', max_zoom=max(levels),
                # Treks centres its Titan products on 180 degrees
                lon_shift=180 if entry['body'] == 'titan' else 0,
                url=entry['url'] + '/1.0.0/default/default028mm/{z}/{y}/{x}.' + extension.group(1))


def stac(body_id, text='', bbox=None, feedback=None):
    """Cloud-optimised GeoTIFFs of the USGS STAC catalogue inside bbox."""
    collections = {}
    for item in net.get_json(STAC + 'collections', feedback)['collections']:
        targets = [t.lower() for t in item.get('summaries', {}).get('ssys:targets', ())]
        if body_id in targets and not item['id'].endswith('_test'):
            collections[item['id']] = item['title']
    words = text.lower().split()
    chosen = [c for c, title in collections.items() if all(w in (c + ' ' + title).lower() for w in words)]
    if not chosen:
        return []
    params = {'collections': ','.join(chosen), 'limit': LIMIT}
    if bbox:
        params['bbox'] = ','.join('{:.6f}'.format(v) for v in bbox)
    results = []
    for item in net.get_json(STAC + 'search?' + urlencode(params), feedback)['features']:
        for key, asset in item['assets'].items():
            if 'geotiff' not in (asset.get('type') or '') or not asset['href'].startswith('https://'):
                continue
            results.append({
                'id': 'stac:{}_{}'.format(item['id'], key), 'body': body_id, 'provider': 'usgs_ard',
                'name': '{} - {}'.format(asset.get('title') or key, item['id']), 'type': 'raster',
                'service': 'cog', 'url': asset['href'], 'credit': collections.get(item['collection']),
                'description': summary(item['properties'].get('description'))})
    return results
