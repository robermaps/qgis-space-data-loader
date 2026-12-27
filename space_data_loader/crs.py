"""Coordinate reference systems of the bodies.

Every layer uses a spherical, planetocentric, east-positive system of its own
body: the IAU_2015 code when PROJ has it, otherwise the same definition built
from the radius in the catalogue. Projected systems share that datum, so PROJ
accepts transformations between layers of one body.
"""
import re

from qgis.core import Qgis, QgsCoordinateReferenceSystem, QgsEllipsoidUtils, QgsProject

_DATUM = re.compile(r'DATUM\["([^"]+)",\s*ELLIPSOID\["([^"]+)",\s*([0-9.]+)')

# Works too for the WGS 84 ensemble, which has no DATUM
_RADIUS = re.compile(r'ELLIPSOID\["[^"]+",\s*([0-9.]+)')

# The units need their codes: without them QGIS cannot take the degrees out of a projected system
_DEGREE = 'ANGLEUNIT["degree",0.0174532925199433,ID["EPSG",9122]]'
_METRE = 'LENGTHUNIT["metre",1,ID["EPSG",9001]]'
_BASE = ('{keyword}["{name} (2015) - Sphere / Ocentric",DATUM["{datum}",ELLIPSOID["{ellipsoid}",{radius},0,'
         + _METRE + ']],PRIMEM["Reference Meridian",0,' + _DEGREE + ']')
_LATLON = (',CS[ellipsoidal,2],AXIS["geodetic latitude (Lat)",north,ORDER[1],' + _DEGREE + '],'
           'AXIS["geodetic longitude (Lon)",east,ORDER[2],' + _DEGREE + ']]')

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


# Offset of the IAU_2015 codes on the sphere
_CODES = {'geographic': 0, 'mercator': 90}

# Names that QGIS shows for the systems of other bodies used in this session
_SEEN = set()


def _wkt2(crs):
    return crs.toWkt(Qgis.CrsWktVariant.Preferred)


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
    if kind in _CODES and body.get('iau'):
        crs = QgsCoordinateReferenceSystem('IAU_2015:{}'.format(body['iau'] + _CODES[kind]))
        if crs.isValid():
            return crs
    return QgsCoordinateReferenceSystem.fromWkt(body_wkt(body, kind))


def body_wkt(body, kind='geographic', scale=1):
    """WKT2 definition of the CRS returned by body_crs(); scale is the factor at the origin of projected ones."""
    datum_name, ellipsoid, radius = datum(body)
    values = {'name': body['name'], 'datum': datum_name, 'ellipsoid': ellipsoid, 'radius': repr(radius)}
    if kind == 'geographic':
        return _BASE.format(keyword='GEOGCRS', **values) + _LATLON
    if kind == 'mercator' and body.get('iau'):
        crs = QgsCoordinateReferenceSystem('IAU_2015:{}'.format(body['iau'] + _CODES[kind]))
        if crs.isValid():
            return _wkt2(crs)
    title, method, latitude, axes = _PROJECTIONS[kind]
    return (
        'PROJCRS["{name} (2015) - Sphere / {title}",{base}],CONVERSION["{title}",{method},'
        'PARAMETER["Latitude of natural origin",{lat},{deg}],PARAMETER["Longitude of natural origin",0,{deg}],'
        'PARAMETER["Scale factor at natural origin",{scale!r},SCALEUNIT["unity",1,ID["EPSG",9201]]],'
        'PARAMETER["False easting",0,{m}],PARAMETER["False northing",0,{m}]],CS[Cartesian,2],{axes}]'
    ).format(name=body['name'], title=title, base=_BASE.format(keyword='BASEGEOGCRS', **values), method=method,
             lat=latitude, scale=scale, deg=_DEGREE, m=_METRE, axes=axes.format(_METRE, _DEGREE))


def same_body(crs, body):
    """True if crs belongs to the body (compares the sphere radius)."""
    match = _DATUM.search(_wkt2(crs)) if crs.isValid() else None
    return bool(match) and abs(float(match.group(3)) - datum(body)[2]) < 1


def in_degrees(crs):
    """True for geographic systems.

    QGIS answers False in isGeographic() for the ones without a code, but knows their units.
    """
    return crs.isValid() and crs.mapUnits() == Qgis.DistanceUnit.Degrees


def is_mercator(crs):
    """True for the projection of the usual web maps, on any body."""
    return crs.isValid() and '+proj=merc ' in crs.toProj()


def _radius(crs):
    match = _RADIUS.search(_wkt2(crs)) if crs.isValid() else None
    return float(match.group(1)) if match else None


def _definition(crs):
    """PROJ definition of a projected CRS as a pipeline step."""
    unused = ('+type=crs', '+no_defs', '+wktext', '+nadgrids=@null')
    return ' '.join(part for part in crs.toProj().split() if part not in unused)


