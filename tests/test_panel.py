"""The panel inside QGIS: adds layers and stores them in a project. Needs a connection.

    PLANETARY_LIVE=1 python3 tests/test_panel.py [folder for pictures]
"""
import math
import os
import sys
import tempfile
import time
import traceback
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    from qgis.PyQt.QtCore import QObject, QSize, QTimer
    from qgis.PyQt.QtWidgets import QMainWindow
    from qgis.core import (Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                           QgsCoordinateTransformContext, QgsDistanceArea, QgsPointXY, QgsProject, QgsRasterLayer,
                           QgsVectorLayer)
    from qgis.gui import QgsLayerTreeMapCanvasBridge, QgsMapCanvas, QgsMessageBar
    from qgis.testing import start_app
except ImportError as error:
    raise unittest.SkipTest('QGIS is not available') from error

start_app()

import planetary_data_loader  # noqa: E402
from planetary_data_loader import crs, raster  # noqa: E402
from planetary_data_loader.catalog import BODIES, LAYERS  # noqa: E402

ENTRIES = {entry['id']: entry for entry in LAYERS}
PICTURES = sys.argv.pop() if len(sys.argv) > 1 and os.path.isdir(sys.argv[-1]) else None


class Iface(QObject):
    """The parts of the QGIS interface that the plugin uses."""


    def __init__(self):
        super().__init__()
        self.window = QMainWindow()
        self.canvas = QgsMapCanvas(self.window)
        self.canvas.resize(QSize(700, 420))
        self.bar = QgsMessageBar(self.window)
        self.actions = []
        project = QgsProject.instance()
        self.bridge = QgsLayerTreeMapCanvasBridge(project.layerTreeRoot(), self.canvas)
        project.crsChanged.connect(self.crs_changed)
        project.ellipsoidChanged.connect(self.measure)
        project.readProject.connect(self.opened)
        self.canvas.extentsChanged.connect(self.measure)

    def opened(self, *_):
        """QGIS does not treat the layers of an opened project as the first ones."""
        self.bridge.setAutoSetupOnFirstLayer(False)
        self.bridge.setCanvasLayers()
        self.bridge.setAutoSetupOnFirstLayer(True)

    def crs_changed(self):
        self.canvas.setDestinationCrs(QgsProject.instance().crs())
        self.measure()

    def measure(self, *_):
        """QGIS prepares a measurement whenever the project or the view changes."""
        project = QgsProject.instance()
        area = QgsDistanceArea()
        area.setSourceCrs(self.canvas.mapSettings().destinationCrs(), project.transformContext())
        area.setEllipsoid(project.ellipsoid())

    def close(self):
        project = QgsProject.instance()
        project.crsChanged.disconnect(self.crs_changed)
        project.readProject.disconnect(self.opened)
        project.ellipsoidChanged.disconnect(self.measure)
        self.canvas.extentsChanged.disconnect(self.measure)
        self.bridge.deleteLater()
        self.window.deleteLater()
        QgsApplication.sendPostedEvents(None, 52)  # QEvent.DeferredDelete
        QgsApplication.processEvents()

    def newProject(self, ask):  # noqa: N802
        QgsProject.instance().clear()
        QgsProject.instance().setCrs(QgsCoordinateReferenceSystem('EPSG:4326'), True)
        return True

    def mainWindow(self):  # noqa: N802
        return self.window

    def mapCanvas(self):  # noqa: N802
        return self.canvas

    def messageBar(self):  # noqa: N802
        return self.bar

    def addToolBarIcon(self, action):  # noqa: N802
        self.actions.append(action)

    def removeToolBarIcon(self, action):  # noqa: N802
        self.actions.remove(action)

    def addPluginToWebMenu(self, name, action):  # noqa: N802
        self.actions.append(action)

    def removePluginWebMenu(self, name, action):  # noqa: N802
        self.actions.remove(action)

    def addDockWidget(self, area, dock):  # noqa: N802
        self.window.addDockWidget(area, dock)

    def removeDockWidget(self, dock):  # noqa: N802
        self.window.removeDockWidget(dock)


