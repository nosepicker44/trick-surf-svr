"""Offline library index. Rows retain file identity after filtering and sorting."""

import gzip
import hashlib
import json
import zlib
from collections import Counter
from datetime import datetime, timezone
from threading import Event

from PySide6.QtCore import QAbstractTableModel, QItemSelectionModel, QModelIndex, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QLineEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from tricksurf import core
from tricksurf.storage import save_json
from tricksurf.ui.widgets import Worker, button, label, row

COLUMNS = (
    '★',
    'Trick',
    'Surfer',
    'Map',
    'Run',
    'Rank',
    'Time (s)',
    'Entry speed',
    'Style',
    'Rep',
    'Downloaded · UTC',
    'Duplicate',
)
ROLE = Qt.ItemDataRole


def catalog(root, cancel):
    found = []
    for path in (root / 'replays').rglob('*.replay'):
        if cancel.is_set():
            return []
        meta = core.record_metadata(path)
        if not meta:
            continue
        try:
            modified = path.stat().st_mtime
        except OSError:
            continue
        try:
            with path.open('rb') as stream:
                compressed = stream.read(2) == b'\x1f\x8b'
                stream.seek(0)
                if compressed:
                    with gzip.GzipFile(fileobj=stream) as raw:
                        digest = hashlib.file_digest(raw, 'sha256').hexdigest()
                else:
                    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        except (OSError, zlib.error, EOFError):
            digest = ''
        date = str(meta.get('downloaded') or datetime.fromtimestamp(modified, timezone.utc).isoformat())
        values = [
            '',
            meta.get('trick') or path.stem,
            meta.get('player') or '',
            core.suggested_map(path),
            *core.run_details(meta),
            date[:19].replace('T', ' '),
            '',
        ]
        found.append((path, digest, [str(v) if v is not None else '—' for v in values]))
    counts = Counter(d for _, d, _ in found)
    for _, digest, values in found:
        values[-1] = (f'{counts[digest]} copies' if counts[digest] > 1 else '') if digest else 'Unreadable'
    return found


class LibraryRows(QAbstractTableModel):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.rows = []
        self.sort_by = (10, Qt.SortOrder.DescendingOrder)

    def rowCount(self, parent=QModelIndex()):
        return len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=ROLE.DisplayRole):
        if role == ROLE.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section]

    def data(self, index, role=ROLE.DisplayRole):
        if not index.isValid():
            return
        path, digest, values = self.rows[index.row()]
        if role == ROLE.DisplayRole:
            return values[index.column()]
        if role == ROLE.ToolTipRole:
            return values[index.column()] + '\n' + str(path)
        if role == ROLE.ForegroundRole and (index.column() == 0 or index.column() == 11):
            return QColor('#ffc078')

    def sort(self, column, order):
        self.sort_by = column, order
        if column < 0:
            return

        def key(item):
            val = item[2][column].casefold()
            if column in (5, 6, 7, 8, 9, 11):
                try:
                    return float(val.split()[0])
                except (ValueError, IndexError):
                    return -1
            return val

        self.beginResetModel()
        self.rows.sort(key=key, reverse=order == Qt.SortOrder.DescendingOrder)
        self.endResetModel()

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()
        self.sort(*self.sort_by)


class LibraryTable(QTableView):
    def rowCount(self):
        return self.model().rowCount()


