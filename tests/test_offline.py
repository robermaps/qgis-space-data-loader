"""The plugin against a local server, with good and bad answers. Needs QGIS but no connection.

    python3 tests/test_offline.py
"""
import http.server
import json
import math
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_panel import ENTRIES, Iface  # noqa: E402 - it also starts QGIS

from osgeo import gdal, osr  # noqa: E402
from qgis.PyQt.QtCore import QEventLoop, QSize, QTimer  # noqa: E402
from qgis.PyQt.QtGui import QColor  # noqa: E402
from qgis.core import (Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,  # noqa: E402
                       QgsDistanceArea, QgsMapRendererSequentialJob, QgsMapSettings, QgsPointXY, QgsProject,
                       QgsRasterLayer, QgsRectangle, QgsVectorLayer)
from qgis.gui import QgsMessageBar  # noqa: E402

import planetary_data_loader  # noqa: E402
from planetary_data_loader import crs, raster, search, vector  # noqa: E402
from planetary_data_loader.catalog import BODIES, LAYERS, PROVIDERS  # noqa: E402

GML = ('<?xml version="1.0"?><wfs:FeatureCollection xmlns:ms="http://mapserver.gis.umn.edu/mapserver" '
       'xmlns:wfs="http://www.opengis.net/wfs" xmlns:gml="http://www.opengis.net/gml">{}</wfs:FeatureCollection>')
GML_POLYGON = ('<gml:featureMember><ms:NAMES><ms:geom><gml:Polygon srsName="EPSG:4326"><gml:outerBoundaryIs>'
               '<gml:LinearRing><gml:coordinates>170,0 -170,0 -170,10 170,10 170,0</gml:coordinates></gml:LinearRing>'
               '</gml:outerBoundaryIs></gml:Polygon></ms:geom><ms:name>Crosses</ms:name></ms:NAMES>'
               '</gml:featureMember>')

UNITS = ['mNh', 'AHi', 'mNhm', 'New', 'mNh', None]  # two are not in the catalogue


def image(size=256):
    """A small PNG."""
    memory = gdal.GetDriverByName('MEM').Create('', size, size, 4)
    for band, value in enumerate((200, 120, 60, 255), 1):
        memory.GetRasterBand(band).Fill(value)
    path = '/vsimem/tile_{}.png'.format(threading.get_ident())
    gdal.GetDriverByName('PNG').CreateCopy(path, memory)
    handle = gdal.VSIFOpenL(path, 'rb')
    data = bytes(gdal.VSIFReadL(1, 10 ** 7, handle))
    gdal.VSIFCloseL(handle)
    gdal.Unlink(path)
    return data


class Server(http.server.ThreadingHTTPServer):
    """Imitates the services; mode chooses how they misbehave."""

    daemon_threads = True
    mode = 'good'
    delay = 0


