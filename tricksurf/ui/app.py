"""Native desktop TrickSurf editor. Run Edit-Replays.exe from the Windows release."""
from pathlib import Path
import sys

from PySide6.QtCore import Qt, QTimer, QUrl, QEvent
from PySide6.QtGui import QColor, QDesktopServices, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QCompleter,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QSplitter,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
    QTabWidget,
    QSizePolicy,
)

from tricksurf.core import CATALOG, Library
from tricksurf.themes import DEFAULT_THEME, THEMES
from tricksurf.ui.creative import design, keyframes
from tricksurf.ui.offline import OfflinePreview
from tricksurf.ui.pages import navigation, open_guide
from tricksurf.ui.playlist import PlaylistController
from tricksurf.ui.production import ProductionController
from tricksurf.ui.session import SessionController
from tricksurf.ui.widgets import Browser, ThemePicker, Timeline, Viewport, Worker, button, label, row
from tricksurf.ui.workspace import WorkspaceController

_STYLE_TEMPLATE = Path(__file__).with_name("style.qss").read_text(encoding="utf-8")


def editor_style(theme):
    """Tint desktop controls independently of per-clip HUD overrides."""
    accent = THEMES[theme]
    rgb = QColor(accent).getRgb()[:3]

    def blend(background, amount):
        channels = zip(rgb, QColor(background).getRgb()[:3])
        return QColor(*(round(a * amount + b * (1 - amount)) for a, b in channels)).name()

    return (
        _STYLE_TEMPLATE.replace('@accent@', accent)
        .replace('@hover@', blend('#ffffff', 0.65))
        .replace('@tint@', blend('#0b1119', 0.19))
        .replace('@selection@', blend('#0b1119', 0.28))
    )


STYLE = editor_style(DEFAULT_THEME)
RANGES = {'start':'First tick', 'end':'Last tick', 'speed':'Speed  ×', 'fov':'Field of view  °',
          'smooth':'Look smoothing  %', 'range':'Default range', 'hold_in_ms':'Hold first  ·  ms',
          'hold_out_ms':'Hold last  ·  ms', 'fade_in_ms':'Fade in  ·  ms', 'fade_out_ms':'Fade out  ·  ms'}
CREDITS = {'hud_theme':'Theme', 'accent':'Accent', 'title':'Trick title', 'player':'Surfer',
           'title_enabled':'Show credit', 'velo_enabled':'Show speed', 'input_enabled':'Show keys'}
TOGGLE = {'1':'Show', '0':'Hide'}
CHOICES = {'range':{'timed':'Timed','full':'Full'}, 'hud_theme':{t:t.title() for t in THEMES},
           'title_enabled':TOGGLE, 'velo_enabled':TOGGLE, 'input_enabled':TOGGLE}


