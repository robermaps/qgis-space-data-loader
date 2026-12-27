"""The bundled catalogue (catalog.json) of bodies, providers and layers."""
import json
import os
import textwrap

with open(os.path.join(os.path.dirname(__file__), 'catalog.json'), encoding='utf-8') as _file:
    _DATA = json.load(_file)

PROVIDERS = _DATA['providers']
BODIES = _DATA['bodies']
LAYERS = _DATA['layers']


def summary(text):
    """Beginning of a long description, in whole words."""
    return textwrap.shorten(text or '', 600, placeholder='\u2026')


def credit(entry):
    """Attribution text of a layer."""
    provider = PROVIDERS[entry['provider']]
    return ' / '.join(x for x in (entry.get('credit'), provider['credit']) if x)


def details(entry):
    """Plain (label, value) pairs describing a layer."""
    provider = PROVIDERS[entry['provider']]
    return [('Provider', provider['name']), ('Credit', credit(entry)),
            ('Terms', entry.get('terms') or provider['terms'])]
