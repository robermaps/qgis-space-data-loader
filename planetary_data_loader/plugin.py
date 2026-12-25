"""Plugin object: menu entry, toolbar button and the dock panel."""
import os
import re

from qgis.PyQt.QtCore import QCoreApplication, QTimer, Qt
from qgis.PyQt.QtGui import QAction, QIcon
from qgis.core import Qgis, QgsProject

from . import crs

TITLE = 'Planetary Data Loader'


class PlanetaryDataLoader:
    """Registers the panel in QGIS."""

    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.dock = None
        self.connections = []

    def initGui(self):  # noqa: N802 - name required by QGIS
        """Create the action."""
        icon = QIcon(os.path.join(os.path.dirname(__file__), 'icon.png'))
        self.action = QAction(icon, TITLE, self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setToolTip(QCoreApplication.translate('PlanetaryDataLoader', 'Add planetary maps and data'))
        self.action.toggled.connect(self.toggle)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToWebMenu(TITLE, self.action)
        project = QgsProject.instance()
        self.connections = [(signal, self.relate)
                            for signal in (project.readProject, project.crsChanged, project.layersAdded)]
        if Qgis.versionInt() < 40000:
            self.connections.append((self.iface.messageBar().widgetAdded,
                                     lambda *_: QTimer.singleShot(0, self.close_false_alarms)))
        for signal, slot in self.connections:
            signal.connect(slot)
        self.relate()

    @staticmethod
    def relate(*_):
        """Keep the bodies in place when the project changes without the panel; does nothing without planets."""
        crs.relate()

    def close_false_alarms(self, *_):
        """Close the errors of QGIS 3.44 about converting the Earth to another body, which stay in the log.

        It keeps the GPS position and the previous map ready in the new system, without the rules of the project.
        """
        text = QCoreApplication.translate('QgsAppMissingGridHandler', 'No transform available between %1 and %2')
        pattern = re.compile(re.escape(text).replace('%1', '(.+)').replace('%2', '(.+)'))
        bar = self.iface.messageBar()
        for item in bar.items():
            found = pattern.fullmatch(item.text())
            if found and crs.is_false_alarm(*found.groups()):
                bar.popWidget(item)

    def toggle(self, visible):
        """Show or hide the panel, creating it the first time."""
        if self.dock is None:
            if not visible:
                return
            from .dock import PlanetaryDock
            self.dock = PlanetaryDock(self.iface)
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
            # The panel can also be closed or opened from its own title bar and from View > Panels
            self.dock.toggleViewAction().toggled.connect(self.action.setChecked)
        self.dock.setVisible(visible)
        if visible:
            self.dock.raise_()

    def unload(self):
        """Remove everything the plugin added."""
        for signal, slot in self.connections:
            signal.disconnect(slot)
        self.connections = []
        self.iface.removePluginWebMenu(TITLE, self.action)
        self.iface.removeToolBarIcon(self.action)
        if self.dock is not None:
            self.dock.stop()
            self.dock.toggleViewAction().toggled.disconnect(self.action.setChecked)
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        self.action.deleteLater()
        self.action = None
