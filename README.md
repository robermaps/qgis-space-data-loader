<p align="center">
  <a href="https://robermaps.com/en/qgis-planetary-data-loader"><img src="images/header.jpg" alt="Mars divided into wedges, each one with a different map, surrounded by the Moon, Venus, Mercury, Ceres, Europa and Io" width="720"></a>
</p>

<h1 align="center"><img src="images/logo.svg" alt="" width="48" align="center"> Planetary Data Loader</h1>

<p align="center">
  <a href="https://robermaps.com/en/qgis-planetary-data-loader">Plugin page</a> ·
  <a href="https://robermaps.com/en/qgis-planetary-data-loader#catalogue">Full catalogue</a> ·
  <a href="https://robermaps.com/descargas/planetary_data_loader-1.0.0.zip">Download</a> ·
  <a href="https://github.com/robermaps/qgis-planetary-data/issues">Report a problem</a> ·
  <a href="mailto:planetarydataloader@robermaps.com">Contact</a> ·
  <a href="https://robermaps.com/qgis-planetary-data-loader">Español</a>
</p>

QGIS plugin to add maps and vector data of the Moon, Mars and more than 40 other planets, moons and asteroids. One package works in QGIS 3 (3.44 or later) and in QGIS 4.

It replaces [OpenPlanetary Tile Loader](https://github.com/robermaps/optileloader) and [OpenPlanetaryMap Tile Loader](https://github.com/robermaps/opmtileloader).

## Use

Open the panel from the toolbar or from *Web > Planetary Data Loader*, pick a layer and press **Add to QGIS**.

- **Catalogue** lists the bundled layers by body and provider.
- **Online search** finds more products in NASA Treks and in the USGS STAC catalogue.
- **Set the project to the layer's body** gives the project the coordinate system and ellipsoid of the body, so QGIS measures on it.
- If the project already shows another body, the panel asks what to do: hide those layers, compare sizes on the same map, start a new project or cancel.
- Vector datasets are saved as GeoPackage in the QGIS profile, in the `planetary_data_loader` folder. Large ones can be limited to the map view.
- Vector datasets let the map below be seen: polygons show only their outline, and the geologic units and albedo classes of Mars are half transparent, with one colour each. The colours of the units are those of this plugin (one hue for each kind of terrain, darker the older), not those of the printed map.

## Sources

| Provider | Content | Terms |
| --- | --- | --- |
| [OpenPlanetaryMap](https://openplanetarymap.org/) | Basemaps and datasets of Mars, the Moon, Mercury and Phobos | No licence published |
| [NASA Solar System Treks](https://trek.nasa.gov/) | Global mosaics and online search | NASA content, credit the mission |
| [USGS Astrogeology](https://astrowebmaps.wr.usgs.gov/webmapatlas/Layers/maps.html) | Global and polar mosaics, IAU nomenclature, Mars geology, craters and HiRISE footprints | Credit USGS and the data source |
| [USGS STAC](https://stac.astrogeology.usgs.gov/) | Elevation models and orthoimages | CC0-1.0 |
| [Murray Lab](https://murray-lab.caltech.edu/CTX/) | Mars CTX mosaic (beta01), hosted by Esri | Free use with credit |

Each layer keeps its credit and terms in the layer metadata. Check them before you publish a map:

- OpenPlanetaryMap publishes no licence: ask OpenPlanetary before you redistribute its maps.
- The lunar maps made with Kaguya (SELENE) data also need a credit to JAXA, and its terms apply.

Some products that the NASA Treks search returns have no map tiles. The panel tells you when you try to add one.

This plugin is not affiliated with any of these organisations.

## Coordinates and sizes

Every layer uses the sphere of its own body, with the IAU_2015 code when it exists. Map services usually label planetary coordinates with Earth codes such as EPSG:4326 or EPSG:3857; the plugin corrects that, so distances and areas are those of the body. The Titan mosaics of NASA Treks, centred on 180°, are recentred on 0°.

This also gives each body its real size. When the same tiles are loaded as a plain XYZ layer, Mars fills the same square as the Earth and its distances come out almost double.

### Measuring

QGIS measures on one body at a time: the one of the project. Leave the project in the coordinate system of the body you want to measure. The panel does it when *Set the project to the layer's body* is on.

### Layers of the same body that do not match

Each mosaic was made with its own positions of the craters, so two maps of the same body can differ by some kilometres. The gap changes from one area to another and the plugin cannot correct it. On Mercury, the Mariner mosaics are the ones that differ most (up to about 17 km near the south pole). These match within 1 or 2 km: *Messenger Global Mosaic May2016*, the two MESSENGER mosaics of NASA Treks and the polar mosaics of May 2013.

### Two bodies on one map

Choose **Compare sizes** when the panel asks. The layers stay together on a map in metres (Web Mercator if the project was in degrees), each with its own radius: Mars is 53 % as wide as the Earth, because their radii are 3,396 and 6,378 km.

- Compare widths at the equator only. The Mercator projection enlarges everything towards the poles, and by a different amount on each body.
- The position of one body over another means nothing. They only share the point 0°, 0°.
- Maps in degrees are cut at latitude 85°, like the Mercator maps, because they would stretch without end towards the poles. This also applies to the layers that were already on the map: add them again if you need the poles.
- Polar maps use another projection and are not comparable with the rest.
- Do not measure one body while the project is set to another.

### "No transform available" messages

No real conversion exists between the coordinates of two bodies, and QGIS shows an error each time it looks for one. The plugin stores in the project how to place each body next to the others (metres stay metres, and degrees stay degrees), so these errors do not appear while you work. It updates them when you open a project, add layers by other means or change the project system. The stored rules are listed in *Project > Properties > Transformations*.

QGIS 3.44 still looks for a conversion between the Earth and the body in three cases: the first time that you use each body, because its GPS tool keeps the rules it had at the start, and when it opens a saved project or starts a new one, because it changes the map without the rules of the project. This does not affect the map or the measurements, so the plugin closes those notices. They stay in the log messages panel. QGIS 4.4 does not show them.

## Network

Searches and vector downloads use the network settings of QGIS. Map tiles are read by GDAL, which receives the proxy set in *Settings > Options > Network* each time a map is added, but not its list of excluded addresses.

## Development

```sh
python3 scripts/build_catalog.py   # rebuild catalog.json from the services
python3 scripts/check_sources.py   # request a sample of every layer
python3 scripts/package.py         # create dist/planetary_data_loader.zip
python3 tests/test_catalog.py                  # the bundled catalogue
python3 tests/test_offline.py                  # with the Python of QGIS: the panel and a local server that also fails
PLANETARY_LIVE=1 python3 tests/test_qgis.py    # the same Python and a connection
PLANETARY_LIVE=1 python3 tests/test_panel.py   # the same, with the panel
```

Tested with QGIS 3.44.0, 3.44.14 and 4.4.0 on Linux, and with 3.44.16 and 4.4.0 on macOS. License: GPLv3.

QGIS 3.44 is the minimum because older versions ignore the sphere of the project when its coordinates are in metres, so their distances and areas on other bodies are wrong or empty.
