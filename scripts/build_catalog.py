"""Build planetary_data_loader/catalog.json.

OpenPlanetaryMap, Treks, CTX and the vector datasets are listed here; the USGS
map layers and nomenclature are read from the capabilities of the server.

    python3 scripts/build_catalog.py
"""
import concurrent.futures
import html
import json
import os
import re
import textwrap
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, '..', 'planetary_data_loader', 'catalog.json')
AGENT = {'User-Agent': 'planetary-data-loader-build/1.0'}
USGS = 'https://planetarymaps.usgs.gov/cgi-bin/mapserv?map=/maps/'
OGC = 'https://astrogeology.usgs.gov/pygeoapi/collections/'

PROVIDERS = {
    'opm': {'name': 'OpenPlanetaryMap', 'url': 'https://openplanetarymap.org/', 'credit': 'OpenPlanetaryMap',
            'terms': 'No licence published by OpenPlanetaryMap: ask OpenPlanetary before redistributing'},
    'trek': {'name': 'NASA Solar System Treks', 'url': 'https://trek.nasa.gov/', 'credit': 'NASA Solar System Treks',
             'terms': 'NASA content is generally not copyrighted in the US; credit the mission and institutions'},
    'usgs': {'name': 'USGS Astrogeology maps', 'url': 'https://www.usgs.gov/tools/astro-web-maps',
             'credit': 'USGS Astrogeology Science Center', 'terms': 'Credit USGS and the data source'},
    'usgs_vector': {'name': 'USGS Astrogeology vector data', 'url': 'https://astrogeology.usgs.gov/pygeoapi/',
                    'credit': 'USGS Astrogeology Science Center', 'terms': 'Credit USGS and the data source'},
    'usgs_ard': {'name': 'USGS analysis-ready data (STAC)', 'url': 'https://stac.astrogeology.usgs.gov/',
                 'credit': 'USGS Astrogeology Science Center', 'terms': 'CC0-1.0, as declared in the catalogue'},
    'murray': {'name': 'Murray Lab CTX mosaic', 'url': 'https://murray-lab.caltech.edu/CTX/',
               'credit': 'NASA/JPL/MSSS/The Murray Lab', 'terms': 'Free use of the beta01 mosaic with credit; hosted by Esri'},
}

