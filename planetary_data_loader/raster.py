"""Raster layers, opened through GDAL so each one carries the CRS of its body.

The QGIS XYZ provider always assumes the Earth's Web Mercator, which makes
distances wrong on other bodies. GDAL's WMS driver takes the tile grid and the
CRS explicitly, and the definition is stored in the project file.
"""
import html
import math

from osgeo import gdal
from qgis.core import QgsDataProvider, QgsProject, QgsRasterLayer

from . import crs as body_crs

USER_AGENT = 'QGIS-Planetary-Data-Loader/1.0'

# Latitude where the Mercator map of a sphere is square
MERCATOR_LIMIT = math.degrees(math.atan(math.sinh(math.pi)))

# Bounds of the tile grids in degrees; projected bounds come from the radius
_WORLD = (-180.0, 90.0, 180.0, -90.0)


def _xml(text):
    return html.escape(text, quote=False)


def _document(service, window, wkt, block, extra=''):
    return ('<GDAL_WMS>{service}<DataWindow>{window}</DataWindow><Projection>{wkt}</Projection>'
            '<BandsCount>4</BandsCount><BlockSizeX>{block}</BlockSizeX><BlockSizeY>{block}</BlockSizeY>'
            '<ZeroBlockHttpCodes>204,404</ZeroBlockHttpCodes>'
            '<ZeroBlockOnServerException>true</ZeroBlockOnServerException>'
            '<Timeout>30</Timeout><MaxConnections>4</MaxConnections><UserAgent>{agent}</UserAgent>{extra}</GDAL_WMS>'
            ).format(service=service, window=window, wkt=_xml(wkt), block=block, agent=USER_AGENT, extra=extra)


def _bounds(bounds):
    return ('<UpperLeftX>{!r}</UpperLeftX><UpperLeftY>{!r}</UpperLeftY>'
            '<LowerRightX>{!r}</LowerRightX><LowerRightY>{!r}</LowerRightY>').format(*[float(b) for b in bounds])


def tiles_source(entry, body):
    """GDAL source of a tile pyramid (Web Mercator or 2x1 geographic grid)."""
    size = entry.get('tile_size', 256)
    level = entry['max_zoom']
    if entry['grid'] == 'mercator':
        half = math.pi * body_crs.datum(body)[2]
        bounds, columns, wkt = (-half, half, half, -half), 1, body_crs.body_wkt(body, 'mercator')
    else:
        bounds, columns, wkt = _WORLD, 2, body_crs.body_wkt(body)
    url = entry['url'].replace('{', '${')
    window = _bounds(bounds) + (
        '<TileLevel>{}</TileLevel><TileCountX>{}</TileCountX><TileCountY>1</TileCountY><YOrigin>{}</YOrigin>'
    ).format(level, columns, 'bottom' if entry.get('tms') else 'top')
    # Without the levels that the server cannot give: one tile with an error leaves the whole map blank
    extra = '<OverviewCount>{}</OverviewCount>'.format(level - entry['min_zoom']) if entry.get('min_zoom') else ''
    source = _document('<Service name="TMS"><ServerUrl>{}</ServerUrl></Service>'.format(_xml(url)),
                       window, wkt, size, extra)
    if entry.get('lon_shift'):
        width, height = columns * size * 2 ** level, size * 2 ** level
        return _swap_halves(source, wkt, width, height)
    return source


def _overviews(width):
    """Reduced versions of a mosaic with pieces; without them QGIS reads it at full size to draw the whole body."""
    levels = [str(2 ** n) for n in range(1, 20) if width / 2 ** n >= 256]
    return '<OverviewList resampling="nearest">{}</OverviewList>'.format(' '.join(levels)) if levels else ''


def _swap_halves(source, wkt, width, height):
    """Mosaics centred on 180 degrees: exchange both halves so 0 is in the centre."""
    half = width // 2
    bands = []
    for band, colour in enumerate(('Red', 'Green', 'Blue', 'Alpha'), 1):
        pieces = ''.join(
            '<SimpleSource><SourceFilename relativeToVRT="0">{src}</SourceFilename><SourceBand>{band}</SourceBand>'
            '<SourceProperties RasterXSize="{w}" RasterYSize="{h}" DataType="Byte" BlockXSize="256" BlockYSize="256"/>'
            '<SrcRect xOff="{a}" yOff="0" xSize="{half}" ySize="{h}"/>'
            '<DstRect xOff="{b}" yOff="0" xSize="{half}" ySize="{h}"/></SimpleSource>'.format(
                src=_xml(source), band=band, w=width, h=height, half=half, a=a, b=b)
            for a, b in ((half, 0), (0, half)))
        bands.append('<VRTRasterBand dataType="Byte" band="{}"><ColorInterp>{}</ColorInterp>{}</VRTRasterBand>'.format(
            band, colour, pieces))
    step = 360.0 / width
    return ('<VRTDataset rasterXSize="{w}" rasterYSize="{h}"><SRS dataAxisToSRSAxisMapping="2,1">{wkt}</SRS>'
            '<GeoTransform>-180,{step!r},0,90,0,{neg!r}</GeoTransform>{bands}{overviews}</VRTDataset>').format(
                w=width, h=height, wkt=_xml(wkt), step=step, neg=-step, bands=''.join(bands),
                overviews=_overviews(width))