@unittest.skipUnless(os.environ.get('PLANETARY_LIVE'), 'needs PLANETARY_LIVE=1')
class PanelTest(unittest.TestCase):
    """The plugin from initGui to unload."""

    def setUp(self):
        QgsProject.instance().clear()
        self.errors = []
        QgsApplication.messageLog().messageReceived.connect(self.log)
        self.iface = Iface()
        self.plugin = planetary_data_loader.classFactory(self.iface)
        self.plugin.initGui()
        self.iface.actions[0].trigger()
        self.dock = self.plugin.dock

    def tearDown(self):
        self.plugin.unload()
        self.assertEqual(self.iface.actions, [])
        self.iface.close()
        QgsApplication.messageLog().messageReceived.disconnect(self.log)
        QgsProject.instance().clear()
        self.assertEqual(self.errors, [])

    def log(self, text, *_):
        """Collect the messages about impossible transformations."""
        if 'create transform' in text:
            where = ' < '.join('{}:{}'.format(f.name, f.lineno) for f in traceback.extract_stack()[-6:-1])
            self.errors.append(text + ' | ' + where)

    def answer(self, button):
        """Press a button of the next question."""
        def press():
            box = QgsApplication.activeModalWidget()
            if box is None:  # not shown yet
                QTimer.singleShot(200, press)
                return
            [b for b in box.buttons() if b.text().replace('&', '') == button][0].click()
        QTimer.singleShot(200, press)

    def wait(self):
        """Run the event loop until the background work ends."""
        limit = time.time() + 60
        while self.dock.tasks and time.time() < limit:
            QgsApplication.processEvents()
            time.sleep(0.02)
        for _ in range(20):
            QgsApplication.processEvents()
            time.sleep(0.02)
        self.iface.canvas.waitWhileRendering()
        self.assertFalse(self.dock.tasks, 'timeout')

    def picture(self, name):
        """Save the map and the panel when a folder was given."""
        if PICTURES:
            self.iface.canvas.refresh()
            self.iface.canvas.waitWhileRendering()
            self.iface.canvas.saveAsImage(os.path.join(PICTURES, name + '_map.png'))
            self.dock.setFloating(True)
            self.dock.resize(420, 700)
            QgsApplication.processEvents()
            self.dock.grab().save(os.path.join(PICTURES, name + '_panel.png'))

    def test_filter(self):
        """Filters leave only what matches."""
        self.dock.filter.setText('phobos viking')
        self.assertEqual(self.dock.tree.topLevelItemCount(), 1)
        self.dock.filter.setText('no such layer')
        self.assertEqual(self.dock.tree.topLevelItemCount(), 0)

    def test_add_and_reload(self):
        """Two maps and one dataset of Mars line up and survive saving the project."""
        for key in ('trek:Mars_Viking_MDIM21_ClrMosaic_global_232m', 'opm:mars_hillshade', 'opm:mars_albedo'):
            self.dock.add(ENTRIES[key])
            self.wait()
        project = QgsProject.instance()
        self.assertEqual(len(project.mapLayers()), 3)
        self.assertTrue(crs.same_body(project.crs(), BODIES['mars']))
        self.assertTrue(project.ellipsoid().startswith('PARAMETER:3396190'))
        self.assertIsNotNone(self.dock.view_bbox(BODIES['mars']))
        self.assertIsNone(self.dock.view_bbox(BODIES['moon']))
        self.dock.tree.expandAll()
        self.picture('mars')
        path = os.path.join(tempfile.mkdtemp(), 'project.qgz')
        self.assertTrue(project.write(path))
        project.clear()
        before = list(self.errors)
        self.assertTrue(project.read(path))
        if Qgis.versionInt() < 40000:  # it looks for the Earth extent of each layer before loading the operations
            self.errors = before
        self.assertEqual(len(project.mapLayers()), 3)
        for layer in project.mapLayers().values():
            self.assertTrue(layer.isValid(), layer.name())
            self.assertTrue(crs.same_body(layer.crs(), BODIES['mars']), layer.name())
            self.assertTrue(layer.metadata().rights())

    def test_polar_and_other_body(self):
        """A polar map uses its projection; adding another body moves the project to it."""
        self.dock.add(ENTRIES['usgs:ceres_npole_Ceres_FC_HAMO_NPole'])
        self.wait()
        self.assertFalse(QgsProject.instance().crs().isGeographic())
        self.assertTrue(crs.same_body(QgsProject.instance().crs(), BODIES['ceres']))
        self.picture('ceres')
        for key, button, count in (('usgs:pluto_simp_cyl_NEWHORIZONS_PLUTO_MOSAIC', 'Hide those layers', 2),
                                   ('opm:moon_albedo', 'Hide those layers', 3), ('opm:mars_viking', 'New project', 1)):
            self.answer(button)
            self.dock.add(ENTRIES[key])
            self.wait()
            body = BODIES[ENTRIES[key]['body']]
            self.assertTrue(crs.same_body(QgsProject.instance().crs(), body))
            self.assertEqual(self.dock._other_bodies(body), [])
            self.assertEqual(len(QgsProject.instance().mapLayers()), count)
            self.assertTrue(QgsProject.instance().ellipsoid().startswith('PARAMETER:'))

    def earth(self):
        """Add a small layer of the Earth."""
        path = os.path.join(tempfile.mkdtemp(), 'earth.asc')
        with open(path, 'w', encoding='utf-8') as grid:
            grid.write('ncols 2\nnrows 2\nxllcorner -10\nyllcorner 30\ncellsize 5\n1 2\n3 4\n')
        earth = QgsRasterLayer(path, 'Earth')
        earth.setCrs(QgsCoordinateReferenceSystem('EPSG:4326'))
        QgsProject.instance().addMapLayer(earth)
        self.wait()

    def test_compare_sizes(self):
        """Mars next to the Earth: metres stay metres, in maps in metres and in degrees."""
        self.earth()
        self.answer('Compare sizes')
        self.dock.add(ENTRIES['opm:mars_viking'])
        self.wait()
        self.answer('Compare sizes')
        self.dock.add(ENTRIES['trek:LRO_WAC_Mosaic_Global_303ppd_v02'])
        self.wait()
        project = QgsProject.instance()
        self.assertEqual(project.crs().authid(), 'EPSG:3857')
        half = {'mars': 3396190 * math.pi, 'moon': 1737400 * math.pi}
        for layer in project.mapLayers().values():
            for body, expected in half.items():
                if crs.same_body(layer.crs(), BODIES[body]):
                    move = QgsCoordinateTransform(layer.crs(), project.crs(), project)
                    x = layer.extent().xMaximum()
                    self.assertAlmostEqual(move.transform(QgsPointXY(x, 0)).x() / expected, 1, places=6)
        for layer in project.mapLayers().values():
            if layer.name() != 'Earth':  # square, also the one in degrees, with its credit and system
                box = QgsCoordinateTransform(layer.crs(), project.crs(), project).transformBoundingBox(layer.extent())
                self.assertAlmostEqual(box.height() / box.width(), 1, places=3)
                self.assertTrue(layer.metadata().rights())
        self.iface.canvas.zoomToFullExtent()
        self.picture('compare')

    def test_compare_with_degrees(self):
        """A map in degrees that was already there is cut like the new one."""
        self.dock.add(ENTRIES['trek:Venus_Magellan_C3-MDIR_Colorized_Global_Mosaic_4641m'])
        self.wait()
        venus = list(QgsProject.instance().mapLayers().values())[0]
        self.assertAlmostEqual(venus.extent().yMaximum(), 90, places=1)
        self.answer('Compare sizes')
        self.dock.add(ENTRIES['opm:mars_viking'])
        self.wait()
        self.assertAlmostEqual(venus.extent().yMaximum(), 85.05, places=1)
        self.assertTrue(crs.same_body(venus.crs(), BODIES['venus']))
        self.assertTrue(venus.metadata().rights())
        self.picture('venus')

    def mercury_width(self):
        """Width of the maps of Mercury in the project, in metres."""
        project = QgsProject.instance()
        widths = []
        for layer in project.mapLayers().values():
            if crs.same_body(layer.crs(), BODIES['mercury']):
                move = QgsCoordinateTransform(layer.crs(), project.crs(), project)
                widths.append(2 * move.transform(QgsPointXY(layer.extent().xMaximum(), 0)).x())
        return widths

    def test_changes_without_the_panel(self):
        """Mercury keeps its size when the project or its layers change by other means."""
        expected = 2 * math.pi * 2440530
        project = QgsProject.instance()
        self.dock.add(ENTRIES['usgs:mercury_simp_cyl_MESSENGER_Color'])
        self.wait()
        mars = raster.layer(ENTRIES['opm:mars_viking'], BODIES['mars'])
        project.addMapLayer(mars)
        project.setCrs(mars.crs(), True)
        self.wait()
        self.assertAlmostEqual(self.mercury_width()[0] / expected, 1, places=4)
        for code in ('EPSG:3395', 'EPSG:32630', 'EPSG:3857'):
            project.setCrs(QgsCoordinateReferenceSystem(code), True)
            self.wait()
            if code != 'EPSG:32630':  # only the rules matter there: UTM does not draw the whole planet
                self.assertAlmostEqual(self.mercury_width()[0] / expected, 1, places=4)
        # A project without the rules, as saved by other means
        project.setCrs(mars.crs(), True)
        project.setTransformContext(QgsCoordinateTransformContext())
        path = os.path.join(tempfile.mkdtemp(), 'project.qgz')
        self.assertTrue(project.write(path))
        project.clear()
        self.assertTrue(project.read(path))
        self.wait()
        self.assertAlmostEqual(self.mercury_width()[0] / expected, 1, places=4)
        self.answer('Compare sizes')
        self.dock.add(ENTRIES['opm:mercury_basemap'])
        self.wait()
        self.assertEqual(project.crs().authid(), 'IAU_2015:49990')
        self.assertEqual(len(self.mercury_width()), 2)
        for width in self.mercury_width():
            self.assertAlmostEqual(width / expected, 1, places=4)
        self.errors = []  # QGIS complains before the plugin can add the rules

    def test_wrong_rules(self):
        """Projects saved with rules that take degrees without a code for metres are repaired."""
        project = QgsProject.instance()
        old = crs.body_crs(BODIES['bennu'])
        self.assertEqual((old.isValid(), old.authid(), crs.in_degrees(old)), (True, '', True))
        points = QgsVectorLayer('Point', 'Names', 'memory')
        points.setCrs(old)
        mars = raster.layer(ENTRIES['opm:mars_viking'], BODIES['mars'])
        project.addMapLayers([mars, points])
        project.setCrs(mars.crs(), True)
        context = QgsCoordinateTransformContext()
        context.addCoordinateOperation(old, mars.crs(), '+proj=noop', False)
        project.setTransformContext(context)
        move = QgsCoordinateTransform(points.crs(), project.crs(), project)
        self.assertAlmostEqual(move.transform(QgsPointXY(90, 0)).x(), 90)  # the bug
        path = os.path.join(tempfile.mkdtemp(), 'project.qgz')
        self.assertTrue(project.write(path))
        project.clear()
        self.assertTrue(project.read(path))
        self.wait()
        points = project.mapLayersByName('Names')[0]
        move = QgsCoordinateTransform(points.crs(), project.crs(), project)
        self.assertAlmostEqual(move.transform(QgsPointXY(90, 0)).x() / (math.pi / 2 * crs.datum(BODIES['bennu'])[2]), 1, places=4)
        self.errors = []  # QGIS complains before the plugin can add the rules

    def test_vector_sizes(self):
        """Vector data in degrees keep the size of their body next to another one."""
        self.dock.add(ENTRIES['opm:mars_viking'])
        self.wait()
        for key, radius in (('usgs:names_mercury_point', 2440530), ('usgs:names_bennu_poly', None)):
            self.answer('Compare sizes')
            self.dock.add(ENTRIES[key])
            self.wait()
            project = QgsProject.instance()
            body = BODIES[ENTRIES[key]['body']]
            layer = [item for item in project.mapLayers().values() if crs.same_body(item.crs(), body)][0]
            move = QgsCoordinateTransform(layer.crs(), project.crs(), project)
            expected = math.pi / 2 * (radius or crs.datum(body)[2])
            self.assertAlmostEqual(move.transform(QgsPointXY(90, 0)).x() / expected, 1, places=4)

    def test_keep_poles(self):
        """Without "Compare sizes" the maps in degrees stay whole."""
        self.dock.add(ENTRIES['opm:mars_viking'])
        self.wait()
        self.dock.project_crs.setChecked(False)
        self.dock.add(ENTRIES['trek:Venus_Magellan_C3-MDIR_Colorized_Global_Mosaic_4641m'])
        self.wait()
        tops = [layer.extent().yMaximum() for layer in QgsProject.instance().mapLayers().values()
                if layer.crs().isGeographic()]
        self.assertEqual(len(tops), 1)
        self.assertAlmostEqual(tops[0], 90, places=1)

    def test_change_project_by_hand(self):
        """The user moves a project with a planet to the usual systems of the Earth."""
        self.dock.add(ENTRIES['opm:mars_viking'])
        self.wait()
        self.dock.add(ENTRIES['trek:Mars_Viking_MDIM21_ClrMosaic_global_232m'])
        self.wait()
        for code in ('EPSG:3857', 'EPSG:4326'):
            QgsProject.instance().setCrs(QgsCoordinateReferenceSystem(code), True)
            self.wait()

    def test_earth_project(self):
        """A project that already shows the Earth."""
        self.earth()
        self.answer('Hide those layers')
        self.dock.add(ENTRIES['opm:moon_albedo'])
        self.wait()
        self.assertTrue(crs.same_body(QgsProject.instance().crs(), BODIES['moon']))

    def test_search(self):
        """A product found online can be added."""
        self.dock.tabs.setCurrentIndex(1)
        self.dock.search_body.setCurrentIndex(self.dock.search_body.findData('mars'))
        self.dock.text.setText('jezero')
        self.dock.search()
        self.wait()
        self.assertGreater(self.dock.results.topLevelItemCount(), 0)
        for row in range(self.dock.results.topLevelItemCount()):  # some products have no tiles
            self.dock.results.setCurrentItem(self.dock.results.topLevelItem(row))
            self.dock.add_selected()
            self.wait()
            if QgsProject.instance().mapLayers():
                break
        self.assertLess(self.iface.canvas.extent().width(), 90)
        self.assertEqual(len(QgsProject.instance().mapLayers()), 1)
        self.picture('search')


if __name__ == '__main__':
    unittest.main()