# id: (name, group, radius in metres, IAU_2015 code of the ocentric sphere or None)
BODIES = {
    'mercury': ('Mercury', 'Mercury', 2440530, 19900), 'venus': ('Venus', 'Venus', 6051800, 29900),
    'moon': ('Moon', 'Earth', 1737400, 30100), 'mars': ('Mars', 'Mars', 3396190, 49900),
    'phobos': ('Phobos', 'Mars', 11080, 40100), 'deimos': ('Deimos', 'Mars', 6200, 40200),
    'ceres': ('Ceres', 'Asteroids', 487300, 200000100), 'vesta': ('Vesta', 'Asteroids', 255000, 200000400),
    'bennu': ('Bennu', 'Asteroids', 245, None), 'ryugu': ('Ryugu', 'Asteroids', 448, None),
    'eros': ('Eros', 'Asteroids', 17000, 200043300), 'gaspra': ('Gaspra', 'Asteroids', 6100, None),
    'ida': ('Ida', 'Asteroids', 15650, None), 'itokawa': ('Itokawa', 'Asteroids', 165, None),
    'mathilde': ('Mathilde', 'Asteroids', 26500, None),
    'jupiter': ('Jupiter', 'Jupiter', 71492000, 59900), 'io': ('Io', 'Jupiter', 1821490, 50100),
    'europa': ('Europa', 'Jupiter', 1560800, 50200), 'ganymede': ('Ganymede', 'Jupiter', 2631200, 50300),
    'callisto': ('Callisto', 'Jupiter', 2410300, 50400), 'amalthea': ('Amalthea', 'Jupiter', 83500, 50500),
    'thebe': ('Thebe', 'Jupiter', 49300, 51400), 'adrastea': ('Adrastea', 'Jupiter', 8200, 51500),
    'aitne': ('Aitne', 'Jupiter', 1500, None),
    'saturn': ('Saturn', 'Saturn', 60268000, 69900), 'mimas': ('Mimas', 'Saturn', 198200, 60100),
    'enceladus': ('Enceladus', 'Saturn', 252100, 60200), 'tethys': ('Tethys', 'Saturn', 531000, 60300),
    'dione': ('Dione', 'Saturn', 561400, 60400), 'rhea': ('Rhea', 'Saturn', 763500, 60500),
    'titan': ('Titan', 'Saturn', 2575000, 60600), 'hyperion': ('Hyperion', 'Saturn', 135000, 60700),
    'iapetus': ('Iapetus', 'Saturn', 734300, 60800), 'phoebe': ('Phoebe', 'Saturn', 106500, 60900),
    'janus': ('Janus', 'Saturn', 89200, 61000), 'epimetheus': ('Epimetheus', 'Saturn', 58200, 61100),
    'uranus': ('Uranus', 'Uranus', 25559000, 79900), 'ariel': ('Ariel', 'Uranus', 578900, 70100),
    'umbriel': ('Umbriel', 'Uranus', 584700, 70200), 'titania': ('Titania', 'Uranus', 788900, 70300),
    'oberon': ('Oberon', 'Uranus', 761400, 70400), 'miranda': ('Miranda', 'Uranus', 235800, 70500),
    'puck': ('Puck', 'Uranus', 77000, 71500),
    'neptune': ('Neptune', 'Neptune', 24764000, 89900), 'triton': ('Triton', 'Neptune', 1352600, 80100),
    'proteus': ('Proteus', 'Neptune', 208000, 80800),
    'pluto': ('Pluto', 'Pluto', 1188300, 99900), 'charon': ('Charon', 'Pluto', 606000, 90100),
}

CARTO = 'https://cartocdn-gusc.global.ssl.fastly.net/opmbuilder/api/v1/map/named/'
WOM = 'https://s3-eu-west-1.amazonaws.com/whereonmars.cartodb.net/'
S3 = 'https://s3.amazonaws.com/opmbuilder/'

# id, body, name, url before /{z}/{x}/{y}.png, y axis from the bottom, maximum zoom, credit
OPM = [
    ('mars_basemap', 'mars', 'OPM Mars Basemap v0.2', CARTO + 'opm-mars-basemap-v0-2/all', False, 8, 'NASA/MOLA/TES, IAU/USGS'),
    ('mars_viking', 'mars', 'Mars Viking MDIM2.1', WOM + 'viking_mdim21_global', True, 7, 'NASA/Viking/USGS'),
    ('mars_mola_shaded', 'mars', 'Mars Shaded Colour MOLA Elevation', WOM + 'mola-color', True, 6, 'NASA/MGS/MOLA'),
    ('mars_mola_colour', 'mars', 'Mars Colour MOLA Elevation', WOM + 'mola_color-noshade_global', True, 6, 'NASA/MGS/MOLA'),
    ('mars_mola_grey', 'mars', 'Mars Shaded Grayscale MOLA Elevation', WOM + 'mola-gray', True, 9, 'NASA/MGS/MOLA'),
    ('mars_texture', 'mars', 'Mars Shaded Surface Texture', WOM + 'celestia_mars-shaded-16k_global', True, 5, 'Celestia/praesepe'),
    ('mars_hillshade', 'mars', 'Mars Hillshade', 'https://s3.us-east-2.amazonaws.com/opmmarstiles/hillshade-tiles', True, 6, 'NASA/MGS/MOLA'),
    ('mercury_basemap', 'mercury', 'OPM Mercury Basemap v0.1 (draft)', CARTO + 'opm-mercury-basemap-v0-1/all', False, 7, 'NASA/JHUAPL/MESSENGER, PLANMAP'),
    ('moon_basemap', 'moon', 'OPM Moon Basemap v0.1', CARTO + 'opm-moon-basemap-v0-1/all', False, 8, 'NASA/LOLA/USGS, IAU'),
    ('moon_albedo', 'moon', 'Moon Hillshaded Albedo', S3 + '301_moon/tiles/w/hillshaded-albedo', True, 6, 'NASA/LOLA/USGS'),
    ('phobos_viking', 'phobos', 'Phobos Viking Mosaic', S3 + '401_phobos/tiles/w/viking_40ppd_dlrcontrol', True, 5, 'NASA/Viking/USGS/DLR'),
]

