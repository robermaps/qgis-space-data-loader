"""Plugin object: menu entry, toolbar button and the dock panel."""
import os

from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtGui import QAction, QIcon

TITLE = 'Planetary Data Loader'


class PlanetaryDataLoader:
    """Registers the panel in QGIS."""

    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.dock = None

    def initGui(self):  # noqa: N802 - name required by QGIS
        """Create the action."""
        icon = QIcon(os.path.join(os.path.dirname(__file__), 'icon.png'))
        self.action = QAction(icon, TITLE, self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setToolTip(QCoreApplication.translate('PlanetaryDataLoader', 'Add planetary maps and data'))
        self.action.toggled.connect(self.toggle)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(TITLE, self.action)

    def toggle(self, visible):
        """Show or hide the panel, creating it the first time."""
        if self.dock is None:
            if not visible:
                return
            from .dock import PlanetaryDock
            self.dock = PlanetaryDock(self.iface)
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
            self.dock.closed.connect(lambda: self.action.setChecked(False))
        self.dock.setVisible(visible)

    def unload(self):
        """Remove everything the plugin added."""
        self.iface.removePluginMenu(TITLE, self.action)
        self.iface.removeToolBarIcon(self.action)
        if self.dock is not None:
            self.dock.stop()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        self.action.deleteLater()
        self.action = None
