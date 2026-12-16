"""Application navigation, local download library and persistent preferences."""
import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, QRectF
from PySide6.QtGui import QDesktopServices, QLinearGradient, QColor, QPainter, QPixmap, QPainterPath, QShortcut
from PySide6.QtWidgets import (
    QWidget,
    QFrame,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QMenu,
    QStackedWidget,
    QComboBox,
    QDoubleSpinBox,
    QSpinBox,
    QCheckBox,
    QScrollArea,
    QListWidget,
    QListWidgetItem,
)
from tricksurf import core, config
from tricksurf.engine import DEFAULTS
from tricksurf.project import PROJECT_KEYS
from tricksurf.storage import save_bytes
from tricksurf.ui.library import Downloads
from tricksurf.ui.settings import SVRSettings
from tricksurf.ui.widgets import ThemePicker, button, label, row

DATA = core.ROOT / 'editor-data'
SETTINGS = DATA / 'preferences.json'


def open_guide(window, section=None):
    """Open contextual help without changing the active page or playback."""
    if section is None:
        section = ('start', 'editing', 'downloads', 'defaults', 'rendering', 'rendering', 'start')[
            window.pages.currentIndex()
        ]
        if section == 'editing' and window.inspector.currentIndex() == 1:
            section = 'customization'
    path = core.ROOT / 'START-HERE.html'
    if not path.is_file():
        window.fail(f'Missing {path}. Extract the complete release to restore the offline guide.')
        return
    url = QUrl.fromLocalFile(str(path))
    url.setFragment(section)
    if not QDesktopServices.openUrl(url):
        window.fail(f'Open {path} in your browser to read the offline guide.')


def read_preferences(ini_defaults=None):
    if ini_defaults is None:
        ini_defaults, _ = config.installed_options(core.RUNTIME)
    options = DEFAULTS | ini_defaults
    recents = []
    try:
        saved = json.loads(SETTINGS.read_text(encoding='utf-8'))
        recents = [Path(p) for p in saved.get('recent', []) if isinstance(p, str)][:8]
        for key, default in DEFAULTS.items():
            value = saved.get(key)
            if type(value) is not type(default):
                continue
            if key in PROJECT_KEYS:
                # Older builds wrote every field, including untouched factory
                # values. Keep changes without masking new INI defaults forever.
                if saved.get('profile_overrides') != 1 and value == default:
                    continue
                try:
                    config.validate_settings({key: value})
                except ValueError:
                    continue
            if key == 'fov' and value and not 30 <= value <= 140:
                continue
            if key == 'speed' and not 0.1 <= value <= 4:
                continue
            if key == 'smooth' and not 0 <= value <= 100:
                continue
            options[key] = value
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    config.resolve_conflicts(options)
    return options, recents


def save_preferences(window):
    base = window.workspace.ini_defaults
    data = {k: v for k, v in window.workspace.global_options.items() if k not in base or v != base[k]}
    data.update(profile_overrides=1, recent=[str(p) for p in window.workspace.recents])
    try:
        save_bytes(SETTINGS, json.dumps(data, indent=2, ensure_ascii=False).encode())
    except OSError as error:
        window.fail(f'Could not save preferences — {error}')


def card(padding=18):
    pane = QFrame()
    pane.setObjectName('card')
    box = QVBoxLayout(pane)
    box.setContentsMargins(padding,padding,padding,padding)
    box.setSpacing(12)
    return pane, box