# body, name, product, image format, maximum zoom, credit
TREK = [
    ('mercury', 'MESSENGER MDIS Mosaic', 'Mercury_MESSENGER_MDIS_Basemap_BDR_Mosaic_Global_166m', 'jpg', 7, 'NASA/JHUAPL/CIW/MESSENGER'),
    ('mercury', 'MESSENGER MDIS Enhanced Color', 'Mercury_MESSENGER_MDIS_Basemap_EnhancedColor_Mosaic_Global_665m', 'jpg', 7, 'NASA/JHUAPL/CIW/MESSENGER'),
    ('venus', 'Magellan Colorized Radar', 'Venus_Magellan_C3-MDIR_Colorized_Global_Mosaic_4641m', 'png', 4, 'NASA/JPL/USGS, Magellan'),
    ('venus', 'Magellan Radar Mosaic (left look)', 'Venus_Magellan_LeftLook_mosaic_global_75m', 'png', 10, 'NASA/JPL/USGS, Magellan'),
    ('moon', 'LRO WAC Mosaic', 'LRO_WAC_Mosaic_Global_303ppd_v02', 'jpg', 8, 'NASA/GSFC/Arizona State University'),
    ('moon', 'LOLA Color Shaded Relief', 'LRO_LOLA_ClrShade_Global_128ppd_v04', 'png', 5, 'NASA/GSFC/LOLA'),
    ('mars', 'Viking MDIM2.1 Color Mosaic', 'Mars_Viking_MDIM21_ClrMosaic_global_232m', 'jpg', 7, 'NASA/Viking/USGS'),
    ('mars', 'MOLA Color Shaded Relief', 'Mars_MGS_MOLA_ClrShade_merge_global_463m', 'jpg', 7, 'NASA/MGS/MOLA'),
    ('mars', 'HRSC and MOLA Color Shaded Relief', 'Mars_MOLA_blend200ppx_HRSC_ClrShade_clon0dd_200mpp_lzw', 'jpg', 8, 'NASA/MGS/MOLA, ESA/DLR/FU Berlin'),
    ('vesta', 'Dawn True Color', 'Vesta_Dawn_HAMO_TrueClr_DLR_global_74ppd_IAU', 'png', 6, 'NASA/JPL-Caltech/UCLA/MPS/DLR/IDA'),
    ('vesta', 'Dawn Mosaic', 'Vesta_Dawn_HAMO_Photo_DLR_global_74ppd_IAU', 'png', 6, 'NASA/JPL-Caltech/UCLA/MPS/DLR/IDA'),
    ('ceres', 'Dawn Mosaic', 'Ceres_Dawn_FC_DLR_global_59ppd_Feb2016', 'jpg', 5, 'NASA/JPL-Caltech/UCLA/MPS/DLR/IDA'),
    ('ceres', 'Dawn Color Shaded Relief', 'Ceres_Dawn_FC_HAMO_ClrShade_DLR_Global_60ppd_Oct2016', 'jpg', 5, 'NASA/JPL-Caltech/UCLA/MPS/DLR/IDA'),
    ('io', 'Galileo and Voyager Color Mosaic', 'Io_GalileoSSI_Voyager_Global_Mosaic_ClrMerge_1km', 'png', 4, 'NASA/JPL/USGS, Galileo, Voyager'),
    ('io', 'Galileo and Voyager Mosaic', 'Io_GalileoSSI_Voyager_Global_Mosaic_1km', 'png', 4, 'NASA/JPL/USGS, Galileo, Voyager'),
    ('europa', 'Galileo and Voyager Color Mosaic', '20150218_europa_global_map_20000x10000', 'png', 5, 'NASA/JPL/USGS, Galileo, Voyager'),
    ('europa', 'Galileo and Voyager Mosaic', 'Europa_Voyager_GalileoSSI_global_mosaic_500m', 'png', 5, 'NASA/JPL/USGS, Galileo, Voyager'),
    ('ganymede', 'Galileo and Voyager Color Mosaic', 'Ganymede_Voyager_GalileoSSI_Global_ClrMosaic_1435m', 'png', 4, 'NASA/JPL/USGS, Galileo, Voyager'),
    ('ganymede', 'Juno, Galileo and Voyager Mosaic', 'Ganymede_global_equi_000_359m_Juno', 'png', 6, 'NASA/JPL/SwRI/MSSS/USGS'),
    ('titan', 'Cassini ISS Mosaic', 'Titan_ISS_P19658_Mosaic_Global_4km', 'png', 3, 'NASA/JPL-Caltech/SSI/USGS, Cassini'),
    ('titan', 'Cassini VIMS Color Ratio', 'Titan_global_32ppd_ColorRatio_v2', 'png', 4, 'NASA/JPL-Caltech/Univ. of Arizona/USGS, Cassini'),
    ('titan', 'Cassini Radar (SAR and HiSAR)', 'Titan_SAR_HiSAR_MosaicThru_T104_Jan2015_clon180_128ppd', 'png', 6, 'NASA/JPL-Caltech/ASI/USGS, Cassini'),
]

