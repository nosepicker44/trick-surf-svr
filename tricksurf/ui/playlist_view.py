"""Playlist table, thumbnail loading and selection controls."""

from collections import OrderedDict

from PySide6.QtCore import (
    QAbstractTableModel,
    QItemSelectionModel,
    QMimeData,
    QModelIndex,
    QPointF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QColor,
    QDrag,
    QIcon,
    QImage,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableView,
)

from tricksurf import core
from tricksurf.themes import THEMES
from tricksurf.scene import load_scene
from tricksurf.ui.widgets import Worker

R = Qt.ItemDataRole
FLAG = Qt.ItemFlag
COLUMNS = ('On', 'Shot', 'Trick / Surfer', 'Map', 'In – Out', 'Speed', 'Duration', 'Theme', 'Status')
MIME = 'application/x-svr-playlist-rows'


def duration(seconds):
    minutes, seconds = divmod(round(seconds * 1000), 60000)
    return f'{minutes}:{seconds / 1000:06.3f}'


def route_icon(points):
    image = QPixmap(100, 52)
    image.fill(QColor('#0d151f'))
    image.setDevicePixelRatio(2)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    xs, ys = zip(*points)
    sx, sy = min(xs), min(ys)
    width, height = max(xs) - sx, max(ys) - sy
    scale = min(42 / max(1, width), 18 / max(1, height))
    line = QPolygonF(
        [QPointF(25 + (x - sx - width / 2) * scale, 13 - (y - sy - height / 2) * scale) for x, y in points]
    )
    p.setPen(QPen(QColor('#83ddf9'), 1.35))
    p.drawPolyline(line)
    p.setPen(Qt.PenStyle.NoPen)
    for i, color in ((0, '#9beaba'), (len(points) - 1, '#ffc078')):
        p.setBrush(QColor(color))
        p.drawEllipse(line[i], 2, 2)
    p.end()
    return QIcon(image)


class PlaylistSummary(QLabel):
    """Fit one or two lines as the inspector and window change size."""

    def __init__(self):
        super().__init__('Checking…')
        self.setObjectName('muted')
        self.counts = None
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def checking(self):
        self.counts = None
        self.setText('Checking…')
        self.setToolTip('')

    def update_counts(self, frames, fps, changes, errors):
        self.counts = frames, fps, changes, errors
        self.arrange()

    def arrange(self):
        if not self.counts:
            return
        frames, fps, changes, errors = self.counts
        length = duration(frames / fps)
        primary = f'{length} · {frames:,} frames'
        other = f'{changes} map change' + ('s' if changes != 1 else '')
        if errors:
            other += f' · {errors} issue' + ('s' if errors != 1 else '')
        full = primary + ' · ' + other
        self.setToolTip(full)
        fits = lambda text: self.fontMetrics().horizontalAdvance(text) <= self.width()
        if fits(full):
            self.setText(full)
        else:
            if not fits(primary):
                primary = f'{length} · {frames:,} fr'
            if not fits(other):
                other = f'{changes} changes · {errors} issues'
            if not fits(primary) or not fits(other):
                primary = length
                other = f'{errors} issues' if errors else f'{frames:,} fr'
            self.setText(primary + '\n' + other)


