"""Vector datasets: download, then store as GeoPackage with the CRS of the body.

The services label planetary coordinates as EPSG:4326 (Earth). Each dataset is
saved in the user profile with its real CRS, so projects keep working later.
"""
import json
import os
import re
import tempfile
from urllib.parse import urlencode, urljoin

from qgis.core import (QgsApplication, QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsRectangle,
                       QgsVectorFileWriter, QgsVectorLayer, QgsWkbTypes)

from . import crs as body_crs
from . import net
from .catalog import BODIES

CARTO_SQL = 'https://opmbuilder.carto.com/api/v2/sql'


def folder():
    """Folder of the user profile where downloaded datasets are kept."""
    path = os.path.join(QgsApplication.qgisSettingsDirPath(), 'planetary_data_loader')
    os.makedirs(path, exist_ok=True)
    return path


def _carto(sql, feedback, **params):
    return net.get_json(CARTO_SQL + '?' + urlencode(dict(params, q=sql)), feedback)


def _carto_pages(entry, bbox, feedback, progress):
    # Table names come from the bundled catalogue, bbox values are floats
    table = entry['table']
    where = ''
    if bbox:
        where = ' where the_geom && ST_MakeEnvelope({},{},{},{},4326)'.format(*[float(v) for v in bbox])
    total = int(_carto('select count(*) n from {}{}'.format(table, where), feedback)['rows'][0]['n'])  # nosec B608
    # the_geom_webmercator duplicates the geometry and makes rows too large for the server
    fields = _carto('select * from {} limit 0'.format(table), feedback)['fields']  # nosec B608
    columns = ','.join('"{}"'.format(c.replace('"', '""')) for c in fields if c != 'the_geom_webmercator')
    done = 0
    while done < total:
        sql = 'select {} from {}{} order by cartodb_id limit {} offset {}'.format(  # nosec B608
            columns, table, where, entry['page'], done)
        features = _carto(sql, feedback, format='geojson').get('features')
        if not features:
            raise net.DownloadError('The server sent {} of {} features'.format(done, total))
        yield features
        done += len(features)
        progress(100.0 * done / total)


def _ogcapi_pages(entry, bbox, feedback, progress):
    params = {'f': 'json', 'limit': entry['page']}
    if bbox:
        params['bbox'] = ','.join('{:.6f}'.format(float(v)) for v in bbox)
    url = entry['url'] + '/items?' + urlencode(params)
    done = 0
    while url:
        page = net.get_json(url, feedback)
        yield page['features']
        done += len(page['features'])
        if entry.get('count') and not bbox:
            progress(min(99.0, 100.0 * done / entry['count']))
        # "next" links come relative to the service root and without f=json
        link = next((x['href'] for x in page.get('links', ()) if x.get('rel') == 'next'), None)
        if link and page['features']:
            url = urljoin(entry['url'][:entry['url'].index('/collections/')] + '/', link.lstrip('/'))
            url += '' if 'f=json' in url else '&f=json'
        else:
            url = None


def _write_geojson(pages, path):
    count = 0
    with open(path, 'w', encoding='utf-8') as out:
        out.write('{"type":"FeatureCollection","features":[')
        for features in pages:
            for feature in features:
                feature.pop('id', None)
                out.write((',' if count else '') + json.dumps(feature))
                count += 1
        out.write(']}')
    return count


def download(entry, body, bbox=None, feedback=None, progress=lambda percent: None):
    """Download a dataset and return the path of its GeoPackage. Safe in a background task."""
    with tempfile.TemporaryDirectory(prefix='planetary_') as tmp:
        if entry['service'] == 'wfs':
            # WFS 1.0.0 / GML 2 is the only answer all bodies share, in lon/lat order
            raw = os.path.join(tmp, 'data.gml')
            with open(raw, 'wb') as out:
                out.write(net.get(entry['url'] + '&' + urlencode({
                    'SERVICE': 'WFS', 'VERSION': '1.0.0', 'REQUEST': 'GetFeature', 'TYPENAME': entry['layer']}),
                    feedback))
        else:
            raw = os.path.join(tmp, 'data.geojson')
            pages = {'carto': _carto_pages, 'ogcapi': _ogcapi_pages}[entry['service']]
            if not _write_geojson(pages(entry, bbox, feedback, progress), raw):
                raise net.DownloadError('No features found')
        source = QgsVectorLayer(raw, entry['id'], 'ogr')
        if not source.isValid() or source.featureCount() == 0:
            raise net.DownloadError('No features found')
        source.setCrs(body_crs.body_crs(body))
        if entry['service'] == 'wfs' and source.geometryType() == QgsWkbTypes.GeometryType.PolygonGeometry:
            source = _split_at_180(source)
        return _save(source, entry)