# id, body, name, CARTO table, large (offer to download only the map extent)
OPM_DATASETS = [
    ('mars_nomenclature', 'mars', 'Nomenclature (polygons)', 'opm_499_mars_nomenclature_polygons', False),
    ('mars_contours_lines', 'mars', 'Topographic contours, 200 m (lines)', 'opm_499_mars_contours_200m_lines', True),
    ('mars_contours_polygons', 'mars', 'Topographic contours, 200 m (polygons)', 'opm_499_mars_contours_200m_polygons', True),
    ('mars_albedo', 'mars', 'TES albedo (7 classes)', 'opm_499_mars_albedo_tes_7classes', False),
    ('moon_nomenclature', 'moon', 'Nomenclature (polygons)', 'opm_301_moon_nomenclature_polygons', False),
    ('moon_contours', 'moon', 'Topographic contours, 1 km', 'opm_301_moon_contours_polygons_1km_interval', True),
    ('moon_luna_sites', 'moon', 'Luna landing sites', 'opm_301_luna_sites', False),
    ('moon_apollo_sites', 'moon', 'Apollo landing sites', 'opm_301_apollo_sites', False),
]

# id, name, collection, features per request (geology polygons are huge), credit
USGS_DATASETS = [
    ('mars_geology_units', 'Global geologic map: units', 'mars/sim3292_global_geologic_map/units', 50, 'Tanaka et al. (2014), USGS SIM 3292'),
    ('mars_geology_contacts', 'Global geologic map: contacts', 'mars/global_geologic_map/contacts', 200, 'Tanaka et al. (2014), USGS SIM 3292'),
    ('mars_geology_structure', 'Global geologic map: structures', 'mars/global_geologic_map/structure', 500, 'Tanaka et al. (2014), USGS SIM 3292'),
    ('mars_craters', 'Robbins crater database', 'mars/robbinsv1', 5000, 'Robbins and Hynek (2012)'),
    ('mars_hirise_footprints', 'HiRISE observation footprints (equatorial)', 'mars/hirise-observation-footprints-equatorial', 1000, 'NASA/JPL/University of Arizona, PDS ODE'),
]