class Banner(QFrame):
    def __init__(self, window):
        super().__init__()
        self.image = QPixmap(str(core.ROOT / 'docs/images/concrete.png'))
        self.setMinimumHeight(224)
        self.setMaximumHeight(335)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30,26,30,26)
        layout.addWidget(label('COUNTER-STRIKE   /   SOURCE', 'eyebrow'))
        layout.addStretch()
        layout.addWidget(label('TrickSurf studio', 'hero'))
        layout.addWidget(label('Find a run, choose a cut and render it in CS:S.', 'caption'))
        layout.addSpacing(16)
        self.tour = button(
            'Open map tour', lambda: window.workspace.load(core.ROOT / 'examples/playlist.txt'),
            hint='Open one replay from every bundled TrickSurf map. No download needed.',
        )
        layout.addLayout(
            row(
                button('Browse TrickSurf', window.browse, True),
                self.tour,
                button('Open replay', window.workspace.add_file),
                button('Open project or playlist', window.workspace.open_playlist),
                None,
            )
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 14, 14)
        p.setClipPath(path)
        if not self.image.isNull():
            scale = max(self.width()/self.image.width(), self.height()/self.image.height())
            w, h = self.image.width()*scale, self.image.height()*scale
            p.drawPixmap(QRectF((self.width()-w)/2, (self.height()-h)*.48, w, h), self.image, QRectF(self.image.rect()))
        gradient = QLinearGradient(0,0,self.width(),0)
        for pos, color in ((0,'#ff10202b'),(.36,'#e1122330'),(.79,'#20132230'),(1,'#0b132230')):
            gradient.setColorAt(pos,QColor(color))
        p.fillRect(self.rect(), gradient)
        p.end()


class Home(QScrollArea):
    def __init__(self, window):
        super().__init__()
        self.window = window
        content = QWidget()
        self.setWidgetResizable(True)
        self.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(18)
        self.recovery = button('Recover unsaved project…', window.workspace.recover, True)
        layout.addWidget(self.recovery)
        layout.addWidget(Banner(window), 3)
        columns = QHBoxLayout()
        columns.setSpacing(18)
        layout.addLayout(columns, 4)
        pane, left = card()
        columns.addWidget(pane, 3)
        left.addLayout(row(label('Recent files', 'heading'), None, button('Open…', window.workspace.open_playlist)))
        self.recent = QListWidget()
        self.recent.setObjectName('recents')
        self.recent.itemActivated.connect(self.activate)
        self.recent.itemClicked.connect(self.activate)
        left.addWidget(self.recent, 1)
        pane, right = card()
        columns.addWidget(pane, 2)
        right.addWidget(label('Current session', 'heading'))
        self.session = label('', 'caption')
        self.session.setWordWrap(True)
        self.quality = label('', 'muted')
        self.quality.setWordWrap(True)
        right.addWidget(self.session)
        right.addWidget(self.quality)
        right.addStretch()
        right.addWidget(button('Continue editing   →', lambda: window.page(1), True))
        right.addWidget(button('Download library', lambda: window.page(2)))
        right.addWidget(button('SVR settings', lambda: window.page(4)))

    def refresh(self):
        window = self.window
        self.recovery.setVisible(bool(window.workspace.recoveries()))
        self.recent.clear()
        for p in [
            *window.workspace.recents,
            core.ROOT / 'examples/playlist.txt',
            core.ROOT / 'examples/custom.txt',
            core.ROOT / 'examples/first-edit.svrproject',
        ]:
            if p.is_file() and not any(self.recent.item(n).data(Qt.ItemDataRole.UserRole)==str(p)
                                      for n in range(self.recent.count())):
                name = p.name
                if p.parent == core.ROOT/'examples':
                    examples = {
                        'custom': 'Five custom cuts',
                        'playlist': f'All {len(core.CATALOG)} TrickSurf maps',
                        'first-edit': 'Camera and timing project',
                    }
                    name = 'Example    /    ' + examples.get(p.stem, p.name)
                if p.suffix.lower()=='.replay':
                    meta = core.record_metadata(p)
                    if meta.get('trick'):
                        name = f"{meta['trick']}   ·   {meta.get('player','')}"
                item = QListWidgetItem(name+'     ↗')
                item.setToolTip(str(p))
                item.setData(Qt.ItemDataRole.UserRole,str(p))
                self.recent.addItem(item)
        o = window.workspace.options
        title = window.playlist.rec.info['title'] if window.playlist.rec else window.playlist.clip.file.stem
        count = len(window.playlist.clips)
        self.session.setText(f"{title}\n{count} {'clip' if count==1 else 'clips'}    ·    {window.playlist.clip.map}")
        quality = config.codec_text(o)
        if o['video_encoder'] != 'dnxhr':
            quality += f"  ·  CRF {o['crf']}"
        if o['audio_enabled']:
            quality += '  ·  AAC'
        mode = 'Headless' if o['headless'] else 'Windowed'
        self.quality.setText(
            f"TrickSurf   /   {o['theme'].title()} HUD\n{o['size']}   /   {o['fps']} fps   /   {mode}\n{quality}"
        )

    def activate(self, item):
        p = Path(item.data(Qt.ItemDataRole.UserRole))
        if p.suffix.lower() in ('.txt', '.svrproject'):
            self.window.workspace.load(p)
        elif p.suffix.lower() in ('.mp4', '.mov'):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        else:
            stem = core.suggested_map(p) or self.window.workspace.ask_map(1)
            if stem is not None:
                self.window.workspace.append_clips([core.Clip(stem, p)])