def _whole_ring(ring):
    """Polygon of a ring whose longitudes jump between -180 and 180, with continuous longitudes."""
    points, turn = [ring[0]], 0
    for before, point in zip(ring, ring[1:]):
        step = point.x() - before.x()
        turn -= 360 * round(step / 360) if abs(step) > 180 else 0
        points.append(QgsPointXY(point.x() + turn, point.y()))
    if abs(points[-1].x() - points[0].x()) > 180:  # goes round the body: it contains a pole
        pole = 90 if sum(point.y() for point in ring) > 0 else -90
        points += [QgsPointXY(points[-1].x(), pole), QgsPointXY(points[0].x(), pole), points[0]]
    return QgsGeometry.fromPolygonXY([points]).makeValid()


def _within_180(geometry):
    """The same area between -180 and 180."""
    pieces = []
    for shift in (-720, -360, 0, 360, 720):
        piece = QgsGeometry(geometry)
        piece.translate(shift, 0)
        piece = piece.intersection(QgsGeometry.fromRect(QgsRectangle(-180, -90, 180, 90)))
        if not piece.isEmpty() and piece.area() > 0:
            pieces.append(piece)
    return QgsGeometry.unaryUnion(pieces)


def split_outline(geometry):
    """Outline without the line across the whole map of those that cross the 180 meridian."""
    polygons = geometry.asMultiPolygon() if geometry.isMultipart() else [geometry.asPolygon()]
    edges = [(a, b) for rings in polygons for ring in rings for a, b in zip(ring, ring[1:])]
    if not any(abs(b.x() - a.x()) > 180 for a, b in edges) and geometry.boundingBox().xMaximum() <= 180.001:
        return geometry
    parts = []
    for rings in polygons:
        part = _within_180(_whole_ring(rings[0]))
        for ring in rings[1:]:  # holes, but some outlines store another piece as a hole
            part = part.symDifference(_within_180(_whole_ring(ring)))
        parts.append(part)
    result = QgsGeometry.unaryUnion(parts)
    result.convertGeometryCollectionToSubclass(QgsWkbTypes.GeometryType.PolygonGeometry)
    result.convertToMultiType()
    return geometry if result.isEmpty() else result


def _split_at_180(source):
    """Copy of the layer with its outlines cut at the 180 meridian."""
    result = QgsVectorLayer('MultiPolygon', source.name(), 'memory')
    result.setCrs(source.crs())
    result.dataProvider().addAttributes(source.fields().toList())
    result.updateFields()
    features = []
    for feature in source.getFeatures():
        copy = QgsFeature(result.fields())
        copy.setAttributes(feature.attributes())
        if feature.hasGeometry():
            geometry = split_outline(feature.geometry())
            geometry.convertToMultiType()
            copy.setGeometry(geometry)
        features.append(copy)
    added, _ = result.dataProvider().addFeatures(features)
    if not added:
        raise net.DownloadError('The outlines could not be stored')
    return result


def _save(source, entry):
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = 'GPKG'
    options.layerName = entry['id']
    options.layerOptions = ['FID=gpkg_fid']
    base = os.path.join(folder(), re.sub(r'[^\w-]', '_', entry['id']))
    # Never overwrite: an open project may be using the previous download
    path, number = base + '.gpkg', 1
    while os.path.exists(path):
        number += 1
        path = '{}_{}.gpkg'.format(base, number)
    result = QgsVectorFileWriter.writeAsVectorFormatV3(
        source, path, QgsProject.instance().transformContext(), options)
    if result[0] != QgsVectorFileWriter.WriterError.NoError:
        raise net.DownloadError(result[1])
    return path


def layer(path, entry, suffix=''):
    """Open a downloaded dataset as a layer."""
    result = QgsVectorLayer('{}|layername={}'.format(path, entry['id']), entry['name'] + suffix, 'ogr')
    if result.isValid():  # the GeoPackage does not keep the IAU code
        result.setCrs(body_crs.body_crs(BODIES[entry['body']]))
    return result
