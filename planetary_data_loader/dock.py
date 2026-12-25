"""The panel: bundled catalogue, online search and the actions that add layers."""
import traceback
from html import escape

from qgis.PyQt.QtCore import QTimer, Qt
from qgis.PyQt.QtWidgets import (QCheckBox, QComboBox, QDockWidget, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                                 QPushButton, QSplitter, QTabWidget, QTextBrowser, QTreeWidget, QTreeWidgetItem,
                                 QVBoxLayout, QWidget)
from qgis.core import (Qgis, QgsApplication, QgsCoordinateTransform, QgsCsException, QgsFeedback, QgsMessageLog,
                       QgsProject, QgsRectangle, QgsTask)

from . import crs, net, raster, search, vector
from .catalog import BODIES, LAYERS, PROVIDERS, credit, details

TITLE = 'Planetary Data Loader'
USER_ROLE = Qt.ItemDataRole.UserRole


class _Task(QgsTask):
    """Runs function(feedback, progress) in the background and hands over its result."""

    def __init__(self, title, function, done, failed):
        super().__init__(title, QgsTask.Flag.CanCancel)
        self.function, self.done, self.failed = function, done, failed
        self.feedback = QgsFeedback()
        self.result, self.error = None, None

    def run(self):
        """Background thread."""
        try:
            self.result = self.function(self.feedback, self.setProgress)
            return True
        except net.Cancelled:
            return False
        # Only the text: the exception would keep the layers of this thread alive
        except (net.DownloadError, OSError) as error:
            self.error = str(error)
        except Exception as error:  # noqa: BLE001 - any other one must not end in an error window of QGIS
            self.error = 'Unexpected answer or error ({}: {}). The details are in the log messages panel'.format(
                type(error).__name__, error)
            QgsMessageLog.logMessage(traceback.format_exc(), TITLE, Qgis.MessageLevel.Critical)
        return False

    def cancel(self):
        """Stop the request in progress too."""
        self.feedback.cancel()
        super().cancel()

    def finished(self, success):
        """Main thread."""
        if success:
            self.done(self.result)
        else:
            self.failed(self.error)