class PlaylistModel(QAbstractTableModel):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.clips = []
        self.records = []
        self.frames = []
        self.icons = {}
        self.shots = OrderedDict()
        self.pending = set()
        self.in_flight = False
        self.load_timer = QTimer(self)
        self.load_timer.setSingleShot(True)
        self.load_timer.timeout.connect(self.load_shots)

    def load_shots(self):
        if self.in_flight or not self.pending or self.window.closing:
            return
        if self.window.playlist.loading:
            self.load_timer.start(150)
            return
        self.in_flight = True
        requested, self.pending = self.pending, set()

        def render(_):
            # Only project the visible rows. Missing BSPs retain route icons.
            result = {}
            for key in sorted(requested):
                if self.window.closing:
                    break
                stem, pose, fov = key
                try:
                    scene = load_scene(stem)
                    result[key] = scene.draw(core.Pose.from_buffer_copy(pose), fov, 96, 54)
                except (OSError, ValueError):
                    result[key] = None
            return result

        def ready(result):
            self.in_flight = False
            for key, buffer in result.items():
                icon = None
                if buffer:
                    pix = QPixmap.fromImage(QImage(buffer, 96, 54, QImage.Format.Format_RGB32))
                    pix.setDevicePixelRatio(2)
                    icon = QIcon(pix)
                self.shots[key] = icon
                self.pending.discard(key)
            while len(self.shots) > 512:
                self.shots.popitem(last=False)
            if not self.window.closing:
                self.window.queue.viewport().update()
                if self.pending:
                    self.load_timer.start(80)

        Worker(self.window, render, ready, lambda _: None, lambda _: ready(dict.fromkeys(requested))).start()

    def reset_rows(self):
        self.beginResetModel()
        self.clips = list(self.window.playlist.clips)
        self.records = []
        self.frames = []
        self.icons.clear()
        self.pending.clear()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.clips)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=R.DisplayRole):
        if role == R.DisplayRole:
            return COLUMNS[section] if orientation == Qt.Orientation.Horizontal else str(section + 1)

    def flags(self, index):
        if not index.isValid():
            return FLAG.ItemIsDropEnabled
        flags = FLAG.ItemIsEnabled | FLAG.ItemIsSelectable | FLAG.ItemIsDragEnabled
        if index.column() == 0:
            flags |= FLAG.ItemIsUserCheckable
        return flags

    def setData(self, index, value, role=R.EditRole):
        if index.isValid() and role == R.CheckStateRole:
            self.window.playlist.enable_rows(Qt.CheckState(value) == Qt.CheckState.Checked, [index.row()])
            return True
        return False

    def values(self, i):
        c = self.clips[i]
        r = self.records[i] if i < len(self.records) else None
        info = r.info if r else {}
        title = info.get('title') or c.options.get('title') or c.file.stem
        player = info.get('player') or c.options.get('player')
        speed = f'{info["speed"]:g}×' if info else c.options.get('speed', '')
        if info.get('speed_keys'):
            speed = 'Variable'
        timing = (
            f'{info["start"]} – {info["end"]}'
            if info
            else ' – '.join(c.options.get(k, '?') for k in ('start', 'end'))
        )
        # A resolved empty theme means the clip explicitly inherits the movie default.
        theme = info.get('hud_theme', c.options.get('hud_theme'))
        if not theme or theme == 'auto':
            theme = self.window.workspace.options['theme']
        status = 'Disabled' if not c.enabled else 'Checking…' if not r else r.problem or 'Ready'
        length = (
            duration(self.frames[i] / self.window.workspace.options['fps']) if r and c.enabled and r.timing else '—'
        )
        return (
            '',
            '',
            title + (' / ' + player if player else ''),
            c.map,
            timing,
            speed,
            length,
            theme.title(),
            status,
        )

    def data(self, index, role=R.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.clips):
            return
        i, k = index.row(), index.column()
        c = self.clips[i]
        r = self.records[i] if i < len(self.records) else None
        if role == R.DisplayRole:
            return self.values(i)[k]
        if role == R.CheckStateRole and k == 0:
            return Qt.CheckState.Checked if c.enabled else Qt.CheckState.Unchecked
        if role == R.DecorationRole and k == 1 and r and r.thumbnail:
            key = (c.map, *r.camera)
            if c.map and r.camera and key not in self.shots:
                self.pending.add(key)
                if not self.load_timer.isActive() and not self.in_flight:
                    self.load_timer.start(85)
            if self.shots.get(key):
                self.shots.move_to_end(key)
                return self.shots[key]
            if r.thumbnail not in self.icons:
                self.icons[r.thumbnail] = route_icon(r.thumbnail)
            return self.icons[r.thumbnail]
        if role == R.ForegroundRole:
            if not c.enabled:
                return QColor('#8194a5')
            if k == 7:
                theme = self.values(i)[7].lower()
                if theme in THEMES:
                    return QColor(THEMES[theme])
            if k == 8 and r:
                return QColor('#ffac96' if r.problem else '#9ae1c2')
        if role == R.ToolTipRole:
            frames = f'{self.frames[i]:,} frames' if r else ''
            return '\n'.join(filter(None, (self.values(i)[k], str(c.file), frames, r.problem if r else '')))


class PlaylistView(QTableView):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setModel(PlaylistModel(window))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setIconSize(QSize(50, 26))
        self.verticalHeader().setDefaultSectionSize(29)
        self.horizontalHeader().setFixedHeight(29)
        self.setStyleSheet(
            'QHeaderView::section{padding:2px;font-size:12px;} QTableView{font-size:13px;} QTableView::item{padding:1px 2px;}'
        )
        self.horizontalHeader().setMinimumSectionSize(26)
        for i, w in enumerate((38, 59, 170, 123, 91, 76, 100, 72, 99)):
            self.setColumnWidth(i, w)
        self.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.setShowGrid(False)
        self.setMinimumHeight(88)
        self.setAlternatingRowColors(True)
        self.selectionModel().currentRowChanged.connect(self.current_changed)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.viewport().width() < 810
        self.setColumnHidden(1, self.viewport().width() < 650)
        if getattr(self, 'compact', None) != compact:
            self.compact = compact
            sizes = (
                (30, 54, 120, 74, 94, 54, 81, 59, 68) if compact else (38, 59, 170, 117, 99, 71, 97, 72, 96)
            )
            for i, w in enumerate(sizes):
                if i != 2:
                    self.setColumnWidth(i, w)

    def current_changed(self, current, _):
        if current.isValid() and not self.signalsBlocked():
            self.window.playlist.select(current.row())

    def setCurrentRow(self, i):
        if 0 <= i < self.model().rowCount():
            index = self.model().index(i, 2)
            flags = QItemSelectionModel.SelectionFlag
            self.selectionModel().setCurrentIndex(index, flags.ClearAndSelect | flags.Rows)
            self.scrollTo(index)

    def startDrag(self, actions):
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME, b'rows')
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)

    def dragEnterEvent(self, event):
        if event.source() is self and event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.source() is self:
            event.acceptProposedAction()
            y = event.position().y()
            bar = self.verticalScrollBar()
            if y < 18:
                bar.setValue(bar.value() - 1)
            elif y > self.viewport().height() - 18:
                bar.setValue(bar.value() + 1)
            self.drop_y = self.drop_at(event)[1]
            self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if getattr(self, 'drop_y', None) is not None:
            p = QPainter(self.viewport())
            p.fillRect(0, self.drop_y - 1, self.viewport().width(), 2, QColor(THEMES[self.window.workspace.options['theme']]))
            p.end()

    def dragLeaveEvent(self, event):
        self.drop_y = None
        self.viewport().update()

    def drop_at(self, event):
        i = self.rowAt(int(event.position().y()))
        if i < 0:
            n = self.model().rowCount()
            return n, self.rowViewportPosition(n - 1) + self.rowHeight(n - 1)
        y, h = self.rowViewportPosition(i), self.rowHeight(i)
        return (i, y) if event.position().y() < y + h / 2 else (i + 1, y + h)

    def dropEvent(self, event):
        self.dragLeaveEvent(event)
        if event.source() is self and event.mimeData().hasFormat(MIME):
            self.window.playlist.move_to(self.drop_at(event)[0])
            event.acceptProposedAction()