# Colours of the datasets that are read by class. The 44 units of the geologic map have one hue for each kind of
# terrain, and the older ones are darker. They are not the colours of the printed map
CLASSES = {
    'mars_geology_units': {'field': 'unit', 'label': 'unitdesc', 'colors': {
        # highland
        'eNh': '#63321d', 'eNhm': '#795928', 'mNh': '#974c2c', 'mNhm': '#ac7e39', 'lNh': '#c7683f', 'Nhu': '#ca9f5f',
        'Nhe': '#d79174', 'HNhu': '#dbbd92', 'eHh': '#e6bba8',
        # volcanic
        'Nve': '#701018', 'lNv': '#7e2057', 'eHv': '#a41723', 'Hve': '#ae2c78', 'lHv': '#d91f2e', 'lHvf': '#d14597',
        'AHv': '#e64e5b', 'Av': '#dd76b2', 'Ave': '#ed838c', 'lAv': '#e9a6cd', 'lAvf': '#f5b8bd',
        # transition
        'HNt': '#395922', 'eHt': '#2a7e46', 'Ht': '#639b3b', 'Hto': '#44c16d', 'lHt': '#91c76b', 'Htu': '#88d7a3',
        'AHtu': '#c3e0ae',
        # basin
        'HNb': '#867713', 'eHb': '#c4ae1c', 'lHb': '#e4cf44', 'eAb': '#eddf82',
        # lowland
        'lHl': '#279b8f', 'mAl': '#85e0d7',
        # polar
        'Hp': '#1f3a7a', 'Hpe': '#1e7cab', 'Hpu': '#325ec7', 'Ap': '#49addf', 'Apu': '#7a98de', 'lApc': '#9ad1ed',
        'lApd': '#c6d3f1',
        # apron
        'ANa': '#64358d', 'Aa': '#9a67c5', 'lAa': '#ceb5e3',
        # impact
        'AHi': '#ffff33'}},
    'mars_albedo': {'field': 'dn', 'colors': {
        '0': '#1a1a1a', '60': '#404040', '107': '#666666', '149': '#8c8c8c', '187': '#b2b2b2', '222': '#d9d9d9',
        '255': '#ffffff'}},
}

# Mosaics replaced by newer ones, and layers that the server fails to draw (December 2026)
SKIP = re.compile(r'MDIM20|_warp$|(?<!north_)(?<!south_)May2013|^MESSENGER_(north|south)$|_v8$|MESSENGER_Mariner|Moon2.5M_Quads|Mercury5M_Quads|Venus5M_Quads|'
                  r'Ceres_FC_HAMO_SPole')

# Pixel size in metres when the description does not give it (only sets how far tiles are requested)
RESOLUTION = {
    'moon': 100, 'mars': 100, 'mercury': 166, 'venus': 75, 'europa': 500, 'ganymede': 1000, 'callisto': 1000,
    'io': 1000, 'titan': 351, 'vesta': 60, 'triton': 600, 'enceladus': 100, 'mimas': 216, 'tethys': 250, 'dione': 154,
    'rhea': 417, 'iapetus': 400, 'phoebe': 230, 'phobos': 5, 'deimos': 5, 'bennu': 0.06, 'hyperion': 236,
}


# Radius in metres of the polar maps when the server does not use the one of the IAU code.
# Those of Mars and Charon (this one about 0.5 % uncertain) come from comparing them with the global maps
SERVER_RADIUS = {'ceres': 470000, 'mars': 3376200, 'charon': 593000}

# Global maps that the server gives centred on 180 degrees
CENTRED_ON_180 = {'usgs:moon_simp_cyl_LOLA_steel'}


def fetch(url):
    """Text of url, with one retry."""
    for attempt in (0, 1):
        try:
            request = urllib.request.Request(url, headers=AGENT)
            with urllib.request.urlopen(request, timeout=40) as answer:  # nosec B310 - https constants
                return answer.read().decode('utf-8', 'replace')
        except OSError:
            if attempt:
                raise


