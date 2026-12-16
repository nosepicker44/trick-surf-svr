"""Replay viewport, source-tick timeline and TrickSurf leaderboard browser."""
import math
from bisect import bisect_left, bisect_right
import traceback
from threading import Event

from tricksurf import core
from tricksurf.themes import DEFAULT_THEME, THEMES

from PySide6.QtCore import Qt, QThread, Signal, QRectF, QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QComboBox, QDialog, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                               QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

KEYS = [('+left', 128), ('W', 8), ('+right', 256), ('A', 512), ('S', 16), ('D', 1024),
        ('Walk', 1 << 18), ('Duck', 4), ('Jump', 2)]
CENTER = Qt.AlignmentFlag.AlignCenter


def resize_for_screen(widget, width, height):
    """Leave space for the window frame in the current display's logical work area."""
    screen = (widget.parentWidget() or widget).screen()
    area = screen.availableGeometry()
    widget.resize(min(width, max(1, area.width() - 24)), min(height, max(1, area.height() - 48)))


def button(title, slot, primary=False, hint=''):
    b = QPushButton(title)
    b.setAutoDefault(False)
    b.clicked.connect(slot)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setToolTip(hint)
    if primary:
        b.setObjectName('primary')
    return b


def label(text='', kind=''):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(kind)
    return w


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(7)
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


class ThemePicker(QWidget):
    """Exclusive HUD swatches. Filling a form never activates a clip override."""

    activated = Signal(str)

    def __init__(self):
        super().__init__()
        hints = {
            'glacier': 'Ice blue accents, floating credits and a glass keypad',
            'mono': 'White accents, light type and transparent keys',
            'ember': 'Amber accents, rounded panels and compact credits',
            'classic': 'Mint accents, dark tiles and larger keys',
        }
        self.group = QButtonGroup(self)
        self.buttons = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        for name, color in THEMES.items():
            b = button(name.title(), lambda checked, key=name: self.activated.emit(key), hint=hints[name])
            b.setObjectName('theme')
            b.setCheckable(True)
            b.setStyleSheet(
                f'QPushButton#theme {{color:{color}; border-bottom:3px solid {color};}}'
                f'QPushButton#theme:checked {{background:{color}; color:#0c2333; border-color:{color};}}'
                'QPushButton#theme:focus {border:2px solid #6087aa;}'
            )
            self.group.addButton(b)
            self.buttons[name] = b
            layout.addWidget(b, 1)
        self.setValue(DEFAULT_THEME)

    def setValue(self, name):
        active = self.buttons[name]
        active.setChecked(True)
        self.setFocusProxy(active)

    def currentData(self):
        return next(name for name, b in self.buttons.items() if b.isChecked())

    value = currentData


class Worker(QThread):
    result = Signal(object)
    status = Signal(str)
    failed = Signal(str)

    def __init__(self, parent, task, done, status, fail):
        super().__init__(parent)
        self.task = task
        self.result.connect(done, Qt.ConnectionType.QueuedConnection)
        self.status.connect(status, Qt.ConnectionType.QueuedConnection)
        self.failed.connect(fail, Qt.ConnectionType.QueuedConnection)
        self.finished.connect(self.deleteLater)

    def run(self):
        try:
            answer = self.task(self.status.emit)
        except Exception as error:
            traceback.print_exc()
            self.failed.emit(str(error) or type(error).__name__)
        else:
            self.result.emit(answer)


