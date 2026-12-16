"""First-run checks, offline assets and local session diagnostics."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tricksurf import config, core, engine
from tricksurf.ui.widgets import Worker, button, label, row


def check_graphics():
    if os.name == 'nt':
        import ctypes as C

        # Request exactly the minimum used by the capture and encoder DLLs.
        # Null device/context outputs perform the feature test without retaining a device.
        wanted = C.c_uint(0xC000)
        feature = C.c_uint()
        try:
            hr = C.WinDLL('d3d11.dll').D3D11CreateDevice(
                None, 1, None, 0, C.byref(wanted), 1, 7, None, C.byref(feature), None
            )
        except (OSError, AttributeError) as exc:
            return False, str(exc)
        if hr < 0 or feature.value < wanted.value:
            return False, f'Direct3D 11 feature level 12_0 required (0x{hr & 0xFFFFFFFF:08X}).'
        return True, 'Direct3D 11 feature level 12_0 available.'
    tool = shutil.which('vulkaninfo')
    if not tool:
        return None, 'Install vulkaninfo to test Vulkan support.'
    try:
        result = subprocess.run(
            [tool, '--summary'], capture_output=True, text=True, errors='replace', timeout=8
        )
        names = re.findall(r'deviceName\s*=\s*(.+)', result.stdout)
        usable = [name for name in names if 'llvmpipe' not in name.lower()]
        return bool(usable), ', '.join(usable or names) or 'No Vulkan device found.'
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, str(exc)


def check_encoder(options=None):
    options = options or {}
    encoders = ['dnxhd' if options.get('video_encoder') == 'dnxhr' else 'libx264']
    if options.get('audio_enabled'):
        encoders.append('aac')
    description = ' + '.join(encoders)
    absent = engine.runtime_missing()
    if absent:
        return False, 'Missing ' + ', '.join(absent)
    if os.name != 'nt':
        return True, f'Renderer files present. Use a Proton render to test {description}.'
    # Load the renderer's FFmpeg separately from the PyAV decoder loaded by Studio.
    probe = """import ctypes, os, sys
