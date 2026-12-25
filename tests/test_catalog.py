"""Checks of the bundled catalogue. They do not need QGIS or a connection."""
import configparser
import json
import math
import os
import re
import unittest

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'planetary_data_loader')
PATH = os.path.join(FOLDER, 'catalog.json')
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

    def test_classes_have_colours(self):
        """Every class has a different and valid colour."""
        classes = {entry['id']: entry['classes'] for entry in self.data['layers'] if 'classes' in entry}
        self.assertEqual(sorted(classes), ['opm:mars_albedo', 'usgs:mars_geology_units'])
        for key, value in classes.items():
            with self.subTest(key):
                colors = list(value['colors'].values())
                self.assertEqual(len(set(colors)), len(colors))
                for color in colors:
                    self.assertRegex(color, '^#[0-9a-f]{6}$')

    def test_descriptions_end_well(self):
        """The long ones are cut after a whole word."""
        for entry in self.data['layers']:
            text = entry.get('description', '')
            self.assertTrue(len(text) < 590 or text[-1] in '.)\u2026', entry['id'])

    def test_urls_are_https(self):
        """No layer is requested in clear."""
        for entry in self.data['layers']:
            self.assertTrue(entry.get('url', 'https://').startswith('https://'), entry['id'])

    def test_nothing_looks_like_a_password(self):
        """plugins.qgis.org blocks a version with long mixed texts that detect-secrets takes for keys."""
        with open(PATH, encoding='utf-8') as source:
            for text in re.findall(r'"([A-Za-z0-9+/\-_=]+)"', source.read()):
                entropy = -sum(text.count(c) / len(text) * math.log2(text.count(c) / len(text)) for c in set(text))
                self.assertLessEqual(entropy, 4.5, text)


class MetadataTest(unittest.TestCase):
    """metadata.txt, read as plugins.qgis.org does."""

    def test_fields(self):
        """The required fields are there and the links are public addresses."""
        parser = configparser.ConfigParser()
        parser.optionxform = str
        parser.read(os.path.join(FOLDER, 'metadata.txt'), encoding='utf-8')
        data = dict(parser.items('general'))
        for field in ('name', 'description', 'version', 'qgisMinimumVersion', 'author', 'email', 'about', 'tracker',
                      'repository', 'homepage'):
            self.assertTrue(data.get(field), field)
        for field in ('tracker', 'repository', 'homepage'):
            self.assertTrue(data[field].startswith('https://'), field)
        self.assertTrue(data['changelog'].startswith(data['version'] + ':'))


if __name__ == '__main__':
    unittest.main()