class Handler(http.server.BaseHTTPRequestHandler):
    """Answers of the services."""

    protocol_version = 'HTTP/1.1'
    PNG = {}

    def log_message(self, *_):
        """Quiet."""

    def answer(self, data, kind='application/json', status=200):
        """Send a whole answer."""
        data = data if isinstance(data, bytes) else (data if isinstance(data, str) else json.dumps(data)).encode()
        try:
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass  # the client left

    def do_GET(self):  # noqa: N802
        """Route the request."""
        url = urlparse(self.path)
        query = {key.lower(): value[0] for key, value in parse_qs(url.query).items()}
        if url.path.startswith('/tiles') and not url.path.endswith('.xml') or query.get('request') == 'GetMap':
            size = int(query.get('width', 256))
            if size not in self.PNG:
                self.PNG[size] = image(size)
            return self.answer(self.PNG[size], 'image/png')
        time.sleep(self.server.delay)
        mode = self.server.mode
        if mode == 'error':
            return self.answer('<html>Server error</html>', 'text/html', 500)
        if mode == 'html':
            return self.answer('<html>Maintenance</html>', 'text/html')
        if mode == 'other':
            return self.answer({'unexpected': True})
        if mode == 'list':
            return self.answer([1, 2])
        if mode == 'empty':
            return self.answer(b'')
        return self.good(url, query)

    def good(self, url, query):
        """Correct answers."""
        if url.path == '/carto':
            sql = query['q']
            if 'count(*)' in sql:
                return self.answer({'rows': [{'n': 5}]})
            if 'limit 0' in sql:
                return self.answer({'fields': {'cartodb_id': {}, 'the_geom': {}, 'name': {}}})
            first = int(sql.rsplit(' ', 1)[1])
            return self.answer({'features': [self.point(n) for n in range(first, min(first + 2, 5))]})
        if url.path.endswith('/units/items'):
            return self.answer({'features': [self.square(n, unit) for n, unit in enumerate(UNITS)]})
        if url.path.endswith('/items'):
            first = int(query.get('offset', 0))
            following = {'rel': 'next', 'href': '/collections/x/items?offset={}&limit=2'.format(first + 2)}
            links = [following] if first < 4 else []
            return self.answer({'features': [self.point(n) for n in range(first, min(first + 2, 5))], 'links': links})
        if url.path == '/wfs':
            return self.answer(GML.format(GML_POLYGON), 'text/xml')
        if url.path.endswith('searchItems'):
            return self.answer({'response': {'docs': [
                {'productLabel': 'Some_<b>map</b>', 'title': 'A <i>map</i> & more', 'serviceTypes': ['Mosaic'],
                 'bbox': '10,10,20,20', 'description': '<img src="x">'}, {'productLabel': 'No tiles'}] + [
                {'productLabel': 'Apollo{}_Pan'.format(n), 'mission': 'Apollo{}'.format(n), 'serviceTypes': ['Mosaic'],
                 'description': 'Made in 2017. ' + 'word ' * 200} for n in (15, 17) if 'key' in query]}})
        if url.path.endswith('WMTSCapabilities.xml'):
            return self.answer('<TileMatrix> <ows:Identifier>0</ows:Identifier></TileMatrix><TileMatrix>'
                               '<ows:Identifier>1</ows:Identifier></TileMatrix>{TileCol}.png', 'text/xml')
        if url.path == '/stac/collections':
            return self.answer({'collections': [
                {'id': 'dtm', 'title': 'Terrain', 'summaries': {'ssys:targets': ['Mars']}},
                {'id': 'other', 'title': 'x'}]})
        if url.path == '/stac/search':
            return self.answer({'features': [{'id': 'a', 'collection': 'dtm', 'properties': {}, 'assets': {
                'image': {'href': 'https://example.org/a.tif', 'type': 'image/tiff; application=geotiff'},
                'text': {'href': 'https://example.org/a.txt', 'type': 'text/plain'}}}]})
        return self.answer('Not found', 'text/plain', 404)

    @staticmethod
    def point(number):
        """One feature."""
        return {'type': 'Feature', 'id': number,
                'properties': {'name': 'P\u00f1{}'.format(number), 'cartodb_id': number},
                'geometry': {'type': 'Point', 'coordinates': [10 + number, 20]}}

    @staticmethod
    def square(number, unit):
        """One geologic unit of ten degrees."""
        west = 10 * number
        return {'type': 'Feature', 'id': number,
                'properties': {'unit': unit, 'unitdesc': unit and unit + ' unit'},
                'geometry': {'type': 'Polygon', 'coordinates': [
                    [[west, 0], [west + 10, 0], [west + 10, 10], [west, 10], [west, 0]]]}}