with os.add_dll_directory(sys.argv[1]):
    lib=ctypes.CDLL(os.path.join(sys.argv[1],'avcodec-62.dll'))
    lib.avcodec_find_encoder_by_name.restype=ctypes.c_void_p
    sys.exit(0 if all(lib.avcodec_find_encoder_by_name(n.encode()) for n in sys.argv[2:]) else 1)"""
    try:
        result = subprocess.run(
            [sys.executable, '-B', '-c', probe, str(core.RUNTIME), *encoders],
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
            capture_output=True,
        )
        if result.returncode:
            return False, f'Could not load the bundled FFmpeg encoders for {description}.'
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return True, f'SVR runtime present. FFmpeg found {description}.'


def readiness(options, folder):
    checks = []

    def add(name, ok, text):
        checks.append((name, ok, str(text)))

    game = None
    try:
        game = core.find_game()
    except (OSError, ValueError) as exc:
        problem = str(exc)
    try:
        steam = core.maps.steam_root() if os.name == 'nt' else core.STEAM
        found = bool(game or (steam / 'steamapps').is_dir())
    except OSError:
        found = False
    add(
        'Steam library',
        found,
        'Keep Steam running for live sessions.' if found else 'Install and start Steam.',
    )
    add('Windows x64 CS:S', bool(game), game or problem)
    build = client = ''
    if game:
        for file, pattern, key in (
            (game.parents[1] / 'appmanifest_240.acf', r'"buildid"\s+"(\d+)"', 'build'),
            (game / 'cstrike/steam.inf', r'ClientVersion\s*=\s*(\d+)', 'client'),
        ):
            try:
                match = re.search(pattern, file.read_text(errors='replace'), re.I)
                if match:
                    if key == 'build':
                        build = match[1]
                    else:
                        client = match[1]
            except OSError:
                pass
    add(
        'Installed version',
        True if build and client else None,
        f'Build {build or "unknown"}   ·   ClientVersion {client or "unknown"}',
    )
    try:
        installed = game and core.maps.camera_status(game, core.RUNTIME)
        add(
            'Replay camera',
            True if installed else None,
            'Registered' if installed else 'Installed when you connect or render.',
        )
    except (ValueError, OSError) as exc:
        add('Replay camera', False, exc)
    missing = []
    for entry in core.CATALOG.values():
        name = entry['bsp'] + '.bsp.bz2'
        try:
            with (core.maps.MAPS / name).open('rb') as data:
                if hashlib.file_digest(data, 'sha256').hexdigest() == entry['bz2_sha256']:
                    continue
        except OSError:
            pass
        missing.append(name)
    add(
        'Map archives',
        not missing,
        f'{len(core.CATALOG) - len(missing)} of {len(core.CATALOG)} verified'
        + ('   ·   Missing or damaged ' + ', '.join(missing) if missing else ''),
    )
    add('Renderer and encoder', *check_encoder(options))
    _, warnings = config.installed_options(core.RUNTIME)
    add(
        'SVR configuration',
        not warnings,
        'Check SVR settings → INI & CFG files. ' + '  ·  '.join(warnings)
        if warnings else f"{config.codec_text(options)}   ·   {config.suffix(options)}   ·   "
        + ('Stereo AAC' if options.get('audio_enabled') else 'Silent'),
    )
    if os.name != 'nt':
        proton = core.STEAM / 'steamapps/common/Proton - Experimental/proton'
        prefix = bool(game and (game.parents[1] / 'compatdata/240/pfx').is_dir())
        add(
            'Proton Experimental',
            proton.is_file() and prefix,
            'App 240 prefix found.'
            if prefix and proton.is_file()
            else 'Launch Windows CS:S once with Proton Experimental.',
        )
        gamescope = shutil.which('gamescope')
        add(
            'Gamescope',
            True if gamescope else (False if options['headless'] else None),
            gamescope or 'Needed only for headless capture. Windowed mode is available.',
        )
    folder = Path(options['folder'] or folder)
    try:
        with tempfile.NamedTemporaryFile(dir=folder):
            pass
        add('Output location', True, f'{folder}   ·   {shutil.disk_usage(folder).free / 2**30:.1f} GiB free')
    except OSError as exc:
        add('Output location', False, exc)
    add('Graphics device', *check_graphics())
    return checks


def session_text(path):
    lines = []
    if path:
        try:
            meta = json.loads((path / 'session.json').read_text(encoding='utf-8'))
            lines.append(f'{meta["version"]}    {meta["utc"]} UTC\n{meta["status"]}    {meta["output"]}')
            if meta.get('reason'):
                lines.append(meta['reason'])
            hdr = f'{meta["hdr_percent"]}%' if meta.get('hdr_percent') else 'Auto'
            lines.append(
                f'Profile   ·   {meta["resolution"]}   ·   HDR scale {hdr}\n'
                + '   '.join(f'{k}={v}' for k, v in meta['profile'].items())
            )
        except (KeyError, ValueError, TypeError, OSError, AttributeError):
            pass
        for name in ('process.log', 'svr_log.txt', 'encoder_log.txt'):
            try:
                with (path / name).open('rb') as src:
                    src.seek(max(0, os.fstat(src.fileno()).st_size - 24000))
                    data = src.read().decode('utf-8', 'replace')
                if data:
                    lines.append(name + '\n' + data)
            except OSError:
                pass
    return '\n\n'.join(lines) or engine.VERSION + '\nNo session logs yet.'


class Setup(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.busy = False
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        intro = label(
            'Start offline opens the bundled maps without Steam. Connect Live CS:S turns on automatic startup '
            'for future replays. Change this in Defaults. For live viewing or export, start Steam and close '
            'CS:S first. Studio installs the replay camera and required maps.',
            'caption',
        )
        intro.setWordWrap(True)
        box.addWidget(intro)
        self.offline_assets = button('Offline assets…', self.open_assets)
        self.recover = button('Recover draft…', window.workspace.recover)
        self.refresh_btn = button('Check again', self.refresh)
        box.addLayout(
            row(
                button('Start offline', lambda: window.session.choose_start(False), True),
                button('Connect Live CS:S', lambda: window.session.choose_start(True)),
                self.offline_assets,
                self.recover,
                None,
                self.refresh_btn,
            )
        )
        split = QSplitter(Qt.Orientation.Vertical)
        self.checks = QTableWidget(0, 3)
        self.checks.setHorizontalHeaderLabels(['Check', 'Status', 'Details'])
        self.checks.horizontalHeader().setStretchLastSection(True)
        self.checks.setColumnWidth(0, 205)
        self.checks.setColumnWidth(1, 106)
        self.checks.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.checks.verticalHeader().hide()
        self.checks.verticalHeader().setDefaultSectionSize(30)
        split.addWidget(self.checks)
        panel = QWidget()
        lower = QVBoxLayout(panel)
        lower.setContentsMargins(0, 8, 0, 0)
        self.sessions = QComboBox()
        self.sessions.setAccessibleName('Session log')
        self.sessions.setMinimumContentsLength(12)
        self.sessions.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.sessions.currentIndexChanged.connect(self.show_session)
        session_bar = row(
            label('Session', 'heading'),
            self.sessions,
            button('Remove camera…', lambda: self.camera(False)),
            button('Restore manifest…', lambda: self.camera(True)),
            button('Open logs', self.logs),
        )
        session_bar.setStretch(1, 1)
        lower.addLayout(session_bar)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumBlockCount(3000)
        lower.addWidget(self.detail)
        split.addWidget(panel)
        split.setSizes([410, 220])
        box.addWidget(split, 1)

    def open_assets(self):
        from tricksurf.ui.offline import OfflineAssets
        dialog = OfflineAssets(self.window)
        dialog.exec()
        dialog.deleteLater()

    def show_session(self, *_):
        name = self.sessions.currentData()
        self.detail.setPlainText(session_text(Path(name) if name else None))

    def list_sessions(self, selected=None):
        self.sessions.blockSignals(True)
        self.sessions.clear()
        sessions = sorted(engine.DIAGNOSTICS.glob('*/session.json'), reverse=True)
        recent = sessions[:32]
        if selected and selected / 'session.json' in sessions[32:]:
            recent.append(selected / 'session.json')
        for path in recent:
            try:
                meta = json.loads(path.read_bytes())
                stamp = meta['utc']
                date = (
                    f'{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]} {stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]} UTC'
                )
                title = f'{date}   ·   {meta["status"]}   ·   {Path(meta["output"]).name}'
            except (KeyError, ValueError, TypeError, OSError):
                title = path.parent.name
            self.sessions.addItem(title, str(path.parent))
        if not recent:
            self.sessions.addItem('No sessions yet')
        self.sessions.setEnabled(bool(recent))
        self.sessions.setCurrentIndex(max(0, self.sessions.findData(str(selected))))
        self.sessions.blockSignals(False)
        self.show_session()

    def logs(self):
        try:
            engine.DIAGNOSTICS.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(engine.DIAGNOSTICS)))
        except OSError as exc:
            self.window.fail(exc)

    def camera(self, restore):
        w = self.window
        if w.session.job or w.production.batch_active:
            w.fail('Stop the current session first.')
            return
        try:
            game = core.find_game()
            backup = None
            if restore:
                name = QFileDialog.getOpenFileName(
                    self,
                    'Restore registration backup',
                    str(game / 'bin/x64'),
                    'SVR manifest backups (sdkenginetools.txt.svr-*.bak)',
                )[0]
                if not name:
                    return
                backup = Path(name)
            action = 'Restore ' + backup.name if backup else 'Remove the SVR camera and its registration'
            if (
                QMessageBox.question(
                    self,
                    'Replay camera',
                    action + '?\nClose CS:S first. The current manifest will be backed up.',
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            core.maps.remove_camera(game, core.RUNTIME, backup)
            w.session.choose_start(False, connect=False)
            self.refresh()
            w.message('Camera registration updated. Automatic connection is off.')
        except (ValueError, OSError) as exc:
            w.fail(exc)

    def refresh(self):
        self.recover.setVisible(bool(self.window.workspace.recoveries()))
        self.list_sessions()
        if self.busy:
            return
        self.busy = True
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.setText('Checking…')
        options, folder = self.window.workspace.options.copy(), self.window.workspace.folder

        def done(checks):
            self.busy = False
            self.refresh_btn.setText('Check again')
            self.refresh_btn.setEnabled(True)
            self.checks.setRowCount(len(checks))
            for i, (name, ok, detail) in enumerate(checks):
                for j, value in enumerate(
                    [name, 'Ready' if ok else 'Info' if ok is None else 'Check', detail]
                ):
                    item = QTableWidgetItem(value)
                    item.setToolTip(value)
                    if j == 1:
                        item.setForeground(
                            QColor('#92e0c1' if ok else '#91e4ff' if ok is None else '#ffac96')
                        )
                    self.checks.setItem(i, j, item)

        Worker(
            self,
            lambda _: readiness(options, folder),
            done,
            lambda _: None,
            lambda error: done([('Setup', False, error)]),
        ).start()
