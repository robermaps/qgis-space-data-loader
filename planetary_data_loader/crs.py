"""Coordinate reference systems of the bodies.

Every layer uses a spherical, planetocentric, east-positive system of its own
body: the IAU_2015 code when PROJ has it, otherwise the same definition built
from the radius in the catalogue. Projected systems share that datum, so PROJ
accepts transformations between layers of one body.
"""
import re

from qgis.core import Qgis, QgsCoordinateReferenceSystem, QgsProject

_DATUM = re.compile(r'DATUM\["([^"]+)",\s*ELLIPSOID\["([^"]+)",\s*([0-9.]+)')

_BASE = ('{keyword}["{name} (2015) - Sphere / Ocentric",DATUM["{datum}",ELLIPSOID["{ellipsoid}",{radius},0,'
         'LENGTHUNIT["metre",1]]],PRIMEM["Reference Meridian",0,ANGLEUNIT["degree",0.0174532925199433]]')
_LATLON = (',CS[ellipsoidal,2],AXIS["geodetic latitude (Lat)",north,ORDER[1],ANGLEUNIT["degree",0.0174532925199433]],'
           'AXIS["geodetic longitude (Lon)",east,ORDER[2],ANGLEUNIT["degree",0.0174532925199433]]]')
_DEGREE = 'ANGLEUNIT["degree",0.0174532925199433]'
_METRE = 'LENGTHUNIT["metre",1]'

# kind: (title, method, latitude of origin, axes)
_PROJECTIONS = {
    'mercator': ('Mercator', 'METHOD["Mercator (variant A)",ID["EPSG",9804]]', 0,
                 'AXIS["easting (X)",east,ORDER[1],{0}],AXIS["northing (Y)",north,ORDER[2],{0}]'),
    'north': ('North Polar', 'METHOD["Polar Stereographic (variant A)",ID["EPSG",9810]]', 90,
              'AXIS["easting (X)",south,MERIDIAN[90,{1}],ORDER[1],{0}],'
              'AXIS["northing (Y)",south,MERIDIAN[180,{1}],ORDER[2],{0}]'),
    'south': ('South Polar', 'METHOD["Polar Stereographic (variant A)",ID["EPSG",9810]]', -90,
              'AXIS["easting (X)",north,MERIDIAN[90,{1}],ORDER[1],{0}],'
              'AXIS["northing (Y)",north,MERIDIAN[0,{1}],ORDER[2],{0}]'),
}


def _wkt2(crs):
    variant = Qgis.CrsWktVariant.Preferred if hasattr(Qgis, 'CrsWktVariant') \
        else QgsCoordinateReferenceSystem.WktVariant.WKT_PREFERRED
    return crs.toWkt(variant)


def datum(body):
    """Return (datum name, ellipsoid name, radius in metres) of a catalogue body."""
    if body.get('iau'):
        crs = QgsCoordinateReferenceSystem('IAU_2015:{}'.format(body['iau']))
        match = _DATUM.search(_wkt2(crs)) if crs.isValid() else None
        if match:
            return match.group(1), match.group(2), float(match.group(3))
    name = '{} (2015) - Sphere'.format(body['name'])
    return name, name, float(body['radius'])


def body_crs(body, kind='geographic'):
    """CRS of the body; kind is geographic, mercator, north or south."""
    if kind == 'geographic' and body.get('iau'):
        crs = QgsCoordinateReferenceSystem('IAU_2015:{}'.format(body['iau']))
        if crs.isValid():
            return crs
    return QgsCoordinateReferenceSystem.fromWkt(body_wkt(body, kind))


def body_wkt(body, kind='geographic', scale=1):
    """WKT2 definition of the CRS returned by body_crs(); scale is the factor at the origin of projected ones."""
    datum_name, ellipsoid, radius = datum(body)
    values = {'name': body['name'], 'datum': datum_name, 'ellipsoid': ellipsoid, 'radius': repr(radius)}
    if kind == 'geographic':
        return _BASE.format(keyword='GEOGCRS', **values) + _LATLON
    title, method, latitude, axes = _PROJECTIONS[kind]
    return (
        'PROJCRS["{name} (2015) - Sphere / {title}",{base}],CONVERSION["{title}",{method},'
        'PARAMETER["Latitude of natural origin",{lat},{deg}],PARAMETER["Longitude of natural origin",0,{deg}],'
        'PARAMETER["Scale factor at natural origin",{scale!r},SCALEUNIT["unity",1]],'
        'PARAMETER["False easting",0,{m}],PARAMETER["False northing",0,{m}]],CS[Cartesian,2],{axes}]'
    ).format(name=body['name'], title=title, base=_BASE.format(keyword='BASEGEOGCRS', **values), method=method,
             lat=latitude, scale=scale, deg=_DEGREE, m=_METRE, axes=axes.format(_METRE, _DEGREE))


def same_body(crs, body):
    """True if crs belongs to the body (compares the sphere radius)."""
    match = _DATUM.search(_wkt2(crs)) if crs.isValid() else None
    return bool(match) and abs(float(match.group(3)) - datum(body)[2]) < 1


def use_in_project(crs):
    """Set the project CRS and its measuring ellipsoid."""
    project = QgsProject.instance()
    # QGIS reacts to each change separately: without ellipsoid in between, it never pairs two bodies
    project.setEllipsoid('NONE')
    project.setCrs(crs, False)
    fix_ellipsoid()


def fix_ellipsoid():
    """Give the project the sphere of its CRS by its radius.

    QGIS 3.44 cannot measure on a sphere given by its IAU code (the result is NaN).
    """
    project = QgsProject.instance()
    match = _DATUM.search(_wkt2(project.crs())) if project.crs().isValid() else None
    if match:
        project.setEllipsoid('PARAMETER:{0}:{0}'.format(float(match.group(3))))