def wms_source(entry, body):
    """GDAL source of a USGS map server layer.

    The server labels its systems with Earth codes (4326, 32661, 32761) but the
    coordinates are those of the body, so the label only goes in the request.
    """
    kind = entry.get('crs', 'geographic')
    bounds = entry.get('bounds', _WORLD)
    # A server that projects with another radius draws the same map at another scale
    scale = entry['radius'] / body_crs.datum(body)[2] if entry.get('radius') else 1
    step = entry['resolution']
    if kind == 'geographic':
        step = math.degrees(step / body_crs.datum(body)[2])
    width = max(1, int(round((bounds[2] - bounds[0]) / step)))
    height = max(1, int(round((bounds[1] - bounds[3]) / step)))
    service = ('<Service name="WMS"><Version>1.1.1</Version><ServerUrl>{url}</ServerUrl><SRS>{srs}</SRS>'
               '<ImageFormat>image/png</ImageFormat><Transparent>TRUE</Transparent><Layers>{layer}</Layers>'
               '<Styles></Styles></Service>').format(
                   url=_xml(entry['url']), layer=_xml(entry['layer']),
                   srs={'geographic': 'EPSG:4326', 'north': 'EPSG:32661', 'south': 'EPSG:32761'}[kind])
    window = _bounds(bounds) + '<SizeX>{}</SizeX><SizeY>{}</SizeY>'.format(width, height)
    overviews = max(0, int(math.ceil(math.log(max(width, height) / 512.0, 2)))) if max(width, height) > 512 else 0
    wkt = body_crs.body_wkt(body, kind, scale)
    source = _document(service, window, wkt, 512, '<OverviewCount>{}</OverviewCount>'.format(overviews))
    if entry.get('lon_shift'):
        return _swap_halves(source, wkt, width, height)
    return source


def source(entry, body):
    """GDAL data source string of a raster catalogue entry."""
    if entry['service'] == 'tiles':
        return tiles_source(entry, body)
    if entry['service'] == 'wms':
        return wms_source(entry, body)
    if entry['service'] == 'cog':
        return '/vsicurl/' + entry['url']
    raise ValueError(entry['service'])


def _without_poles(layer):
    """GDAL source of what a square Mercator map shows, for a layer in degrees made by this plugin.

    Up to the pole the map would be stretched without end, much taller than those of other bodies.
    None if there is nothing to cut.
    """
    box = layer.extent()
    top, bottom = min(box.yMaximum(), MERCATOR_LIMIT), max(box.yMinimum(), -MERCATOR_LIMIT)
    if not body_crs.in_degrees(layer.crs()) or not layer.source().startswith(('<', '/vsicurl/')) or top <= bottom \
            or (top == box.yMaximum() and bottom == box.yMinimum()):
        return None
    window = [box.xMinimum(), top, box.xMaximum(), bottom]
    try:
        dataset = gdal.Open(layer.source())
        part = gdal.Translate('', dataset, options=gdal.TranslateOptions(format='VRT', projWin=window)) \
            if dataset else None
    except RuntimeError:  # GDAL raises errors if any other plugin asked for it
        part = None
    if not part:
        return None
    definition = part.GetMetadata('xml:VRT')[0]
    if '<OverviewList' in layer.source() and '<OverviewList' not in definition:
        definition = definition.replace('</VRTDataset>', _overviews(part.RasterXSize) + '</VRTDataset>')
    return definition


def cut_poles(layer):
    """Cut a layer of the project at the latitude where the Mercator map is square."""
    definition = _without_poles(layer)
    if not definition:
        return
    crs, metadata = layer.crs(), layer.metadata().clone()
    options = QgsDataProvider.ProviderOptions()
    options.transformContext = QgsProject.instance().transformContext()
    layer.setDataSource(definition, layer.name(), 'gdal', options, False)
    if layer.crs() != crs:
        layer.setCrs(crs)
    layer.setMetadata(metadata)


def layer(entry, body, square=False):
    """Create the raster layer of a catalogue entry (check isValid()); square cuts it like a Mercator map."""
    result = QgsRasterLayer(source(entry, body), entry['name'], 'gdal')
    if result.isValid() and not result.crs().isValid():
        result.setCrs(body_crs.body_crs(body))
    definition = _without_poles(result) if square and result.isValid() else None
    if definition:
        crs, result = result.crs(), QgsRasterLayer(definition, entry['name'], 'gdal')
        if result.crs() != crs:
            result.setCrs(crs)
    return result
