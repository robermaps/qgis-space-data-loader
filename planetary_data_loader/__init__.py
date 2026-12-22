"""Planetary Data Loader: maps and data of planets, moons and asteroids for QGIS."""


def classFactory(iface):  # pylint: disable=invalid-name
    """Entry point called by QGIS."""
    from .plugin import PlanetaryDataLoader
    return PlanetaryDataLoader(iface)