def _operation(source, target):
    """PROJ operation between systems of different bodies, where no real one exists.

    Metres stay metres, so projected maps of two bodies keep their relative size, and
    degrees stay degrees. Degrees and metres are related with the sphere of the body
    in degrees or, if that side is only the reference of the Earth, of the other one.
    """
    if in_degrees(source) == in_degrees(target):
        return '+proj=noop'
    degrees, metres = (source, target) if in_degrees(source) else (target, source)
    if abs(_radius(degrees) - 6378137) < 1:
        projection = _definition(metres)
    else:
        projection = '+proj=merc +R={!r}'.format(_radius(degrees))
    if in_degrees(source):
        return '+proj=pipeline +step +proj=unitconvert +xy_in=deg +xy_out=rad +step ' + projection
    return '+proj=pipeline +step +inv {} +step +proj=unitconvert +xy_in=rad +xy_out=deg'.format(projection)


def relate(crs=None):
    """Tell the project how to place its layers, and crs, next to the systems of other bodies.

    Otherwise QGIS draws them untransformed anyway, but with an error for each pair,
    and QGIS 3.44 also compares every system with the reference of the Earth.
    """
    project = QgsProject.instance()
    found = [layer.crs() for layer in project.mapLayers().values()] + [project.crs()] + ([crs] if crs else [])
    # Once each: this runs every time the project changes
    layers = list({system.authid() or _wkt2(system): system for system in found if system.isValid()}.values())
    planets = [system for system in layers if _radius(system) and abs(_radius(system) - 6378137) > 100000]
    if not planets:
        return
    systems = [QgsCoordinateReferenceSystem('EPSG:4326'), QgsCoordinateReferenceSystem('EPSG:3857')]
    systems += [system for system in layers if _radius(system)]
    if Qgis.versionInt() < 40000:
        # Without a code, these can hide other pairs in the sorted list of QGIS 4, which does not need them
        names = {'EPSG:7030', project.ellipsoid()}
        names.update('PARAMETER:{0}:{0}'.format(_radius(system)) for system in planets)
        spheres = [QgsEllipsoidUtils.ellipsoidParameters(name).crs for name in names]
        systems += [sphere for sphere in spheres if sphere.isValid() and _radius(sphere)]
        planets += [sphere for sphere in spheres if sphere.isValid() and _radius(sphere)]
        _SEEN.update(system.userFriendlyIdentifier(Qgis.CrsIdentifierType.ShortString) for system in planets
                     if abs(_radius(system) - 6378137) > 100000)
    pairs = [(planet, system) for planet in planets for system in systems
             if abs(_radius(system) - _radius(planet)) >= 1]
    context = project.transformContext()
    # Early test versions took degrees without a code for metres: replace those rules, saved in the project
    wrong = [pair for pair in pairs if in_degrees(pair[0]) != in_degrees(pair[1]) and context.hasTransform(*pair)
             and context.calculateCoordinateOperation(*pair) == '+proj=noop']
    for source, target in wrong:
        context.removeCoordinateOperation(source, target)
        context.removeCoordinateOperation(target, source)
    if not wrong and all(context.hasTransform(*pair) for pair in pairs):
        return
    # A pair can also be hidden by systems without a code; the other direction makes it visible
    for _ in range(4):
        for source, target in pairs:
            if not context.hasTransform(source, target):
                # Without fallback: near the poles QGIS would look for a real operation again
                context.addCoordinateOperation(source, target, _operation(source, target), False)
        pairs = [(target, source) for source, target in pairs]
    project.setTransformContext(context)


def is_false_alarm(first, second):
    """True if QGIS could not convert the Earth, or another body, to a body that has been in the project."""
    return bool(_SEEN & {first, second}) and {first, second} <= _SEEN | {'EPSG:4326', 'EPSG:3857'}


def use_in_project(crs):
    """Set the project CRS and its measuring ellipsoid."""
    project = QgsProject.instance()
    # QGIS reacts to each change separately: without ellipsoid in between, it never pairs two bodies
    project.setEllipsoid('NONE')
    project.setCrs(crs, False)
    fix_ellipsoid()


def use_earth_mercator():
    """Set the usual web map system, where bodies side by side keep their size in metres."""
    project = QgsProject.instance()
    project.setEllipsoid('NONE')
    project.setCrs(QgsCoordinateReferenceSystem('EPSG:3857'), True)


def fix_ellipsoid():
    """Give the project the sphere of its CRS by its radius.

    QGIS 3.44 cannot measure on a sphere given by its IAU code (the result is NaN).
    """
    project = QgsProject.instance()
    match = _DATUM.search(_wkt2(project.crs())) if project.crs().isValid() else None
    if match:
        project.setEllipsoid('PARAMETER:{0}:{0}'.format(float(match.group(3))))