class Preferences(QScrollArea):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.fields = {}
        self.loading = True
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        root = QVBoxLayout(body)
        root.setContentsMargins(0,0,8,0)
        root.setSpacing(14)

        def group(title, text, rows):
            pane, box = card()
            box.addWidget(label(title,'heading'))
            detail = label(text,'muted')
            detail.setWordWrap(True)
            box.addWidget(detail)
            grid = QGridLayout()
            grid.setHorizontalSpacing(18)
            grid.setVerticalSpacing(9)
            for i,(key,name,values) in enumerate(rows):
                r, c = i // 2, i % 2 * 2
                caption = label(name, 'caption')
                control = self.control(key, values)
                control.setAccessibleName(name)
                caption.setBuddy(control)
                grid.addWidget(caption, r, c)
                grid.addWidget(control, r, c+1)
                grid.setColumnStretch(c+1,1)
            box.addLayout(grid)
            root.addWidget(pane)

        group('New replays','Live CS:S starts the game and installs the camera and required maps when you open a replay. Turn it off for offline editing.', [
            ('speed','Playback speed',(.1,4.,.05)),('smooth','Look smoothing · %',(0,100)),
            ('fov','Field of view',(0,140)),('full','Full recording',None),('loop','Loop preview',None),
            ('auto_live','Start Live CS:S on open',None)])
        group('TrickSurf HUD','Set the movie theme for clips without their own overrides.',[
            ('theme','Theme',None),('velocity','Speed display',['xy','xyz','z']),
            ('key_scale','Key size · %',(50,500)),('show_credit','Credits',None),
            ('show_speed','Speed',None),('show_keys','Keys',None)])
        self.save_button = button('Save settings', self.save, True)
        self.save_button.setToolTip('Ctrl+S · Apply the settings on this page')
        root.addLayout(row(button('Restore TrickSurf defaults',self.reset),None,self.save_button))
        root.addStretch()
        self.fill(window.workspace.options)

    def control(self, key, values):
        if key == 'theme':
            w = ThemePicker()
            w.activated.connect(self.changed)
        elif values is None:
            w = QCheckBox('Enabled')
            w.toggled.connect(self.changed)
        elif isinstance(values,list):
            w = QComboBox()
            for v in values:
                w.addItem(str(v), v)
            w.currentIndexChanged.connect(self.changed)
        elif len(values)==3:
            w = QDoubleSpinBox()
            w.setDecimals(3 if key=='speed' else 2)
            w.setRange(*values[:2])
            w.setSingleStep(values[2])
            w.valueChanged.connect(self.changed)
        else:
            w = QSpinBox()
            w.setRange(*values)
            if key=='fov':
                w.setSpecialValueText('Game')
            w.valueChanged.connect(self.changed)
        self.fields[key] = w
        return w

    def fill(self, values):
        self.loading = True
        for key,w in self.fields.items():
            if key not in values:
                continue
            value = values[key]
            if isinstance(w,QComboBox):
                i = w.findData(value)
                w.setCurrentIndex(i if i>=0 else w.findData(DEFAULTS[key]))
            elif isinstance(w,QCheckBox):
                w.setChecked(value)
            else:
                w.setValue(value)
        self.loading = False
        self.changed()

    def changed(self):
        if self.loading:
            return
        workspace = self.window.workspace
        self.pending = any(v != workspace.options[k] for k, v in self.values().items())
        self.save_button.setText('Save settings  •' if self.pending else 'Save settings')
        workspace.sync_settings_draft(self)

    def reset(self):
        self.fill(DEFAULTS | self.window.workspace.ini_defaults)
        self.window.message('TrickSurf defaults loaded. Choose Save settings to apply.')

    def values(self):
        saved = {}
        for key,w in self.fields.items():
            if isinstance(w,QComboBox):
                saved[key] = w.currentData()
            elif isinstance(w,QCheckBox):
                saved[key] = w.isChecked()
            else:
                saved[key] = w.value()
        return saved

    def save(self):
        values = self.values()
        if 0 < values.get('fov',0) < 30:
            self.window.fail('Set field of view to Game (0) or 30–140 degrees.')
            return
        self.window.workspace.settings_changed(values)