def clean(text):
    """Collapse whitespace and decode entities."""
    return re.sub(r'\s+', ' ', html.unescape(text)).strip()


def usgs_rasters(path):
    """Catalogue entries of one USGS WMS map."""
    body, view = re.match(r'\w+/([a-z]+)_(simp_cyl|npole|spole)', path).groups()
    kind = {'simp_cyl': 'geographic', 'npole': 'north', 'spole': 'south'}[view]
    text = fetch(USGS + path + '.map&SERVICE=WMS&VERSION=1.1.1&REQUEST=GetCapabilities')
    entries = []
    for block in re.findall(r'(?s)<Layer queryable.*?</Layer>', text):
        # The first match holds the group layer: its own name comes before the nested one
        block = block[block.rindex('<Layer'):]
        name, title = re.search(r'<Name>(.*?)<', block), re.search(r'<Title>(.*?)<', block)
        if not name or SKIP.search(name[1]):
            continue
        abstract = re.search(r'(?s)<Abstract>(.*?)<', block)
        description = clean(abstract[1]) if abstract else ''
        entry = {'id': 'usgs:{}_{}_{}'.format(body, view, name[1]), 'body': body, 'name': clean(title[1]),
                 'provider': 'usgs', 'type': 'raster', 'service': 'wms', 'url': USGS + path + '.map&',
                 'layer': name[1], 'crs': kind,
                 'description': textwrap.shorten(description, 600, placeholder='\u2026')}
        sizes = [float(number) * (1000 if unit == 'km' else 1) for number, unit in re.findall(
            r'(\d+(?:\.\d+)?)\s*(m|km|meters?)\s*(?:/|per )\s*p', entry['name'] + ' ' + description)]
        # Some descriptions only give the size of the worst images of the mosaic
        entry['resolution'] = min([size for size in sizes if size <= 5000] or [
            RESOLUTION.get(body, BODIES[body][2] * 6.2832 / 360 / 32)])
        if kind == 'geographic':
            box = re.search(r'<LatLonBoundingBox minx="(\S+)" miny="(\S+)" maxx="(\S+)" maxy="(\S+)"', block)
            south, north = max(-90.0, float(box[2])), min(90.0, float(box[4]))
            entry['bounds'] = [-180, round(north, 2), 180, round(south, 2)]
            if entry['id'] in CENTRED_ON_180:
                entry['lon_shift'] = 180
        else:
            box = re.search(r'<BoundingBox SRS="EPSG:32[67]61"\s+minx="(\S+)" miny="(\S+)" maxx="(\S+)" maxy="(\S+)"', block)
            west, south, east, north = [float(v) for v in box.groups()]
            entry['bounds'] = [west, north, east, south]
            if body in SERVER_RADIUS:
                entry['radius'] = SERVER_RADIUS[body]
        if 'kaguya' in (name[1] + description).lower():
            entry['terms'] = 'Contains JAXA/SELENE (Kaguya) data: credit JAXA and check its terms before redistributing'
        entries.append(entry)
    return entries


def usgs_names(path):
    """Nomenclature entries of one USGS WFS map, without empty layers."""
    body = re.match(r'\w+/([a-z]+)_', path).group(1)
    url = USGS + path + '.map'
    text = fetch(url + '&SERVICE=WFS&VERSION=1.1.0&REQUEST=GetCapabilities')
    entries = []
    for layer in re.findall(r'(?s)<FeatureType>\s*<Name>(.*?)</Name>', text):
        sample = fetch(url + '&SERVICE=WFS&VERSION=1.0.0&REQUEST=GetFeature&MAXFEATURES=1&TYPENAME=' + layer)
        if '<gml:featureMember>' not in sample:
            continue
        shape = 'outlines' if layer.endswith('POLY') else 'centre points'
        entries.append({'id': 'usgs:names_' + layer.lower(), 'body': body, 'provider': 'usgs_vector',
                        'name': 'IAU nomenclature ({})'.format(shape), 'type': 'vector', 'service': 'wfs',
                        'url': url, 'layer': layer, 'credit': 'IAU/USGS Gazetteer of Planetary Nomenclature'})
    return entries