class OfflineTest(unittest.TestCase):
    """The whole plugin with a server that answers well, badly or late."""

    @classmethod
    def setUpClass(cls):
        cls.server = Server(('127.0.0.1', 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.root = 'http://127.0.0.1:{}/'.format(cls.server.server_port)
        cls.saved = vector.CARTO_SQL, search.TREK, search.STAC, vector.folder

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        vector.CARTO_SQL, search.TREK, search.STAC, vector.folder = cls.saved

    def setUp(self):
        self.folder = os.path.join(tempfile.mkdtemp(prefix='Ñandú perfil '), 'datos')
        os.makedirs(self.folder)
        vector.CARTO_SQL, search.TREK, search.STAC = self.root + 'carto', self.root, self.root + 'stac/'
        vector.folder = lambda: self.folder
        self.server.mode, self.server.delay = 'good', 0
        self.exceptions, self.messages = [], []
        self.hook, sys.excepthook = sys.excepthook, lambda *error: self.exceptions.append(error)
        QgsProject.instance().clear()
        self.iface = Iface()
        push = self.iface.bar.pushMessage

        def record(title, text, level, duration):
            self.messages.append((level, text))
            push(title, text, level=level, duration=duration)
        self.iface.bar.pushMessage = record
        self.plugin = planetary_data_loader.classFactory(self.iface)
        self.plugin.initGui()
        self.iface.actions[0].trigger()
        self.dock = self.plugin.dock

    def tearDown(self):
        if self.plugin:
            self.plugin.unload()
        self.assertEqual(self.iface.actions, [])
        self.iface.close()
        QgsProject.instance().clear()
        gdal.DontUseExceptions()
        self.spin(0.1)
        sys.excepthook = self.hook
        shutil.rmtree(os.path.dirname(self.folder), ignore_errors=True)
        self.assertEqual(self.exceptions, [])

    def spin(self, seconds):
        """Let the event loop run."""
        loop = QEventLoop()  # processEvents() alone would not delete the objects that QGIS discards
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def wait(self):
        """Run the event loop until the background work ends."""
        limit = time.time() + 30
        while self.dock.tasks and time.time() < limit:
            self.spin(0.02)
        self.assertFalse(self.dock.tasks, 'timeout')
        self.spin(0.1)
        self.iface.canvas.waitWhileRendering()

    def answer(self, button):
        """Press a button of the next question."""
        def press():
            box = QgsApplication.activeModalWidget()
            if box is None:
                QTimer.singleShot(50, press)
                return
            self.default = box.defaultButton().text().replace('&', '')
            [b for b in box.buttons() if b.text().replace('&', '') == button][0].click()
        QTimer.singleShot(50, press)

    def entry(self, key, **changes):
        """An entry of the catalogue served by the local server."""
        result = dict(ENTRIES[key], **changes)
        if result['service'] == 'tiles':
            result['url'] = self.root + 'tiles/{z}/{x}/{y}.png'
        elif result['service'] == 'wms':
            result['url'] = self.root + 'wms?map=x&'
        elif result['service'] == 'wfs':
            result['url'] = self.root + 'wfs?map=x'
        elif result['service'] == 'ogcapi':
            result['url'] = self.root + 'collections/x'
        return result

    def layers(self):
        """Layers of the project."""
        return list(QgsProject.instance().mapLayers().values())

    @staticmethod
    def temporary():
        """Downloads in progress or forgotten."""
        return [name for name in os.listdir(tempfile.gettempdir()) if name.startswith('planetary_')]

    def files(self):
        """Stored datasets."""
        return sorted(name for name in os.listdir(self.folder) if name.endswith('.gpkg'))

    # Normal work

    def test_every_service(self):
        """One layer of each service lands in the project with the system of its body."""
        vectors = [next(e['id'] for e in LAYERS if e['service'] == s and not e.get('large')) for s in ('carto', 'wfs')]
        keys = ['opm:mars_viking', 'usgs:mars_npole_MDIM21_north', 'usgs:moon_simp_cyl_LOLA_steel'] + vectors
        for key in keys:
            with self.subTest(key):
                self.dock.project_crs.setChecked(False)
                self.dock.add(self.entry(key))
                self.wait()
                layer = [item for item in self.layers() if ENTRIES[key]['name'] in item.name()][-1]
                self.assertTrue(layer.isValid())
                self.assertTrue(crs.same_body(layer.crs(), BODIES[ENTRIES[key]['body']]))
        self.assertEqual(len(self.layers()), len(keys))
        self.assertEqual(len(self.files()), 2)

    def test_level_with_errors(self):
        """The CTX server fails at level 0, which left Mars blank in small windows: the map ends at level 1."""
        entry = next(layer for layer in LAYERS if layer['id'] == 'murray:ctx')
        dataset = gdal.Open(raster.source(entry, BODIES['mars']))
        band = dataset.GetRasterBand(1)
        self.assertEqual(band.GetOverview(band.GetOverviewCount() - 1).XSize, 2 * 512 * 2)

    def test_pages_and_extent(self):
        """Large datasets ask first and join their pages."""
        self.answer('Cancel')
        self.dock.add(self.entry('usgs:mars_craters', page=2))
        self.wait()
        self.assertEqual(self.layers(), [])
        self.assertEqual(self.default, 'Current map view')
        self.answer('Whole dataset')
        self.dock.add(self.entry('usgs:mars_craters', page=2))
        self.wait()
        self.assertEqual(self.layers()[0].featureCount(), 5)
        self.assertEqual(sorted(f['name'] for f in self.layers()[0].getFeatures())[0], 'Pñ0')
        self.answer('Current map view')
        self.dock.add(self.entry('usgs:mars_craters', page=2))
        self.wait()
        self.assertEqual(len(self.layers()), 2)

    def test_outline_crosses_180(self):
        """The outlines of the names are cut at the 180 meridian."""
        key = next(e['id'] for e in LAYERS if e['service'] == 'wfs' and e['layer'].endswith('POLY'))
        self.dock.add(self.entry(key))
        self.wait()
        feature = next(self.layers()[0].getFeatures())
        self.assertEqual(feature.geometry().constGet().numGeometries(), 2)
        self.assertEqual(feature['name'], 'Crosses')

    def drawn(self, layer, points):
        """Opacity and colour that a layer gives to some points."""
        settings = QgsMapSettings()
        settings.setLayers([layer])
        settings.setDestinationCrs(layer.crs())
        settings.setBackgroundColor(QColor(0, 0, 0, 0))
        settings.setOutputSize(QSize(360, 180))
        settings.setExtent(QgsRectangle(-180, -90, 180, 90))
        job = QgsMapRendererSequentialJob(settings)
        job.start()
        job.waitForFinished()
        colors = [job.renderedImage().pixelColor(180 + x, 90 - y) for x, y in points]
        return [(color.alpha(), color.name()) for color in colors]

    def test_outlines_have_no_fill(self):
        """The map below can be seen through polygons."""
        self.dock.add(self.entry('usgs:names_mars_poly'))
        self.wait()
        inside, border = self.drawn(self.layers()[0], [(175, 5), (170, 5)])
        self.assertEqual(inside[0], 0)
        self.assertGreater(border[0], 0)

    def test_geologic_units(self):
        """Half transparent, with one colour for each unit, also for those that the catalogue does not know."""
        colors = ENTRIES['usgs:mars_geology_units']['classes']['colors']
        self.assertEqual(len(set(colors.values())), 44)
        self.answer('Whole dataset')
        self.dock.add(dict(self.entry('usgs:mars_geology_units'), url=self.root + 'collections/units'))
        self.wait()
        layer = self.layers()[0]
        self.assertEqual([c.label() for c in layer.renderer().categories()][:3],
                         ['mNh: mNh unit', 'mNhm: mNhm unit', 'AHi: AHi unit'])
        result = self.drawn(layer, [(10 * n + 5, 5) for n in range(len(UNITS))])
        self.assertTrue(all(120 < alpha < 135 for alpha, _ in result), result)
        self.assertEqual(result[0], result[4])
        self.assertEqual(len({color for _, color in result}), 4)
        self.assertEqual(result[3], result[5])
        for number in (0, 1, 2):
            found, expected = QColor(result[number][1]), QColor(colors[UNITS[number]])
            self.assertLess(abs(found.hue() - expected.hue()), 5)

    def test_units_without_their_field(self):
        """If the service changes its fields, the outlines remain."""
        self.answer('Whole dataset')
        entry = dict(self.entry('usgs:mars_geology_units'), url=self.root + 'collections/units')
        self.dock.add(dict(entry, classes=dict(entry['classes'], field='gone')))
        self.wait()
        self.assertEqual(self.drawn(self.layers()[0], [(5, 5)])[0][0], 0)
        self.answer('Whole dataset')
        self.dock.add(dict(entry, classes=dict(entry['classes'], label='gone')))
        self.wait()
        labels = {c.label() for layer in self.layers() if layer.renderer().type() == 'categorizedSymbol'
                  for c in layer.renderer().categories()}
        self.assertIn('AHi', labels)

    def test_measure(self):
        """The ellipsoidal distance in the project of each kind of map is that of the sphere of Mars."""
        degree = math.radians(1) * 3396190
        for key in ('opm:mars_viking', 'usgs:mars_npole_MDIM21_north', 'usgs:mars_simp_cyl_MDIM21'):
            with self.subTest(key):
                QgsProject.instance().clear()
                self.dock.add(self.entry(key))
                self.wait()
                project = QgsProject.instance()
                self.assertTrue(crs.same_body(project.crs(), BODIES['mars']))
                move = QgsCoordinateTransform(crs.body_crs(BODIES['mars']), project.crs(), project)
                measure = QgsDistanceArea()
                measure.setSourceCrs(project.crs(), project.transformContext())
                measure.setEllipsoid(project.ellipsoid())
                length = measure.measureLine(move.transform(QgsPointXY(20, 70)), move.transform(QgsPointXY(20, 71)))
                self.assertAlmostEqual(length / degree, 1, places=6)

    def test_idle_threads(self):
        """The layers keep their systems when QGIS has nothing to do in the background for a while."""
        QgsApplication.taskManager().threadPool().setExpiryTimeout(50)  # 30 seconds in QGIS
        self.dock.project_crs.setChecked(False)
        keys = ['opm:mars_viking', 'usgs:mars_npole_MDIM21_north', 'usgs:bennu_simp_cyl_Bennu_Global_Mosaic',
                'usgs:names_moon_poly', 'usgs:names_bennu_poly']
        for key in keys:
            self.dock.add(self.entry(key))
            self.wait()
            self.spin(0.3)
        self.assertEqual(len(self.layers()), len(keys))
        QgsProject.instance().setCrs(self.layers()[0].crs())
        for body in ('mars', 'bennu', 'moon'):
            own = [layer for layer in self.layers() if layer.name().startswith(BODIES[body]['name'])]
            with self.subTest(body):
                self.assertTrue(own)
                self.assertTrue(crs.same_body(crs.body_crs(BODIES[body]), BODIES[body]))
                self.assertEqual(len(self.dock._other_bodies(BODIES[body])), len(keys) - len(own))
            for layer in own:
                with self.subTest(layer.name()):
                    self.assertTrue(crs.same_body(layer.crs(), BODIES[body]))
                    self.assertTrue(layer.crs().toProj())
                    self.assertTrue(crs.same_body(layer.crs().toGeographicCrs(), BODIES[body]))

    def test_catalogue_texts(self):
        """Every entry can be shown."""
        self.dock.body.setCurrentIndex(0)
        shown = []
        for number in range(self.dock.tree.topLevelItemCount()):
            for group in range(self.dock.tree.topLevelItem(number).childCount()):
                parent = self.dock.tree.topLevelItem(number).child(group)
                for child in range(parent.childCount()):
                    self.dock.tree.setCurrentItem(parent.child(child))
                    self.assertTrue(self.dock.add_button.isEnabled())
                    self.assertIn('Provider', self.dock.info.toPlainText())
                    shown.append(json.dumps(self.dock.selected()))
        self.assertEqual(sorted(shown), sorted(json.dumps(entry) for entry in LAYERS))  # with the keys in order
        self.assertTrue(PROVIDERS)

    def test_search(self):
        """Both services give results; the texts of the server are shown as they are, without HTML."""
        self.dock.tabs.setCurrentIndex(1)
        self.dock.search()
        self.wait()
        self.assertEqual(self.dock.results.topLevelItemCount(), 1)
        self.dock.results.setCurrentItem(self.dock.results.topLevelItem(0))
        self.assertIn('A <i>map</i> & more', self.dock.info.toPlainText())
        self.dock.add_selected()
        self.wait()
        self.assertEqual(len(self.layers()), 1)
        self.assertIn('&lt;i&gt;', self.messages[-1][1])
        self.dock.source.setCurrentIndex(1)
        self.dock.search_body.setCurrentIndex(self.dock.search_body.findData('mars'))
        self.dock.search()
        self.wait()
        self.assertEqual(self.dock.results.topLevelItemCount(), 1)

    def test_search_words(self):
        """Treks answers with the products of any word: only those with all of them are shown."""
        self.assertEqual([item['name'] for item in search.trek('moon', 'Apollo 17')], ['Apollo17_Pan'])
        self.assertEqual(len(search.trek('moon', 'Apollo')), 3)
        description = search.trek('moon', 'apollo 17 pan')[0]['description']
        self.assertTrue(description.endswith(' word\u2026'))
        self.assertLessEqual(len(description), 600)

    def test_search_twice(self):
        """Pressing Enter again during a search does not repeat the results."""
        self.server.delay = 0.3
        self.dock.tabs.setCurrentIndex(1)
        self.dock.text.returnPressed.emit()
        self.spin(0.05)
        self.dock.text.returnPressed.emit()
        self.wait()
        self.assertEqual(self.dock.results.topLevelItemCount(), 1)

    # Failures

    def test_bad_answers(self):
        """Any bad answer ends in a warning that can be understood, without layers or files."""
        for mode in ('error', 'html', 'other', 'list', 'empty'):
            for key in ('opm:mars_albedo', 'usgs:names_mars_point', 'usgs:mars_craters'):
                with self.subTest(mode=mode, key=key):
                    self.server.mode = mode
                    self.messages.clear()
                    self.dock.add(self.entry(key, large=False))
                    self.wait()
                    self.assertEqual(self.layers(), [])
                    self.assertEqual(self.files(), [])
                    self.assertEqual(len(self.messages), 1)
                    self.assertGreater(len(self.messages[0][1]), 15, self.messages)
            for source in (0, 1):
                with self.subTest(mode=mode, source=source):
                    self.messages.clear()
                    self.dock.source.setCurrentIndex(source)
                    self.dock.search()
                    self.wait()
                    self.assertTrue(self.dock.search_button.isEnabled())
                    self.assertEqual(len(self.messages), 1)
                    self.assertGreater(len(self.messages[0][1]), 15, self.messages)

    def test_no_server(self):
        """Nothing answers."""
        vector.CARTO_SQL = search.TREK = 'http://127.0.0.1:9/'
        self.dock.add(self.entry('opm:mars_albedo'))
        self.wait()
        self.dock.search()
        self.wait()
        self.assertEqual(self.layers(), [])
        self.assertEqual(len(self.messages), 2)

    def test_folder_without_permission(self):
        """The profile cannot be written."""
        def broken():
            raise PermissionError(13, 'Permission denied', '/profile')
        vector.folder = broken
        self.dock.add(self.entry('opm:mars_albedo'))
        self.wait()
        self.assertEqual(self.layers(), [])
        self.assertIn('Permission denied', self.messages[-1][1])

    def test_cancel(self):
        """Cancelling stops the download and leaves nothing behind."""
        self.server.delay = 0.3
        self.dock.add(self.entry('opm:mars_albedo'))
        self.spin(0.4)
        for task in list(self.dock.tasks):
            task.cancel()
        self.wait()
        self.assertEqual((self.layers(), self.files(), self.messages), ([], [], []))
        self.assertEqual(self.temporary(), [])

    def test_unload_while_working(self):
        """Disabling the plugin during a download."""
        self.server.delay = 0.2
        self.dock.add(self.entry('opm:mars_albedo'))
        self.dock.search()
        self.spin(0.1)
        self.plugin.unload()
        self.plugin = None
        self.spin(1.5)
        self.assertEqual(self.layers(), [])

    def test_same_dataset_at_once(self):
        """Two downloads of one dataset at the same time do not share the file."""
        for _ in range(4):
            self.dock.add(self.entry('opm:mars_albedo'))
        self.wait()
        self.assertEqual(len(self.files()), 4)
        self.assertEqual(len({layer.source() for layer in self.layers()}), 4)
        for layer in self.layers():
            self.assertEqual(layer.featureCount(), 5)

    @unittest.skipUnless(os.path.isdir('/proc/self/fd'), 'only Linux tells the open files')
    def test_temporary_files_are_closed(self):
        """Windows cannot delete the temporary folder of a download while something keeps a file open."""
        unlink = os.unlink

        def windows(path, *args, **kwargs):
            for number in os.listdir('/proc/self/fd'):
                try:
                    target = os.readlink('/proc/self/fd/' + number)
                except OSError:
                    continue
                if os.path.basename(target) == os.path.basename(path) and 'planetary_' in target:
                    raise PermissionError(13, 'Used by another process', target)
            return unlink(path, *args, **kwargs)
        os.unlink = windows
        try:
            for key in ('opm:mars_albedo', 'usgs:names_mars_point', 'usgs:names_mars_poly'):
                self.dock.add(self.entry(key))
                self.wait()
        finally:
            os.unlink = unlink
        self.assertEqual(len(self.layers()), 3, self.messages)
        self.assertEqual(self.temporary(), [])

    # Other states of QGIS

    def test_gdal_exceptions(self):
        """Another plugin turned on the exceptions of GDAL."""
        gdal.UseExceptions()
        earth = QgsRasterLayer(self.earth(), 'Earth')
        earth.setCrs(QgsCoordinateReferenceSystem('EPSG:4326'))
        QgsProject.instance().addMapLayer(earth)
        QgsProject.instance().setCrs(QgsCoordinateReferenceSystem('EPSG:4326'), True)
        key = next(e['id'] for e in LAYERS
                   if e['service'] == 'tiles' and e['grid'] == 'geographic' and e['body'] == 'venus')
        self.answer('Compare sizes')
        self.dock.add(self.entry(key))
        self.wait()
        self.assertEqual(self.default, 'Hide those layers')
        venus = [layer for layer in self.layers() if layer.name() != 'Earth'][0]
        venus.setDataSource('<GDAL_WMS>broken</GDAL_WMS>', venus.name(), 'gdal')
        self.answer('Compare sizes')
        self.dock.add(self.entry('opm:mars_viking'))
        self.wait()
        self.assertEqual(len(self.layers()), 3)

    def earth(self):
        """A small file with the Earth."""
        path = os.path.join(self.folder, 'earth.tif')
        data = gdal.GetDriverByName('GTiff').Create(path, 4, 2)
        data.SetGeoTransform((-180, 90, 0, 90, 0, -90))
        system = osr.SpatialReference()
        system.ImportFromEPSG(4326)
        data.SetProjection(system.ExportToWkt())
        return path

    def test_project_without_crs(self):
        """A project without a coordinate system, as some users configure for new ones."""
        project = QgsProject.instance()
        project.setCrs(QgsCoordinateReferenceSystem())
        points = QgsVectorLayer('Point?crs=EPSG:4326', 'Earth', 'memory')
        project.addMapLayer(points)
        project.setCrs(QgsCoordinateReferenceSystem())
        self.answer('Compare sizes')
        self.dock.add(self.entry('opm:mars_viking'))
        self.wait()
        self.assertEqual(project.crs().authid(), 'EPSG:3857')

    def test_unusual_systems(self):
        """Layers with any kind of coordinate system next to a planet."""
        project = QgsProject.instance()
        for code in ('EPSG:4978', 'EPSG:5806', 'EPSG:7415', 'EPSG:2263', 'EPSG:27572', 'ESRI:102100', 'EPSG:5820', ''):
            layer = QgsVectorLayer('Point', code or 'none', 'memory')
            layer.setCrs(QgsCoordinateReferenceSystem(code))
            project.addMapLayer(layer)
        self.answer('Hide those layers')
        self.dock.add(self.entry('opm:mars_viking'))
        self.wait()
        self.assertTrue(crs.same_body(project.crs(), BODIES['mars']))
        for code in ('EPSG:4978', 'EPSG:2263', 'EPSG:27572', ''):
            project.setCrs(QgsCoordinateReferenceSystem(code))
            self.spin(0.05)

    def test_many_layers(self):
        """Adding layers one by one to a large project stays fast."""
        project = QgsProject.instance()
        codes = ('EPSG:25830', 'EPSG:4326', 'EPSG:3857', 'IAU_2015:49900', 'IAU_2015:30100', 'IAU_2015:19990')
        for number in range(150):
            layer = QgsVectorLayer('Point', str(number), 'memory')
            layer.setCrs(QgsCoordinateReferenceSystem(codes[number % len(codes)]))
            project.addMapLayer(layer)
        start = time.time()
        for _ in range(20):
            crs.relate()
        self.assertLess((time.time() - start) / 20, 0.05)

    # The window

    def test_button_follows_panel(self):
        """The button of the toolbar tells whether the panel is open."""
        action = self.plugin.action
        self.iface.window.show()
        self.spin(0.05)
        self.assertTrue(action.isChecked())
        self.dock.close()
        self.assertFalse(action.isChecked())
        self.dock.toggleViewAction().trigger()  # View > Panels
        self.assertTrue(action.isChecked())
        self.dock.toggleViewAction().trigger()
        self.assertFalse(action.isChecked())
        action.trigger()
        self.assertTrue(self.dock.isVisible())

    def test_load_and_unload(self):
        """Several times, with and without opening the panel."""
        project = QgsProject.instance()
        for opened in (False, True, False, True):
            self.plugin.unload()
            self.plugin = planetary_data_loader.classFactory(self.iface)
            self.plugin.initGui()
            if opened:
                self.iface.actions[0].trigger()
            self.spin(0.05)
        project.setCrs(QgsCoordinateReferenceSystem('EPSG:25830'))
        self.assertEqual(len(self.iface.actions), 2)

    @unittest.skipIf(Qgis.versionInt() >= 40000, 'QGIS 4 does not show them')
    def test_false_alarms(self):
        """The notices about converting the Earth to the body are closed, and the others stay."""
        self.dock.add(self.entry('opm:mars_viking'))
        self.wait()
        self.iface.bar.clearWidgets()
        pairs = (('EPSG:4326', 'IAU_2015:49990'), ('Custom CRS', 'EPSG:4326'), ('EPSG:4326', 'EPSG:23030'),
                 ('IAU_2015:49990', 'EPSG:23030'))
        for pair in pairs:
            text = 'No transform available between {} and {}'.format(*pair)
            self.iface.bar.pushWidget(QgsMessageBar.createMessage('', text), Qgis.MessageLevel.Critical, 0)
            self.spin(0.05)
        self.assertEqual(len(self.iface.bar.items()), 2)
        self.assertTrue(all('EPSG:23030' in item.text() for item in self.iface.bar.items()))

    def test_layer_deleted_at_once(self):
        """The layer disappears before the last adjustment."""
        project = QgsProject.instance()
        project.layersAdded.connect(lambda *_: QTimer.singleShot(0, project.removeAllMapLayers))
        try:
            self.dock.add(self.entry('opm:mars_viking'))
            self.wait()
        finally:
            project.layersAdded.disconnect()
            project.layersAdded.connect(self.plugin.relate)


if __name__ == '__main__':
    unittest.main()