def navigation(window):
    root = QHBoxLayout(window)
    root.setContentsMargins(0,0,0,0)
    root.setSpacing(0)
    strip = window.rail = QFrame()
    strip.setObjectName('rail')
    strip.setFixedWidth(154)
    rail = QVBoxLayout(strip)
    rail.setContentsMargins(12,21,12,18)
    rail.setSpacing(7)
    rail.addWidget(label('  //  SVR', 'brand'))
    rail.addSpacing(23)
    window.nav = []
    window.pages_button = button('Pages', lambda: None, hint='Switch pages or open the guide')
    menu = QMenu(window.pages_button)
    window.pages_button.setMenu(menu)
    for i, name in enumerate(
        ['Home', 'Editor', 'Downloads', 'Defaults', 'SVR settings', 'Render queue', 'Setup && logs']
    ):
        if i == 5:
            rail.addSpacing(12)
            rail.addWidget(label('  PRODUCTION', 'eyebrow'))
        if i == 3:
            rail.addSpacing(18)
            rail.addWidget(label('  PREFERENCES', 'eyebrow'))
        b = button(name, lambda checked=False, n=i:window.page(n))
        b.setCheckable(True)
        b.setObjectName('nav')
        window.nav.append(b)
        rail.addWidget(b)
        menu.addAction(name, b.click)
    rail.addStretch()
    window.help_button = button('Help && Tutorials', lambda: open_guide(window),
                                hint='F1 · Open this section of the offline guide in your browser')
    menu.addSeparator()
    menu.addAction('Help && Tutorials\tF1', window.help_button.click)
    QShortcut(Qt.Key.Key_F1, window, window.help_button.click)
    window.help_button.setObjectName('guide')
    rail.addWidget(window.help_button)
    rail.addSpacing(8)
    window.mode = label('', 'muted')
    rail.addWidget(window.mode)
    rail.addWidget(label('  Studio 49 preview', 'muted'))
    root.addWidget(strip)
    body = window.body = QVBoxLayout()
    body.setContentsMargins(20,15,20,12)
    body.setSpacing(11)
    root.addLayout(body, 1)
    window.pages = QStackedWidget()
    window.home = Home(window)
    window.downloads = Downloads(window)
    window.defaults = Preferences(window)
    window.svr = SVRSettings(window)
    window.production.production_pages()
    window.title = label('Home', 'title')
    window.header_actions = QWidget()
    actions = row(
        window.file_menu,
        button('Save', window.workspace.save, hint='Ctrl+S · Save project'),
        window.undo_btn,
        window.redo_btn,
        button('Batch…', window.production.batch_dialog),
        window.render_clip,
        window.render_all,
    )
    actions.setContentsMargins(0, 0, 0, 0)
    window.header_actions.setLayout(actions)
    body.addLayout(row(window.pages_button, window.title, None, window.playlist_btn, window.header_actions))
    for page in [
        window.home,
        window.workspace_page,
        window.downloads,
        window.defaults,
        window.svr,
        window.jobs_page,
        window.setup_page,
    ]:
        window.pages.addWidget(page)
    body.addWidget(window.pages,1)
    return body