class Downloads(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.indexing = self.refreshing = None
        self.path = window.workspace.data_dir / 'favorites.json'
        self.favorites = set()
        if self.path.exists():
            try:
                self.favorites = set(json.loads(self.path.read_text(encoding='utf-8')))
            except (OSError, ValueError, TypeError):
                pass
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        self.search = QLineEdit()
        self.search.setAccessibleName('Search downloaded runs')
        self.search.setPlaceholderText('Search trick, player, map, rank or run')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.starred = QCheckBox('Favorites')
        self.starred.toggled.connect(self.filter)
        self.copies = QCheckBox('Duplicates')
        self.copies.toggled.connect(self.filter)
        root.addLayout(
            row(
                self.search,
                self.starred,
                self.copies,
                button('Rescan files', self.refresh),
                button('Browse TrickSurf', window.browse, True),
            )
        )
        self.table = LibraryTable()
        self.model = LibraryRows(self)
        self.table.setModel(self.model)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(10, Qt.SortOrder.DescendingOrder)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(
            'QHeaderView::section{padding:4px;font-size:12px;} QTableView{font-size:13px;}'
        )
        for i, w in enumerate((37, 130, 107, 165, 105, 74, 90, 106, 60, 55, 165, 94)):
            self.table.setColumnWidth(i, w)
        self.table.doubleClicked.connect(lambda index: self.add() if index.column() != 0 else None)
        self.table.clicked.connect(
            lambda index: self.favorite([index.row()]) if index.column() == 0 else None
        )
        self.table.selectionModel().selectionChanged.connect(self.summary)
        self.model.modelReset.connect(self.filter)
        self.empty = label('', 'muted')
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.table, 1)
        root.addWidget(self.empty, 1)
        self.count = label('', 'muted')
        self.count.setWordWrap(True)
        self.insert = button('Add to editor', self.add, True)
        self.toggle_favorite = button('Toggle favorite', lambda: self.favorite(self.selection()))
        self.open_folder = button('Open folder', self.folder)
        self.online = button(
            'Refresh selected',
            self.refresh_selected,
            hint='Check current leaderboard metadata for selected runs. Cached files are kept.',
        )
        root.addLayout(
            row(
                self.count,
                None,
                self.online,
                self.toggle_favorite,
                self.open_folder,
                self.insert,
            )
        )
        self.filter()

    def folder(self):
        if core.DOWNLOADS.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(core.DOWNLOADS)))
        else:
            self.window.message('Download a replay first to create the library.')

    def refresh(self):
        if self.indexing:
            self.indexing.set()
        self.indexing = cancel = Event()
        root = core.DOWNLOADS
        self.count.setText('Scanning local recordings…')

        def loaded(rows):
            if cancel.is_set():
                return
            self.indexing = None
            for path, _, values in rows:
                values[0] = '★' if str(path) in self.favorites else '☆'
            self.model.replace(rows)

        def failed(msg):
            if not cancel.is_set():
                self.indexing = None
                self.window.fail(msg)

        Worker(self, lambda _: catalog(root, cancel), loaded, lambda _: None, failed).start()

    def refresh_selected(self):
        if self.refreshing:
            self.refreshing.set()
            self.online.setEnabled(False)
            return
        paths = [self.model.rows[i][0] for i in self.selection()]
        if not paths:
            return
        self.refreshing = cancel = Event()
        self.online.setText('Stop refresh')

        def done(count=0, error=None):
            self.refreshing = None
            self.online.setText('Refresh selected')
            if self.window.closing:
                return
            if error:
                self.window.fail(error)
            elif cancel.is_set():
                self.window.message('Stopped refreshing. Completed changes were kept.')
            else:
                self.window.message(f'Refreshed {len(paths)} selected runs. {count} metadata updates.')
            self.refresh()

        Worker(
            self,
            lambda report: self.window.library.refresh_saved(paths, report, cancel.is_set),
            done,
            self.window.message,
            lambda error: done(error=error),
        ).start()

    def favorite(self, indices):
        if not indices:
            return
        favorites = self.favorites.copy()
        for i in indices:
            path = str(self.model.rows[i][0])
            if path in favorites:
                favorites.remove(path)
            else:
                favorites.add(path)
        try:
            save_json(self.path, sorted(favorites))
        except OSError as exc:
            self.window.fail(exc)
            return
        self.favorites = favorites
        for i in indices:
            path, _, values = self.model.rows[i]
            values[0] = '★' if str(path) in favorites else '☆'
            self.model.dataChanged.emit(self.model.index(i, 0), self.model.index(i, 0))
        self.filter()

    def filter(self, *_):
        query = self.search.text().casefold().split()
        selection = self.table.selectionModel()
        self.matches = 0
        for i, (_, _, values) in enumerate(self.model.rows):
            text = ' '.join(values).casefold()
            hidden = (
                (self.starred.isChecked() and values[0] != '★')
                or (self.copies.isChecked() and not values[-1].endswith('copies'))
                or not all(word in text for word in query)
            )
            if self.table.isRowHidden(i) != hidden:
                self.table.setRowHidden(i, hidden)
            if not hidden:
                self.matches += 1
            elif selection.isRowSelected(i, QModelIndex()):
                flags = QItemSelectionModel.SelectionFlag
                selection.select(self.model.index(i, 0), flags.Deselect | flags.Rows)
        self.empty.setText(
            'No matching runs. Clear the search or change the filters.' if self.model.rows
            else 'No downloaded runs yet. Browse TrickSurf to find a recording.'
        )
        self.empty.setVisible(not self.matches)
        self.table.setVisible(bool(self.matches))
        self.open_folder.setEnabled(core.DOWNLOADS.is_dir())
        self.summary()

    def selection(self):
        return sorted(
            i.row() for i in self.table.selectionModel().selectedRows() if not self.table.isRowHidden(i.row())
        )

    def summary(self, *_):
        count = len(self.selection())
        total = len(self.model.rows)
        found = f'{self.matches} of {total} shown' if self.matches != total else f'{total} downloaded'
        self.count.setText(f'{found}   ·   {count} selected')
        self.toggle_favorite.setEnabled(count > 0)
        self.insert.setEnabled(count > 0)
        if not self.refreshing:
            self.online.setEnabled(count > 0)

    def add(self):
        clips = [core.Clip(self.model.rows[i][2][3], self.model.rows[i][0]) for i in self.selection()]
        if clips:
            self.window.workspace.append_clips(clips)