class Editor(QWidget):
    """Compose the four per-window controllers and route desktop events."""

    design = design
    keyframes = keyframes

    def __init__(self, startup_file=None):
        super().__init__()
        self.setWindowTitle('SVR  /  TrickSurf replay editor')
        self.resize(1390, 900)
        self.fields = {}
        self.choice_keys = CHOICES.keys()
        self.closing = False
        self.viewer = None
        self.library = Library()
        self.workspace_page = QWidget()
        QApplication.instance().installEventFilter(self)
        self.workspace = WorkspaceController(self)
        self.playlist = PlaylistController(self)
        self.session = SessionController(self)
        self.production = ProductionController(self)
        self.update_movie_theme()
        self.accent = THEMES[self.workspace.options['theme']]
        self.render_clip = button('Render clip', lambda: self.production.export(False))
        self.render_all = button('Render playlist', lambda: self.production.export(True), True)
        body = QHBoxLayout(self.workspace_page)
        body.setContentsMargins(0,0,0,0)
        body.setSpacing(20)
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setHandleWidth(6)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setOpaqueResize(False)
        body.addWidget(self.splitter, 1)
        preview = QWidget()
        self.splitter.addWidget(preview)
        left = self.preview_box = QVBoxLayout(preview)
        left.setContentsMargins(0, 0, 0, 2)
        left.setSpacing(5)
        self.scene_label = label('', 'muted')
        self.scene_label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.map_mode = QComboBox()
        self.map_mode.addItems(['Textured', 'Sketch', 'Route'])
        self.map_mode.setToolTip('Offline preview mode · Route shows the path from above')
        self.map_mode.currentTextChanged.connect(self.toggle_map)
        self.live_btn = button('Live CS:S',self.session.live,True,'Connect the real game camera to the timeline')
        self.final_btn = button('Final preview',self.session.final_preview,False,'Render the cut and inspect the encoded frames')
        self.fades = QCheckBox('Fades')
        self.fades.setChecked(True)
        self.fades.setToolTip('Show SVR fades in the live view. Uncheck to see through black endpoints while trimming.')
        self.fades.toggled.connect(lambda: self.session.send_pose() if self.session.job and self.session.job.live else None)
        self.fades.hide()
        self.inspector_btn = button('Inspector', lambda checked: self.inspector_panel.setVisible(checked))
        self.inspector_btn.setCheckable(True)
        self.inspector_btn.setChecked(True)
        preview_tools = row(
            self.live_btn,
            self.final_btn,
            self.scene_label,
            self.fades,
            self.map_mode,
            button('Full screen', self.fullscreen, hint='F11 · Esc to exit'),
            self.inspector_btn,
        )
        preview_tools.setStretch(2,1)
        left.addLayout(preview_tools)
        self.view = Viewport(self.workspace.profile)
        self.offline = self.view.offline = OfflinePreview(self)
        self.view.clicked.connect(self.playlist.play)
        left.addWidget(self.view, 5)
        self.position = QSpinBox()
        self.position.setPrefix('Tick  ')
        self.position.valueChanged.connect(self.playlist.seek)
        self.output_position = QSpinBox()
        self.output_position.setPrefix('Frame  ')
        self.output_position.setToolTip('Exact encoded frame, including holds and fades')
        self.output_position.valueChanged.connect(self.session.seek_frame)
        self.output_position.hide()
        self.clock = label('', 'ice')
        self.cut = label('', 'muted')
        self.timeline = Timeline()
        self.timeline.seek.connect(self.playlist.scrub)
        self.timeline.marker.connect(self.workspace.add_marker)
        self.timeline.trim.connect(lambda key, t: self.option(key, t))
        self.snap = QCheckBox('Snap')
        self.snap.setToolTip('Snap to markers, timed endpoints, button and hull changes')
        self.snap.toggled.connect(lambda checked: setattr(self.timeline, 'snap', checked))

        def small(text, slot, hint=''):
            b = button(text, slot, hint=hint)
            b.setObjectName('compact')
            return b

        self.cut.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        ruler = row(
            self.position,
            self.output_position,
            self.clock,
            self.cut,
            self.snap,
            small('Fit', self.timeline.fit, 'Fit recording'),
            small('Zoom to cut', self.timeline.zoom_cut),
            small('+ Mark', self.workspace.add_marker, 'M · Add or edit a named marker'),
            small('Go to', self.workspace.marker_list),
        )
        ruler.setStretch(3, 1)
        left.addLayout(ruler)
        left.addWidget(self.timeline)
        self.play_btn = button('▶  Play', self.playlist.play, True, 'Space · Play or pause the selected cut')
        self.play_btn.setMinimumWidth(94)
        self.loop = QCheckBox('Loop')
        self.loop.setChecked(self.workspace.options["loop"])
        self.preview_speed = QComboBox()
        self.preview_speed.setToolTip('Preview only. Export timing is unchanged.')
        for v in (0.25, 0.5, 1.0, 1.5, 2.0):
            self.preview_speed.addItem(f'{v:g}×', v)
        self.preview_speed.setCurrentIndex(2)
        self.preview_speed.activated.connect(self.playlist.rate_changed)
        left.addLayout(
            row(
                self.play_btn,
                button('−1', lambda: self.playlist.seek(int(self.playlist.tick) - 1), hint='Left arrow'),
                button('+1', lambda: self.playlist.seek(int(self.playlist.tick) + 1), hint='Right arrow'),
                self.preview_speed,
                self.loop,
                None,
                button('Set in   I', lambda: self.mark('start')),
                button('Set out   O', lambda: self.mark('end')),
                button('Timed', lambda: self.range('timed')),
                button('Full', lambda: self.range('full')),
            )
        )
        self.splitter.addWidget(self.playlist.playlist_panel())
        self.splitter.setSizes([475, 270])
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        scroll = self.inspector_panel = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(340)
        panel = QWidget()
        scroll.setWidget(panel)
        body.addWidget(scroll)
        right = QVBoxLayout(panel)
        right.setContentsMargins(0,0,12,0)
        right.setSpacing(10)
        self.clip_title = label('Clip', 'heading')
        right.addLayout(row(self.clip_title, None, button('Clear overrides', self.reset)))
        self.path = label('', 'muted')
        self.path.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        right.addLayout(row(self.path,button('Replace', lambda: self.workspace.add_file(True))))
        self.map = QLineEdit()
        self.map.setPlaceholderText('Map name without .bsp')
        names = sorted({entry['bsp'] for entry in CATALOG.values()})
        suggestions = QCompleter(names, self.map)
        suggestions.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        suggestions.setFilterMode(Qt.MatchFlag.MatchContains)
        self.map.setCompleter(suggestions)
        self.map.textEdited.connect(self.edited)
        suggestions.activated.connect(lambda name: self.choose_map(name))
        right.addLayout(row(label('BSP', 'muted'), self.map))
        self.metadata = label('', 'muted')
        right.addWidget(self.metadata)
        self.inspector = QTabWidget()
        right.addWidget(self.inspector)
        def tab(name):
            widget = QWidget()
            self.inspector.addTab(widget,name)
            layout = QVBoxLayout(widget)
            layout.setContentsMargins(0,14,0,6)
            layout.setSpacing(12)
            return layout
        playback = tab('Playback')
        playback.addLayout(self.grid(RANGES))
        self.curves_btn = button('Camera, speed && freezes…', self.keyframes)
        playback.addWidget(self.curves_btn)
        playback.addStretch()
        appearance = tab('Theme && HUD')
        self.theme_picker = ThemePicker()
        self.themes = self.theme_picker.buttons
        self.theme_picker.activated.connect(lambda theme: self.option('hud_theme', theme))
        appearance.addWidget(self.theme_picker)
        appearance.addLayout(self.grid(CREDITS))
        appearance.addWidget(button('Design HUD && presets…', self.design))
        appearance.addStretch()
        right.addLayout(row(button('Import .ini', self.workspace.load_ini), button('Export overrides…', self.workspace.save_ini)))
        right.addWidget(button('Update file defaults…', self.workspace.update_defaults))
        help_text = label('Blank fields inherit file settings. Enter auto to use the movie default. Both cut ticks are included.', 'muted')
        help_text.setWordWrap(True)
        right.addWidget(help_text)
        right.addStretch()
        self.status = label('Ready', 'muted')
        self.status.setWordWrap(True)
        self.open_movie = button('Open movie', self.show_movie)
        self.open_movie.hide()
        root = navigation(self)
        self.session.session_controls(root)
        root.addLayout(row(self.status, self.open_movie))
        self.workspace.reset_history()
        self.playlist.rebuild(0)
        self.page(0)
        opened = startup_file and self.workspace.load(startup_file)
        if not self.session.setup_done:
            error = self.status.text() if startup_file and not opened else ''
            self.page(6)
            if error:
                self.fail(error)
            elif opened:
                self.message(f'Loaded {Path(startup_file).name}. Choose how to start editing.')

    def grid(self, fields):
        grid = QGridLayout()
        grid.setSpacing(7)
        for i, (key, title) in enumerate(fields.items()):
            y, x = i//2*2, i%2
            grid.addWidget(label(title, 'muted'), y, x)
            if key in CHOICES:
                w = QComboBox()
                for value, name in {'':'Inherit', **CHOICES[key], 'auto':'Auto'}.items():
                    w.addItem(name, value)
                w.activated.connect(self.edited)
            else:
                w = QLineEdit()
                w.setPlaceholderText('Inherit')
                w.textEdited.connect(self.edited)
                w.returnPressed.connect(lambda: self.view.setFocus())
            self.fields[key] = w
            if key == 'accent':
                self.swatch = button('', self.color)
                self.swatch.setFixedWidth(32)
                grid.addLayout(row(w, self.swatch), y+1, x)
            else:
                grid.addWidget(w, y+1, x)
        grid.setColumnStretch(0,1)
        grid.setColumnStretch(1,1)
        return grid

    def fail(self, text):
        self.status.setText(str(text))
        self.status.setStyleSheet('color:#ffac96;')

    def message(self, text):
        self.status.setStyleSheet('')
        self.status.setText(text)

    def choose_map(self, name):
        self.map.setText(name)
        self.edited()
        self.playlist.apply()

    def set_field(self, key, value):
        w = self.fields[key]
        if isinstance(w, QComboBox):
            # Keep invalid draft values intact until this field is explicitly fixed.
            if w.count() > len(CHOICES[key]) + 2:
                w.removeItem(w.count() - 1)
            if w.findData(value) < 0:
                w.addItem('Invalid · ' + str(value), value)
            w.setCurrentIndex(w.findData(value))
        else:
            w.setText(str(value))

    def edited(self):
        if not self.playlist.clip:
            return
        fields = {
            key: widget.currentData() if isinstance(widget, QComboBox) else widget.text().strip()
            for key, widget in self.fields.items()
        }
        sender = self.sender()
        self.playlist.edit_clip(self.map.text().strip(), fields, sender if isinstance(sender, QLineEdit) else None)

    def option(self, key, value):
        self.set_field(key, value)
        self.edited()
        self.playlist.apply()

    def color(self):
        color = QColorDialog.getColor(QColor(self.accent), self, 'Accent and pressed key color')
        if color.isValid():
            self.option('accent', color.name().upper())

    def mark(self, key):
        if self.playlist.change_timer.isActive():
            self.playlist.apply()
        if not self.playlist.rec:
            return
        t = int(self.playlist.tick)
        if key == 'start' and t > self.playlist.rec.end:
            self.set_field('end', t)
        if key == 'end' and t < self.playlist.rec.start:
            self.set_field('start', t)
        self.option(key, t)

    def range(self, mode):
        self.set_field('start', 'auto')
        self.set_field('end', 'auto')
        self.option('range', mode)
        if self.playlist.rec:
            self.playlist.seek(self.playlist.rec.start)

    def reset(self):
        self.playlist.clear_overrides()

    def toggle_map(self, mode):
        self.view.overhead = mode == 'Route'
        self.offline.select()
        self.view.update()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and self.isActiveWindow() and self.pages.currentIndex()==1 and not event.modifiers() & (
                Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ControlModifier):
            focus = QApplication.focusWidget()
            if not isinstance(focus, (QLineEdit, QComboBox)) and event.key() in (
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
                Qt.Key.Key_I,
                Qt.Key.Key_O,
                Qt.Key.Key_M,
                Qt.Key.Key_Space,
            ):
                self.keyPressEvent(event)
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if self.pages.currentIndex()!=1:
            return super().keyPressEvent(event)
        k = event.key()
        if k == Qt.Key.Key_M:
            self.workspace.add_marker()
        elif k == Qt.Key.Key_Space:
            self.playlist.play()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            if self.session.decoder and QApplication.focusWidget()==self.output_position:
                self.output_position.stepBy(step if k==Qt.Key.Key_Right else -step)
            else:
                self.playlist.seek(int(self.playlist.tick)+(step if k == Qt.Key.Key_Right else -step))
        elif k in (Qt.Key.Key_I, Qt.Key.Key_O):
            self.mark('start' if k == Qt.Key.Key_I else 'end')
        else:
            super().keyPressEvent(event)

    def browse(self):
        self.playlist.pause()
        browser = Browser(self, self.library)
        QShortcut(Qt.Key.Key_F1, browser, lambda: open_guide(self, 'downloads'))
        if browser.exec():
            self.workspace.append_clips(browser.clips)
        browser.deleteLater()

    def show_movie(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.session.movie)))

    def closeEvent(self, event):
        self.session.cancel_auto_live()
        self.playlist.pause()
        if self.session.job:
            if self.session.job.live or QMessageBox.question(self, 'Render in progress', 'Cancel the render and close the editor?')==QMessageBox.StandardButton.Yes:
                self.session.request_close()
            event.ignore()
        elif not self.closing and not self.workspace.discard():
            event.ignore()
        else:
            self.closing = True
            self.session.shutdown()
            self.production.stop_batch()
            self.playlist.shutdown()
            self.offline.shutdown()
            if self.downloads.indexing:
                self.downloads.indexing.set()
            if self.downloads.refreshing:
                self.downloads.refreshing.set()
            if self.production.preflight_dialog:
                self.production.preflight_dialog.cleanup()
            self.workspace.autosave_timer.stop()
            if self.viewer:
                self.viewer.close()
            if self.session.rendering or self.playlist.loading or any(w.isRunning() for w in self.findChildren(Worker)):
                self.message('Closing background tasks…')
                self.setEnabled(False)
                QTimer.singleShot(50, self.close)
                event.ignore()

    def fullscreen(self):
        if self.viewer:
            self.viewer.close()
            return
        dialog = self.viewer = QDialog(self)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)

        def restore(*_):
            self.preview_box.insertWidget(1, self.view, 5)
            self.view.show()
            self.viewer = None
            dialog.deleteLater()

        dialog.finished.connect(restore)
        QShortcut('F11', dialog, dialog.close)
        QShortcut('Space', dialog, self.playlist.play)
        QShortcut('Left', dialog, lambda: self.playlist.seek(int(self.playlist.tick) - 1))
        QShortcut('Right', dialog, lambda: self.playlist.seek(int(self.playlist.tick) + 1))
        dialog.showFullScreen()

    def update_movie_theme(self):
        style = editor_style(self.workspace.options['theme'])
        if self.styleSheet() != style:
            self.setStyleSheet(style)

    def update_mode(self):
        options = self.workspace.options
        mode = 'Headless' if options['headless'] else 'Windowed'
        self.mode.setText(f"  {mode}\n  {options['fps']} fps")

    def page(self, index):
        self.playlist.pause()
        self.pages.setCurrentIndex(index)
        for n,b in enumerate(self.nav):
            b.setChecked(n == index)
        self.header_actions.setVisible(index==1)
        self.title.setText(
            [
                'Home',
                'Editor',
                'Downloads',
                'Default settings',
                'SVR settings',
                'Render queue',
                'Setup & logs',
            ][index]
        )
        if index == 5:
            self.jobs_page.refresh()
        if index == 6:
            self.setup_page.refresh()
        if index == 1:
            self.workspace.update_title()
        if index == 0:
            self.home.refresh()
        if index == 2:
            self.downloads.refresh()
        self.update_mode()
        if index == 1:
            self.message('Drag to scrub    ·    Space to play    ·    ←  → to step    ·    I and O to trim')
        elif index == 3:
            self.message('Projects store movie appearance. New replay preferences stay on this computer.')
        elif index == 4:
            self.svr.describe_source()
            self.message('Output folder, review and headless mode stay on this computer.')
        else:
            self.message('')


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    window = Editor(Path(sys.argv[1]) if len(sys.argv) == 2 else None)
    window.show()
    return app.exec()
