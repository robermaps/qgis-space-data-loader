"""Checks of the bundled catalogue. They do not need QGIS or a connection."""
import json
import os
import unittest

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'planetary_data_loader', 'catalog.json')
FIELDS = {'tiles': ('url', 'grid', 'max_zoom'), 'wms': ('url', 'layer', 'crs', 'bounds', 'resolution'),
          'wfs': ('url', 'layer'), 'carto': ('table', 'page'), 'ogcapi': ('url', 'page')}


class CatalogTest(unittest.TestCase):
    """Structure of catalog.json."""

    @classmethod
    def setUpClass(cls):
        with open(PATH, encoding='utf-8') as source:
            cls.data = json.load(source)

    def test_layers_are_complete(self):
        """Every layer has the fields its service needs."""
        for entry in self.data['layers']:
            with self.subTest(entry['id']):
                self.assertIn(entry['body'], self.data['bodies'])
                self.assertIn(entry['provider'], self.data['providers'])
                for field in ('name', 'type') + FIELDS[entry['service']]:
                    self.assertIn(field, entry)

    def test_ids_are_unique(self):
        """Ids name files and layers."""
        ids = [entry['id'] for entry in self.data['layers']]
        self.assertEqual(len(ids), len(set(ids)))

    def test_urls_are_https(self):
        """No layer is requested in clear."""
        for entry in self.data['layers']:
            self.assertTrue(entry.get('url', 'https://').startswith('https://'), entry['id'])


if __name__ == '__main__':
    unittest.main()
