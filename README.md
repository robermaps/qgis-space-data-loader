# Planetary Data Loader

QGIS plugin to add maps and vector data of the Moon, Mars and more than 40 other planets, moons and asteroids. One package works in QGIS 3.34 or later and in QGIS 4.

It replaces [OpenPlanetary Tile Loader](https://github.com/robermaps/optileloader) and [OpenPlanetaryMap Tile Loader](https://github.com/robermaps/opmtileloader).

## Use

Open the panel from the toolbar or from *Plugins > Planetary Data Loader*, pick a layer and press **Add to QGIS**.

- **Catalogue** lists the bundled layers by body and provider.
- **Online search** finds more products in NASA Treks and in the USGS STAC catalogue.
- **Set the project to the layer's body** gives the project the coordinate system and ellipsoid of the body. Layers of different bodies cannot share a map.
- Vector datasets are saved as GeoPackage in the QGIS profile, in the `planetary_data_loader` folder. Large ones can be limited to the map view.

## Sources

| Provider | Content | Terms |
| --- | --- | --- |
| [OpenPlanetaryMap](https://openplanetarymap.org/) | Basemaps and datasets of Mars, the Moon, Mercury and Phobos | No licence published |
| [NASA Solar System Treks](https://trek.nasa.gov/) | Global mosaics and online search | NASA content, credit the mission |
| [USGS Astrogeology](https://astrowebmaps.wr.usgs.gov/webmapatlas/Layers/maps.html) | Global and polar mosaics, IAU nomenclature, Mars geology, craters and HiRISE footprints | Credit USGS and the data source |
| [USGS STAC](https://stac.astrogeology.usgs.gov/) | Elevation models and orthoimages | CC0-1.0 |
| [Murray Lab](https://murray-lab.caltech.edu/CTX/) | Mars CTX mosaic (beta01), hosted by Esri | Free use with credit |

Each layer keeps its credit and terms in the layer metadata. Check them before you publish a map. This plugin is not affiliated with any of these organisations.

## Coordinates

Every layer uses the sphere of its own body, with the IAU_2015 code when it exists. Map services usually label planetary coordinates with Earth codes such as EPSG:4326 or EPSG:3857; the plugin corrects that, so distances and areas are those of the body. The Titan mosaics of NASA Treks, centred on 180°, are recentred on 0°.

Tiles are read through GDAL, which uses its own network settings: maps may not load behind a proxy that is only configured in QGIS.

## Development

```sh
python3 scripts/build_catalog.py   # rebuild catalog.json from the services
python3 scripts/check_sources.py   # request a sample of every layer
python3 scripts/package.py         # create dist/planetary_data_loader.zip
PLANETARY_LIVE=1 python3 tests/test_qgis.py    # with the Python of QGIS
PLANETARY_LIVE=1 python3 tests/test_panel.py   # the same, with the panel
```

Tested with QGIS 3.44.16 and 4.4.0. License: GPLv3.