def static_entries():
    """Entries that do not come from the USGS capabilities."""
    entries = []
    for key, body, name, url, tms, zoom, credit in OPM:
        entries.append({'id': 'opm:' + key, 'body': body, 'name': name, 'provider': 'opm', 'type': 'raster',
                        'service': 'tiles', 'grid': 'mercator', 'url': url + '/{z}/{x}/{y}.png', 'tms': tms,
                        'max_zoom': zoom, 'credit': credit})
    for body, name, product, extension, zoom, credit in TREK:
        entry = {'id': 'trek:' + product, 'body': body, 'name': name, 'provider': 'trek', 'type': 'raster',
                 'service': 'tiles', 'grid': 'geographic', 'max_zoom': zoom, 'credit': credit,
                 'url': 'https://trek.nasa.gov/tiles/{}/EQ/{}/1.0.0/default/default028mm/{{z}}/{{y}}/{{x}}.{}'.format(
                     body.capitalize(), product, extension)}
        if body == 'titan':
            entry['lon_shift'] = 180
        entries.append(entry)
    # The first tile of level 0 of this server always answers with an error 500
    entries.append({
        'id': 'murray:ctx', 'body': 'mars', 'name': 'CTX Global Mosaic (beta01, about 5 m/pixel)', 'provider': 'murray',
        'type': 'raster', 'service': 'tiles', 'grid': 'geographic', 'tile_size': 512, 'min_zoom': 1,
        'max_zoom': 12, 'url': 'https://astro.arcgis.com/arcgis/rest/services/OnMars/CTX/MapServer/tile/{z}/{y}/{x}',
        'description': 'Preliminary uncontrolled mosaic of Context Camera images.'})
    for key, body, name, table, large in OPM_DATASETS:
        entries.append({'id': 'opm:' + key, 'body': body, 'name': name, 'provider': 'opm', 'type': 'vector',
                        'service': 'carto', 'table': table, 'page': 20000, 'large': large})
    for key, name, collection, page, credit in USGS_DATASETS:
        entries.append({'id': 'usgs:' + key, 'body': 'mars', 'name': name, 'provider': 'usgs_vector',
                        'type': 'vector', 'service': 'ogcapi', 'url': OGC + collection, 'page': page,
                        'large': True, 'credit': credit})
    for entry in entries:
        if entry['id'].partition(':')[2] in CLASSES:
            entry['classes'] = CLASSES[entry['id'].partition(':')[2]]
    return entries


def main():
    """Write the catalogue."""
    index = fetch('https://astrowebmaps.wr.usgs.gov/webmapatlas/Layers/maps.html')
    paths = sorted(set(re.findall(r'maps/([a-z_]+/[a-z]+_(?:simp_cyl|npole|spole|nomen_wfs))\.map', index)))
    paths = [p for p in paths if not re.search(r'/(generic|earth)_', p)]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        found = list(pool.map(lambda p: usgs_names(p) if 'nomen' in p else usgs_rasters(p), paths))
    layers = static_entries() + [entry for group in found for entry in group]
    ids = [entry['id'] for entry in layers]  # "provider:name"; without the colon some look like passwords to scanners
    if len(set(ids)) != len(ids):
        raise SystemExit('Repeated ids')
    bodies = {key: dict(zip(('name', 'group', 'radius', 'iau'), value)) for key, value in BODIES.items()
              if any(entry['body'] == key for entry in layers)}
    with open(TARGET, 'w', encoding='utf-8') as out:
        json.dump({'providers': PROVIDERS, 'bodies': bodies, 'layers': layers}, out, indent=1, ensure_ascii=False)
        out.write('\n')
    print(len(layers), 'layers of', len({entry['body'] for entry in layers}), 'bodies')


if __name__ == '__main__':
    main()