class PlanetaryDock(QDockWidget):
    """Dock panel of the plugin."""

    def __init__(self, iface):
        super().__init__(TITLE, iface.mainWindow())
        self.setObjectName('PlanetaryDataLoaderDock')
        self.iface = iface
        self.tasks = set()

        self.body = QComboBox()
        self.body.addItem(self.tr('All bodies'), None)
        for key, body in BODIES.items():
            self.body.addItem(body['name'], key)
        self.kind = QComboBox()
        self.kind.addItem(self.tr('Maps and data'), None)
        self.kind.addItem(self.tr('Maps'), 'raster')
        self.kind.addItem(self.tr('Data'), 'vector')
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(self.tr('Filter by name, provider or description'))
        self.filter.setClearButtonEnabled(True)
        self.tree = self._tree()
        catalogue = QWidget()
        layout = QVBoxLayout(catalogue)
        row = QHBoxLayout()
        row.addWidget(self.body, 1)
        row.addWidget(self.kind, 1)
        layout.addLayout(row)
        layout.addWidget(self.filter)
        layout.addWidget(self.tree)

        self.source = QComboBox()
        self.source.addItem('NASA Solar System Treks', 'trek')
        self.source.addItem(self.tr('USGS analysis-ready data (STAC)'), 'stac')
        self.search_body = QComboBox()
        self.text = QLineEdit()
        self.text.setPlaceholderText(self.tr('Words to search (empty: everything)'))
        self.in_view = QCheckBox(self.tr('Only in the current map view'))
        self.search_button = QPushButton(self.tr('Search'))
        self.results = self._tree()
        online = QWidget()
        layout = QVBoxLayout(online)
        row = QHBoxLayout()
        row.addWidget(self.source, 2)
        row.addWidget(self.search_body, 1)
        layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.text, 1)
        row.addWidget(self.search_button)
        layout.addLayout(row)
        layout.addWidget(self.in_view)
        layout.addWidget(self.results)

        self.tabs = QTabWidget()
        self.tabs.addTab(catalogue, self.tr('Catalogue'))
        self.tabs.addTab(online, self.tr('Online search'))
        self.info = QTextBrowser()
        self.info.setOpenExternalLinks(True)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.tabs)
        splitter.addWidget(self.info)
        splitter.setSizes([480, 160])
        self.project_crs = QCheckBox(self.tr("Set the project to the layer's body"))
        self.project_crs.setToolTip(self.tr(
            'Uses the coordinate system and the ellipsoid of the body, so layers line up and distances are right.'))
        self.project_crs.setChecked(True)
        self.add_button = QPushButton(self.tr('Add to QGIS'))
        self.add_button.setEnabled(False)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.project_crs)
        layout.addWidget(self.add_button)
        layout.addWidget(self.status)
        self.setWidget(content)

        self.body.currentIndexChanged.connect(self.fill)
        self.kind.currentIndexChanged.connect(self.fill)
        self.filter.textChanged.connect(self.fill)
        self.source.currentIndexChanged.connect(self._fill_search_bodies)
        self.search_button.clicked.connect(self.search)
        self.text.returnPressed.connect(self.search)
        self.tabs.currentChanged.connect(self._selected)
        self.add_button.clicked.connect(self.add_selected)
        self.fill()
        self._fill_search_bodies()

    def _tree(self):
        tree = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.itemSelectionChanged.connect(self._selected)
        tree.itemDoubleClicked.connect(lambda _item, _column: self.add_selected())
        return tree

    # Catalogue

    def fill(self):
        """Show the catalogue entries that pass the filters, by body and provider."""
        self.tree.clear()
        words = self.filter.text().lower().split()
        chosen, kind = self.body.currentData(), self.kind.currentData()
        for key, body in BODIES.items():
            if chosen not in (None, key):
                continue
            groups = {}
            for entry in LAYERS:
                if entry['body'] != key or kind not in (None, entry['type']):
                    continue
                provider = PROVIDERS[entry['provider']]['name']
                text = ' '.join((entry['name'], body['name'], provider, entry.get('description', ''))).lower()
                if all(word in text for word in words):
                    groups.setdefault(provider, []).append(entry)
            if groups:
                parent = QTreeWidgetItem(self.tree, [body['name']])
                for provider, entries in groups.items():
                    group = QTreeWidgetItem(parent, [provider])
                    for entry in entries:
                        self._item(group, entry)
                    group.setExpanded(True)
                parent.setExpanded(chosen is not None or bool(words))

    @staticmethod
    def _item(parent, entry):
        item = QTreeWidgetItem(parent, [entry['name']])
        item.setData(0, USER_ROLE, (entry,))  # Qt would sort the keys of a dictionary, and with them the legends
        item.setToolTip(0, escape(entry['name']))
        return item

    def _current_tree(self):
        return self.tree if self.tabs.currentIndex() == 0 else self.results

    def selected(self):
        """Entry selected in the visible tab, or None."""
        items = self._current_tree().selectedItems()
        return items[0].data(0, USER_ROLE)[0] if items else None

    def _selected(self):
        entry = self.selected()
        self.add_button.setEnabled(entry is not None)
        if entry is None:
            self.info.clear()
            return
        rows = ''.join('<p><b>{}:</b> {}</p>'.format(self.tr(k), escape(v)) for k, v in details(entry))
        self.info.setHtml('<h4>{}: {}</h4><p>{}</p>{}<p><a href="{}">{}</a></p>'.format(
            BODIES[entry['body']]['name'], escape(entry['name']), escape(entry.get('description', '')), rows,
            escape(PROVIDERS[entry['provider']]['url']), self.tr('Provider website')))

    # Online search

    def _fill_search_bodies(self):
        self.search_body.clear()
        for key in search.TREK_BODIES if self.source.currentData() == 'trek' else search.STAC_BODIES:
            self.search_body.addItem(BODIES[key]['name'], key)

    def search(self):
        """Look for products online."""
        if not self.search_button.isEnabled():  # Enter was pressed again during a search
            return
        key, text = self.search_body.currentData(), self.text.text()
        bbox = None
        if self.in_view.isChecked():
            bbox = self.view_bbox(BODIES[key])
            if bbox is None:
                self._message(self.tr('The map view does not show this body. Add one of its maps first.'), True)
                return
        function = search.trek if self.source.currentData() == 'trek' else search.stac
        self.search_button.setEnabled(False)
        self.results.clear()

        def done(entries):
            self.search_button.setEnabled(True)
            for entry in entries:
                self._item(self.results, entry)
            text = self.tr('{} results').format(len(entries))
            if len(entries) >= search.LIMIT:
                text += ' ' + self.tr('(there may be more: add words or limit the area)')
            self.status.setText(text)

        def failed(error):
            self.search_button.setEnabled(True)
            self._failed(error)

        self._start(self.tr('Searching planetary data'), lambda feedback, progress: function(key, text, bbox, feedback),
                    done, failed)

    # Adding layers

    def view_bbox(self, body):
        """Map view as west, south, east, north in the body's degrees; None if it shows another body."""
        canvas = self.iface.mapCanvas()
        source = canvas.mapSettings().destinationCrs()
        if not crs.same_body(source, body):
            return None
        transform = QgsCoordinateTransform(source, crs.body_crs(body), QgsProject.instance())
        try:
            box = transform.transformBoundingBox(canvas.extent())
        except QgsCsException:
            return None
        box = box.intersect(QgsRectangle(-180, -90, 180, 90))
        if box.isEmpty():
            return None
        return box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum()

    def add_selected(self):
        """Add the selected entry."""
        entry = self.selected()
        if entry:
            self.add(entry)

    def add(self, entry):
        """Add an entry to the project, downloading it first if needed."""
        body = BODIES[entry['body']]
        choice = self._make_room(body)
        if choice is None:
            return
        use_body = choice == 'body'
        if entry['type'] == 'vector':
            self._add_vector(entry, body, use_body)
        else:
            square = choice == 'compare' and crs.is_mercator(QgsProject.instance().crs())
            self._start(entry['name'], lambda feedback, progress: self._open_raster(entry, body, square, feedback),
                        lambda result: self._finish(*result, use_body))

    @staticmethod
    def _open_raster(entry, body, square, feedback):
        """Background thread: QGIS reads some tiles to open the layer, which would block the window."""
        if entry['service'] == 'trek':
            entry = search.resolve_trek(entry, feedback)
        layer = raster.layer(entry, body, square)
        layer.moveToThread(QgsApplication.instance().thread())
        return layer, entry

    def _question(self, title):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        return box

    def _add_vector(self, entry, body, use_body):
        bbox = None
        if entry.get('large'):
            box = self._question(entry['name'])
            box.setText(self.tr('This dataset is large and the full download can take several minutes.'))
            view = box.addButton(self.tr('Current map view'), QMessageBox.ButtonRole.AcceptRole)
            whole = box.addButton(self.tr('Whole dataset'), QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(view)  # macOS would choose another one
            box.exec()
            if box.clickedButton() == view:
                bbox = self.view_bbox(body)
                if bbox is None:
                    self._message(self.tr('The map view does not show this body. Add one of its maps first.'), True)
                    return
            elif box.clickedButton() != whole:
                return
        suffix = ' ({})'.format(self.tr('map view')) if bbox else ''
        self._start(entry['name'],
                    lambda feedback, progress: vector.download(entry, body, bbox, feedback, progress),
                    lambda path: self._finish(vector.layer(path, entry, suffix), entry, use_body))

    def _finish(self, layer, entry, use_body):
        if not layer.isValid():
            self._message(self.tr('Could not open {}. The service may be down.').format(entry['name']), True)
            return
        body = BODIES[entry['body']]
        layer.setName('{} - {}'.format(body['name'], layer.name()))
        metadata = layer.metadata()
        metadata.setTitle(layer.name())
        metadata.setAbstract(entry.get('description', ''))
        metadata.setRights([credit(entry)])
        metadata.setLicenses([entry.get('terms') or PROVIDERS[entry['provider']]['terms']])
        layer.setMetadata(metadata)
        project = QgsProject.instance()
        change = use_body and not crs.same_body(project.crs(), body)
        if use_body and entry.get('crs') in ('north', 'south'):
            change = change or project.crs() != layer.crs()
        canvas = self.iface.mapCanvas()
        crs.relate(layer.crs())
        if change:  # before adding the layer, or QGIS tries to draw it on the previous body
            crs.use_in_project(layer.crs())
            canvas.setDestinationCrs(layer.crs())
        project.addMapLayer(layer)
        # QGIS handles the first layer of a project later: it sets the ellipsoid and the view again
        layer_id = layer.id()
        QTimer.singleShot(0, lambda: self._settle(layer_id, entry, change))
        if crs.same_body(project.crs(), body):
            self._message(self.tr('Added {}').format(layer.name()))
        else:
            self._message(self.tr('Added {}. The project uses the coordinate system of another body, so do not '
                                  'measure this one.').format(layer.name()), True)

    def _other_bodies(self, body):
        """Layer tree nodes of the visible layers that belong to other bodies."""
        nodes = []
        for node in QgsProject.instance().layerTreeRoot().findLayers():
            layer = node.layer()
            if layer and layer.isSpatial() and layer.crs().isValid() and node.isVisible() \
                    and not crs.same_body(layer.crs(), body):
                nodes.append(node)
        return nodes

    def _make_room(self, body):
        """Ask what to do with the layers of other bodies.

        Returns 'body' to move the project to the body, 'compare' to keep all the bodies on the
        map, 'keep' to leave the project as it is and None to cancel.
        """
        if not self.project_crs.isChecked():
            return 'keep'
        others = self._other_bodies(body)
        if not others:
            return 'body'
        box = self._question(TITLE)
        box.setText(self.tr('This project shows layers of other bodies, and a map can only measure one body.'))
        box.setInformativeText('\n'.join(node.name() for node in others[:5]) + ('\n...' if len(others) > 5 else ''))
        hide = box.addButton(self.tr('Hide those layers'), QMessageBox.ButtonRole.AcceptRole)
        compare = box.addButton(self.tr('Compare sizes'), QMessageBox.ButtonRole.AcceptRole)
        compare.setToolTip(self.tr('Keep all the layers, in metres, on a Mercator map'))
        new = box.addButton(self.tr('New project'), QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(hide)  # macOS would choose another one
        box.exec()
        if box.clickedButton() == hide:
            for node in others:
                node.setItemVisibilityChecked(False)
            return 'body'
        if box.clickedButton() == compare:
            project = QgsProject.instance()
            degrees = crs.in_degrees(project.crs()) or not project.crs().isValid()
            if degrees:  # degrees, or no system at all, hide the size of the bodies
                for node in others:
                    crs.relate(node.layer().crs())
                crs.use_earth_mercator()
            if crs.is_mercator(project.crs()):
                for node in others:
                    if node.layer().type() == Qgis.LayerType.Raster:
                        raster.cut_poles(node.layer())
            if degrees:
                self.iface.mapCanvas().zoomToFullExtent()
            return 'compare'
        return 'body' if box.clickedButton() == new and self.iface.newProject(True) else None

    def _settle(self, layer_id, entry, change):
        """Last adjustments of the project and the view after adding a layer."""
        layer = QgsProject.instance().mapLayer(layer_id)
        if layer is None:
            return
        if change:
            crs.fix_ellipsoid()
            self.iface.mapCanvas().setExtent(layer.extent())
            self.iface.mapCanvas().refresh()
        self._zoom(layer, entry)

    def _zoom(self, layer, entry):
        """Show the area of a product found online: most of them are small regions."""
        if entry['service'] == 'cog':
            source, extent = layer.crs(), layer.extent()
        elif entry.get('extent'):
            source, extent = crs.body_crs(BODIES[entry['body']]), QgsRectangle(*entry['extent'])
        else:
            return
        canvas = self.iface.mapCanvas()
        target = canvas.mapSettings().destinationCrs()
        if not crs.same_body(target, BODIES[entry['body']]):
            return
        try:
            canvas.setExtent(QgsCoordinateTransform(source, target, QgsProject.instance()).transformBoundingBox(extent))
        except QgsCsException:
            return
        canvas.refresh()

    # Background work and messages

    def _start(self, title, function, done, failed=None):
        def finish(callback, value):
            self.tasks.discard(task)
            self.status.clear()
            callback(value)

        task = _Task(title, function, lambda result: finish(done, result),
                     lambda error: finish(failed or self._failed, error))
        self.tasks.add(task)
        self.status.setText(self.tr('Working: {}').format(title))
        manager = QgsApplication.taskManager()
        # QGIS ends its idle threads after 30 seconds and, with each one, the definition of the systems
        # that it was the first to use: the layers would lose the size and the position of their body
        manager.threadPool().setExpiryTimeout(-1)
        manager.addTask(task)

    def _failed(self, error):
        if error is not None:  # None when it was cancelled
            self._message(error, True)

    def _message(self, text, warning=False):
        level = Qgis.MessageLevel.Warning if warning else Qgis.MessageLevel.Success
        self.iface.messageBar().pushMessage(TITLE, escape(text), level=level, duration=8 if warning else 4)

    def stop(self):
        """Cancel the background work (the plugin is being unloaded)."""
        for task in list(self.tasks):
            task.done = task.failed = lambda value: None
            task.cancel()
        self.tasks.clear()