class Timeline(QWidget):
    origin_x = 62
    seek = Signal(int)
    trim = Signal(str, int)
    marker = Signal(int)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(115)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.recording = None
        self.source = None
        self.tick = 0
        self.markers = {}
        self.snap = False
        self.drag = None
        self.left, self.span = 0.0, 1.0
        self.setToolTip(
            'Wheel zooms around the cursor. Shift + drag or middle drag pans. '
            'Drag the cyan handles to trim. Double-click to add a marker.'
        )

    def set_data(self, rec, data, source=None, markers=None):
        reset = not self.recording or not rec or self.recording.count != rec.count or self.source != source
        self.recording, self.data, self.source = rec, data, source
        self.markers = markers or {}
        self.drag = None
        if rec:
            self.top = max(1.0, max(p[3] for p in data))
            self.keys, self.hull = rec.tracks()
            self.input_changes = {
                i
                for i in range(1, rec.count)
                if self.keys[i] != self.keys[i - 1] or self.hull[i] != self.hull[i - 1]
            }
            self.set_markers(self.markers)
            # The event track changes only when a button or the physical hull changes.
            self.segments = []
            for track, y, color in ((self.keys, 61, '#82b5ee'), (self.hull, 78, '#b9a0f4')):
                edges = [0, *sorted(t for t in self.input_changes if track[t] != track[t - 1]), rec.count]
                self.segments.append((track, y, QColor(color), edges))
        if reset:
            self.fit()
        self.update()

    def set_markers(self, markers):
        r = self.recording
        self.markers = markers
        self.boundaries = sorted(
            {
                r.info['timed_start'],
                r.info['timed_end'],
                r.start,
                r.end,
                0,
                r.count - 1,
                *markers,
                *self.input_changes,
            }
        )
        self.update()

    def show_tick(self, tick):
        self.tick = tick
        if not self.drag and not self.left <= tick <= self.left + self.span:
            self.window_at(tick - self.span * 0.5, self.span)
        self.update()

    @property
    def width_px(self):
        return max(1, self.width() - self.origin_x - 6)

    def window_at(self, start, span):
        if not self.recording:
            return
        limit = max(1, self.recording.count - 1)
        self.span = min(limit, max(1.0, span))
        self.left = max(0.0, min(limit - self.span, start))
        self.update()

    def fit(self):
        if self.recording:
            self.window_at(0, self.recording.count - 1)

    def zoom_cut(self):
        r = self.recording
        if r and r.valid:
            pad = max(2, (r.end - r.start) * 0.08)
            self.window_at(r.start - pad, r.end - r.start + 2 * pad)

    def x(self, tick):
        # Very long sources can otherwise exceed QPainter's integer coordinate range.
        return min(32000, max(-32000, self.origin_x + round((tick - self.left) * self.width_px / self.span)))

    def at(self, x, snap=True):
        tick = round(self.left + (x - self.origin_x) * self.span / self.width_px)
        if self.snap and snap:
            i = bisect_left(self.boundaries, tick)
            closest = min(self.boundaries[max(0, i - 1) : i + 1], key=lambda t: abs(t - tick))
            if abs(self.x(closest) - x) < 8:
                tick = closest
        return max(0, min(tick, self.recording.count - 1))

    def wheelEvent(self, event):
        if not self.recording:
            return
        delta = event.angleDelta()
        if delta.x() or event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.window_at(self.left - (delta.x() or delta.y()) / 120 * self.span * 0.12, self.span)
        else:
            fraction = max(0, min(1, (event.position().x() - self.origin_x) / self.width_px))
            new = max(
                1, min(self.recording.count - 1, self.span * 1.45 ** max(-20, min(20, -delta.y() / 120)))
            )
            self.window_at(self.left + fraction * (self.span - new), new)
        event.accept()

    def paintEvent(self, event):
        r = self.recording
        if not r:
            return
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#101d29'))
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        p.setClipRect(self.origin_x - 6, 0, self.width() - self.origin_x + 6, self.height())
        x = self.x
        start, end = r.start, r.end
        if self.drag in ('start', 'end'):
            if self.drag == 'start':
                start = self.proposed
            else:
                end = self.proposed
        if r.valid:
            p.fillRect(x(start), 28, max(1, x(end) - x(start) + 1), 85, QColor('#214354'))
        widest = p.fontMetrics().horizontalAdvance(f'{r.count}  ·  {r.count / 100:.2f}s')
        target = (widest + 15) * self.span / self.width_px
        base = 10 ** math.floor(math.log10(max(1, target)))
        step = next(k * base for k in (1, 2, 5, 10) if k * base >= target)
        for i in range(math.ceil(self.left / step) * step, math.floor(self.left + self.span) + 1, step):
            pos = x(i)
            p.setPen(QColor('#385061'))
            p.drawLine(pos, 24, pos, 112)
            p.setPen(QColor('#a9c2d3'))
            text = f'{i}  ·  {i / 100:.2f}s'
            if pos + 3 + p.fontMetrics().horizontalAdvance(text) < self.width():
                p.drawText(pos + 3, 11, text)
        # Decimate only the visible range. Zooming in restores each source tick.
        first = max(0, int(self.left))
        last = min(r.count, math.ceil(self.left + self.span) + 1)
        stride = max(1, (last - first) // self.width_px)
        wave = QPainterPath()
        wave.moveTo(x(first), 58)
        for i in range(first, last, stride):
            wave.lineTo(x(i), 58 - 27 * self.data[i][3] / self.top)
        wave.lineTo(x(last - 1), 58)
        p.fillPath(wave, QColor('#9660cde3'))
        # Preserve short events even when several ticks share one pixel.
        for track, y, color, edges in self.segments:
            k = bisect_right(edges, first) - 1
            while k + 1 < len(edges) and edges[k] < last:
                i, j = max(first, edges[k]), min(last, edges[k + 1])
                k += 1
                value = track[i]
                if value:
                    width = max(1, x(j) - x(i) - 1)
                    p.fillRect(x(i), y, width, 13, color)
                    if width > 22 and y == 61:
                        names = ' '.join(n for n, b in KEYS if value & b)
                        p.setPen(QColor('#101721'))
                        p.drawText(QRectF(x(i) + 3, y, width - 3, 13), Qt.AlignmentFlag.AlignLeft, names)
        a, b = r.info['timed_start'], r.info['timed_end']
        p.fillRect(x(a), 100, max(1, x(b) - x(a) + 1), 6, QColor('#8aceb4'))
        for tick in (a, b):
            p.fillRect(x(tick) - 1, 95, 2, 16, QColor('#8aceb4'))
        visible = [t for t in sorted(self.markers) if self.left <= t <= self.left + self.span]
        for i, tick in enumerate(visible):
            pos = x(tick)
            p.fillRect(pos, 15, 1, 95, QColor('#ffc078'))
            p.setPen(QColor('#ffc078'))
            stop = x(visible[i + 1]) if i + 1 < len(visible) else self.width()
            if stop - pos > 13:
                name = p.fontMetrics().elidedText(
                    self.markers[tick], Qt.TextElideMode.ElideRight, stop - pos - 6
                )
                p.drawText(pos + 3, 25, name)
        if r.valid:
            for tick, side in ((start, 1), (end, -1)):
                pos = x(tick)
                p.fillRect(pos - 1, 27, 2, 85, self.palette().windowText().color())
                p.fillRect(pos if side == 1 else pos - 7, 27, 8, 11, self.palette().windowText().color())
        pos = x(self.tick)
        p.fillRect(pos - 1, 15, 2, 98, QColor('white'))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('white'))
        p.drawPolygon(QPolygonF([QPointF(pos - 5, 13), QPointF(pos + 5, 13), QPointF(pos, 21)]))
        p.setClipping(False)
        for y, name in ((43, 'XY speed'), (72, 'Keys'), (89, 'Hull'), (107, 'Timed')):
            p.fillRect(0, y - 11, self.origin_x - 6, 14, QColor('#d3101d29'))
            p.setPen(QColor('#d0e3ef'))
            p.drawText(3, y, name)
        p.end()

    def mousePressEvent(self, event):
        r = self.recording
        if not r:
            return
        x = event.position().x()
        if (
            event.button() == Qt.MouseButton.MiddleButton
            or event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.drag = 'pan'
            self.origin = (x, self.left)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() != Qt.MouseButton.LeftButton or x < self.origin_x - 6:
            return
        if r.valid and event.position().y() >= 27:
            a, b = self.x(r.start), self.x(r.end)
            if min(abs(a - x), abs(b - x)) <= 7:
                self.drag = 'start' if abs(a - x) < abs(b - x) or a == b and x <= a else 'end'
                self.proposed = getattr(r, self.drag)
                self.setCursor(Qt.CursorShape.SizeHorCursor)
                self.seek.emit(self.proposed)
                return
        self.drag = 'seek'
        self.seek.emit(self.at(x))

    def mouseMoveEvent(self, event):
        r = self.recording
        if not r:
            return
        x = event.position().x()
        t = self.at(x)
        if self.drag == 'pan':
            self.window_at(self.origin[1] + (self.origin[0] - x) * self.span / self.width_px, self.span)
        elif self.drag == 'seek':
            self.seek.emit(t)
        elif self.drag in ('start', 'end'):
            self.proposed = min(r.end, t) if self.drag == 'start' else max(r.start, t)
            self.seek.emit(self.proposed)
            self.update()
        else:
            near = min(abs(self.x(r.start) - x), abs(self.x(r.end) - x)) <= 7 and event.position().y() >= 27
            self.setCursor(Qt.CursorShape.SizeHorCursor if near else Qt.CursorShape.CrossCursor)
            names = ' '.join(n for n, b in KEYS if self.keys[t] & b)
            self.setToolTip(
                f'{t}  ·  {t / 100:.2f}s  ·  XY speed {self.data[t][3]:.0f} u/s  ·  {names or "No keys"}'
                + ('  ·  Crouched hull' if self.hull[t] else '')
                + (f'  ·  {self.markers[t]}' if t in self.markers else '')
                + '\nWheel zooms. Shift + drag pans. Double-click to mark.'
            )

    def mouseReleaseEvent(self, event):
        handle, self.drag = self.drag, None
        self.setCursor(Qt.CursorShape.CrossCursor)
        if handle in ('start', 'end') and self.recording and self.proposed != getattr(self.recording, handle):
            self.trim.emit(handle, self.proposed)

    def mouseDoubleClickEvent(self, event):
        if (
            self.recording
            and event.position().x() >= self.origin_x - 6
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.drag = None
            self.marker.emit(self.at(event.position().x()))


class Viewport(QWidget):
    clicked = Signal()

    def __init__(self, profile):
        super().__init__()
        self.profile = profile
        self.scene = self.pose = self.rec = self.picture = None
        self.encoded = False
        self.overhead = False
        self.offline = None
        self.fade = 0
        self.setMinimumSize(300, 105)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, _):
        self.clicked.emit()

    def set_data(self, rec, graph):
        self.rec = rec
        self.pose = None
        if rec:
            self.route = QPainterPath()
            for i, (x, y, z, _) in enumerate(graph):
                if not i or math.dist((x, y, z), graph[i-1][:3]) > 70:
                    self.route.moveTo(x, -y)
                else:
                    self.route.lineTo(x, -y)
            self.bounds = self.route.boundingRect()
        self.update()

    def map_image(self, width, height):
        fov = self.rec.fov_at(getattr(self, 'tick', 0))
        if self.offline:
            image = self.offline.frame(self.pose, fov, width, height)
            if image is not None:
                return image
        frame = self.scene.draw(self.pose, fov, width, height)
        return QImage(frame, width, height, QImage.Format.Format_RGB32)

    def draw_path(self, p, w, h):
        box = self.bounds
        scale = min(w*.78/max(1,box.width()), h*.7/max(1,box.height()))
        p.save()
        p.setPen(QPen(QColor('#1b3544'), 1))
        for x in range(0,w,32):
            p.drawLine(x, 0, x, h)
        for y in range(0,h,32):
            p.drawLine(0, y, w, y)
        p.translate(w*.5, h*.5)
        p.scale(scale, scale)
        p.translate(-box.center())
        p.setPen(QPen(QColor('#6c9db6'), 2.5/scale))
        p.drawPath(self.route)
        p.translate(self.pose.eye[0], -self.pose.eye[1])
        p.rotate(-self.pose.yaw)
        p.scale(1/scale, 1/scale)
        p.setPen(QPen(QColor('#0a1a22'), 2))
        p.setBrush(self.palette().windowText().color())
        p.drawPolygon(QPolygonF([QPointF(14,0), QPointF(-9,9), QPointF(-5,0), QPointF(-9,-9)]))
        p.restore()

    def hud(self, p, w, h):
        from tricksurf.ui.creative import paint_hud

        paint_hud(p, w, h, self.rec.info, self.profile, self.pose)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#080f16'))
        if not self.rec or not self.pose:
            p.setPen(QColor('#b0c1d1'))
            p.drawText(self.rect(), CENTER, 'Open a replay or browse TrickSurf to begin')
            p.end()
            return
        w = min(self.width(), self.height()*16//9)
        h = w*9//16
        p.translate((self.width()-w)//2, (self.height()-h)//2)
        p.setClipRect(0, 0, w, h)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The offline choice is retained while reviewing, including Route.
        # A decoded frame or a live readback always owns the whole picture.
        if self.picture:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(0,0,w,h),self.picture)
        elif self.encoded:
            p.setPen(self.palette().windowText().color())
            p.drawText(QRectF(0,0,w,h),CENTER,'Decoding movie…')
        elif self.scene and not self.overhead:
            sw = min(1280, round(w * self.devicePixelRatioF()))
            sh = sw*9//16
            image = self.map_image(sw, sh)
            p.drawImage(QRectF(0,0,w,h), image)
        else:
            self.draw_path(p, w, h)
        # The live SVR readback and encoded review already contain their HUD
        # and fades. Only the offline view needs the Qt overlay.
        if self.picture or self.encoded:
            p.end()
            return
        self.hud(p, w, h)
        if self.fade:
            p.fillRect(0,0,w,h, QColor(0,0,0,round(self.fade*255)))
        p.end()


class Browser(QDialog):
    def __init__(self, parent, library):
        super().__init__(parent)
        self.library = library
        self.clips = []
        self.busy = False
        self.setWindowTitle('Browse TrickSurf  ·  CS:S')
        resize_for_screen(self, 920, 580)
        root = QVBoxLayout(self)
        root.setContentsMargins(20,18,20,18)
        root.setSpacing(12)
        root.addWidget(label('TrickSurf   /   CS:S leaderboards', 'heading'))
        self.controls = QWidget()
        root.addWidget(self.controls, 1)
        layout = QVBoxLayout(self.controls)
        layout.setContentsMargins(0,0,0,0)
        self.link = QLineEdit()
        self.link.setAccessibleName('TrickSurf link')
        self.link.setPlaceholderText('Paste a trick.surf/maps/…/tricks/… link or browse by map below')
        self.link.returnPressed.connect(self.from_link)
        layout.addLayout(row(self.link, button('Find replays', self.from_link)))
        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        left, right = QVBoxLayout(), QVBoxLayout()
        columns.addLayout(left, 2)
        columns.addLayout(right, 4)
        self.maps = QComboBox()
        self.maps.setAccessibleName('TrickSurf map')
        self.maps.activated.connect(self.load_tricks)
        left.addWidget(self.maps)
        self.search = QLineEdit()
        self.search.setAccessibleName('Filter tricks by name')
        self.search.setPlaceholderText('Filter tricks by name…')
        self.search.textChanged.connect(self.filter)
        left.addWidget(self.search)
        self.tricks = QListWidget()
        self.tricks.itemClicked.connect(self.choose)
        self.tricks.itemActivated.connect(self.choose)
        left.addWidget(self.tricks)
        self.title = label('Choose a trick', 'heading')
        self.title.setWordWrap(True)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.refresh_board = button(
            'Refresh runs',
            self.refresh_records,
            hint='Request a fresh leaderboard. The API cooldown still applies.',
        )
        self.refresh_board.setEnabled(False)
        heading = row(self.title, self.refresh_board)
        heading.setStretch(0, 1)
        right.addLayout(heading)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(['Player', 'Run', 'Rank', 'Time (s)', 'Entry speed', 'Style', 'Rep'])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(0, 150)
        self.table.doubleClicked.connect(self.download)
        right.addWidget(self.table,1)
        right.addWidget(label('Ctrl / Shift to select multiple runs. Identical time and speed files appear once.', 'muted'))
        self.add = button('Download && preview', self.download, True)
        self.add.setEnabled(False)
        self.table.itemSelectionChanged.connect(lambda: self.add.setEnabled(bool(self.selected())))
        right.addLayout(row(button('Select all', self.table.selectAll), None, self.add))
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        self.cancel = Event()
        self.exit_btn = button('Close', self.reject)
        self.traffic = label('', 'muted')
        self.traffic.setToolTip('Since the editor opened. Verified replay files are reused from Downloads.')
        root.addLayout(row(self.message, None, self.traffic, self.exit_btn))
        self.run('Loading TrickSurf maps…', lambda report: library.fetch_maps(), self.got_maps)

    def reject(self):
        if not self.busy:
            super().reject()
        elif self.exit_btn.isEnabled():
            self.cancel.set()
            self.message.setText('Stopping after the current file…')
            self.exit_btn.setEnabled(False)

    def run(self, title, task, done):
        if self.busy:
            return
        self.busy = True
        self.exit_btn.setEnabled(False)
        self.controls.setEnabled(False)
        self.message.setText(title)

        def complete(value=None, error=''):
            self.busy = False
            self.exit_btn.setEnabled(True)
            self.exit_btn.setText('Close')
            self.controls.setEnabled(True)
            self.message.setText(error)
            api = self.library.api
            if hasattr(api, 'requests'):
                self.traffic.setText(f'{api.requests} API requests   ·   {api.hits} cached lookups')
            if not error:
                done(value)
        Worker(self, task, complete, self.message.setText, lambda error: complete(error=error)).start()

    def got_maps(self, names):
        self.maps.addItems(names)
        self.maps.setCurrentText('tsurf_concretejungle')
        if names:
            self.load_tricks()

    def load_tricks(self):
        name = self.maps.currentText()
        self.title.setText('Choose a trick')
        self.table.setRowCount(0)
        self.refresh_board.setEnabled(False)
        self.items = []
        self.tricks.clear()
        self.search.clear()
        self.run('Loading tricks…', lambda report: self.library.tricks(name), self.got_tricks)

    def got_tricks(self, items):
        self.items = items
        self.filter(self.search.text())
        self.message.setText(f'{len(items):,} tricks   ·   Choose a trick for available replays.')

    def filter(self, query):
        self.tricks.clear()
        self.filtered = [v for v in getattr(self, 'items', []) if query.casefold() in v[0].casefold()]
        self.tricks.addItems([f'T{tier}    {name}' for name, _, tier in self.filtered])

    def choose(self, item):
        name = self.maps.currentText()
        trick_id = self.filtered[self.tricks.row(item)][1]
        self.table.setRowCount(0)
        self.run('Reading leaderboard…', lambda report: self.library.records(name, trick_id), self.got_records)

    def from_link(self):
        link = self.link.text().strip()
        self.table.setRowCount(0)
        self.run('Looking up trick…', lambda report: self.library.resolve(link), self.got_records)

    def refresh_records(self):
        name, trick_id = self.name, int(self.trick['id'])
        self.run(
            'Refreshing leaderboard…',
            lambda _: self.library.records(name, trick_id, refresh=True),
            self.got_records,
        )

    def got_records(self, result):
        self.refresh_board.setEnabled(True)
        self.name, self.trick, self.records = result
        self.title.setText(f"{self.trick['name']}   ·   {self.name}")
        self.title.setToolTip(self.title.text())
        self.table.setRowCount(len(self.records))
        for i, (record, _, token) in enumerate(self.records):
            who = (record.get('player') or {}).get('name') or record['player_id']
            values = [who, *core.run_details(core.downloads.leaderboard_fields(record, token))]
            for j, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(f'{value}\n{token}')
                self.table.setItem(i, j, cell)
        if self.records:
            self.table.selectRow(0)
        self.message.setText(f'{len(self.records)} distinct recordings   ·   Downloads are saved in tricksurf-downloads.')

    def selected(self):
        return [self.records[i.row()] for i in sorted(self.table.selectionModel().selectedRows(), key=lambda i:i.row())]

    def download(self):
        items = self.selected()
        if items:
            self.cancel.clear()
            self.run('Downloading…', lambda report: self.library.download(
                self.name, self.trick, items, report, cancelled=self.cancel.is_set), self.got_files)
            self.exit_btn.setText('Stop download')
            self.exit_btn.setEnabled(True)

    def got_files(self, result):
        self.clips, errors = result
        if errors:
            QMessageBox.warning(self, 'Some replays were unavailable', '\n'.join(errors[:6]))
        if self.clips:
            self.accept()
