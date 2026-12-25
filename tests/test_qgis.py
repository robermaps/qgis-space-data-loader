"""Checks inside QGIS. Run them with the Python of QGIS; live ones need a connection.

    PLANETARY_LIVE=1 python3 -m unittest discover tests
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    from osgeo import gdal
    from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsDistanceArea, QgsGeometry,
                           QgsPointXY, QgsProject, QgsRectangle)
    from qgis.testing import start_app
except ImportError as error:
    raise unittest.SkipTest('QGIS is not available') from error

start_app()

from planetary_data_loader import crs, raster, search, vector  # noqa: E402
from planetary_data_loader.catalog import BODIES, LAYERS  # noqa: E402

ENTRIES = {entry['id']: entry for entry in LAYERS}
LIVE = unittest.skipUnless(os.environ.get('PLANETARY_LIVE'), 'needs PLANETARY_LIVE=1')


class CrsTest(unittest.TestCase):
    """Coordinate systems."""

    def test_all_are_valid(self):
        """Each body has valid systems on its own sphere, close to the catalogue radius."""
        for key, body in BODIES.items():
            for kind in ('geographic', 'mercator', 'north', 'south'):
                with self.subTest(body=key, kind=kind):
                    system = crs.body_crs(body, kind)
                    self.assertTrue(system.isValid())
                    self.assertTrue(crs.same_body(system, body))
                    self.assertTrue(crs.same_body(system.toGeographicCrs(), body))
            self.assertLess(abs(crs.datum(body)[2] / body['radius'] - 1), 0.02, key)

    def test_transform_and_distance(self):
        """One degree of longitude on the equator of Mars, in each system."""
        mars = BODIES['mars']
        degree = math.radians(1) * 3396190
        geographic = crs.body_crs(mars)
        transform = QgsCoordinateTransform(geographic, crs.body_crs(mars, 'mercator'), QgsProject.instance())
        self.assertAlmostEqual(transform.transform(QgsPointXY(1, 0)).x(), degree, delta=1)
        polar = QgsCoordinateTransform(geographic, crs.body_crs(mars, 'north'), QgsProject.instance())
        point = polar.transform(QgsPointXY(90, 45))
        self.assertAlmostEqual(point.x(), 2 * 3396190 * math.tan(math.radians(22.5)), delta=1)
        self.assertAlmostEqual(point.y(), 0, delta=1)
        crs.use_in_project(geographic)
        measure = QgsDistanceArea()
        measure.setSourceCrs(geographic, QgsProject.instance().transformContext())
        measure.setEllipsoid(QgsProject.instance().ellipsoid())
        self.assertAlmostEqual(measure.measureLine(QgsPointXY(0, 0), QgsPointXY(1, 0)), degree, delta=50)

    def test_other_body(self):
        """The Earth and the Moon are not Mars."""
        self.assertFalse(crs.same_body(crs.body_crs(BODIES['moon']), BODIES['mars']))


class RasterTest(unittest.TestCase):
    """Raster sources."""

    def test_all_open(self):
        """GDAL accepts every definition and keeps the system of the body."""
        for entry in LAYERS:
            if entry['type'] == 'raster':
                with self.subTest(entry['id']):
                    dataset = gdal.Open(raster.source(entry, BODIES[entry['body']]))
                    self.assertIsNotNone(dataset)
                    system = QgsCoordinateReferenceSystem.fromWkt(dataset.GetProjection())
                    self.assertTrue(crs.same_body(system, BODIES[entry['body']]))

    @LIVE
    def test_pixels(self):
        """One layer of each kind returns an image, not a blank block."""
        for key in ('opm:mars_viking', 'opm:moon_basemap', 'trek:Mars_Viking_MDIM21_ClrMosaic_global_232m',
                    'trek:LRO_WAC_Mosaic_Global_303ppd_v02', 'trek:Titan_ISS_P19658_Mosaic_Global_4km', 'murray:ctx',
                    'usgs:mars_simp_cyl_MDIM21', 'usgs:mars_npole_MDIM21_north', 'usgs:pluto_simp_cyl_NEWHORIZONS_PLUTO_MOSAIC'):
            with self.subTest(key):
                layer = raster.layer(ENTRIES[key], BODIES[ENTRIES[key]['body']])
                block = layer.dataProvider().block(1, layer.extent(), 256, 256)
                values = {block.value(row, column) for row in range(0, 256, 16) for column in range(0, 256, 16)}
                self.assertGreater(len(values), 10)


class OutlineTest(unittest.TestCase):
    """Outlines that cross the 180 meridian."""

    def check(self, wkt, area, parts):
        result = vector.split_outline(QgsGeometry.fromWkt(wkt))
        self.assertAlmostEqual(result.area(), area, places=6)
        self.assertEqual(len(result.asGeometryCollection()), parts)
        self.assertGreaterEqual(result.boundingBox().xMinimum(), -180)
        self.assertLessEqual(result.boundingBox().xMaximum(), 180)
        self.assertTrue(result.isGeosValid())

    def test_split(self):
        """Crossing 180, longitudes up to 360, around a pole, and a piece stored as a hole."""
        self.check('Polygon((170 0, -170 0, -170 10, 170 10, 170 0))', 200, 2)
        self.check('Polygon((350 0, 10 0, 10 10, 350 10, 350 0))', 200, 1)
        self.check('Polygon((-180 80, -90 80, 0 80, 90 80, 180 80, -180 80))', 3600, 1)
        self.check('Polygon((170 0, -170 0, -170 10, 170 10, 170 0),(178 2, -178 2, -178 4, 178 4, 178 2))', 192, 2)
        self.check('Polygon((170 0, -170 0, -170 10, 170 10, 170 0),(20 0, 30 0, 30 10, 20 10, 20 0))', 300, 3)

    def test_keep(self):
        """The others do not change."""
        whole = QgsGeometry.fromWkt('Polygon((-20 0, 20 0, 20 10, -20 10, -20 0))')
        self.assertTrue(vector.split_outline(whole).equals(whole))


@LIVE
class DownloadTest(unittest.TestCase):
    """Vector downloads and online search."""

    def test_vector(self):
        """One dataset of each service, stored with the system of the body."""
        for key, bbox in (('opm:moon_apollo_sites', None), ('usgs:names_mars_point', None),
                          ('usgs:names_bennu_poly', None), ('usgs:mars_craters', (0, -5, 5, 5))):
            with self.subTest(key):
                entry = ENTRIES[key]
                path = vector.download(entry, BODIES[entry['body']], bbox)
                layer = vector.layer(path, entry)
                self.assertTrue(layer.isValid())
                self.assertGreater(layer.featureCount(), 0)
                self.assertTrue(crs.same_body(layer.crs(), BODIES[entry['body']]))
                self.assertTrue(crs.in_degrees(layer.crs()))
                self.assertEqual(layer.crs(), crs.body_crs(BODIES[entry['body']]))
                self.assertTrue(QgsRectangle(-181, -91, 361, 91).contains(layer.extent()))
                del layer
                os.remove(path)

    def test_search(self):
        """Both services return products that open."""
        found = search.trek('mars', 'olympus')
        self.assertTrue(found)
        self.assertTrue(raster.layer(search.resolve_trek(found[0]), BODIES['mars']).isValid())
        found = search.stac('mars', 'ctx', (77, 18, 78, 19))
        self.assertTrue(found)
        self.assertTrue(raster.layer(found[0], BODIES['mars']).isValid())


if __name__ == '__main__':
    unittest.main()
