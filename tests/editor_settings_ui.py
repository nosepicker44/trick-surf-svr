"""Exercise the Studio settings and file dialogs in an isolated installation."""

import json
import os
from pathlib import Path
import shutil
import sys
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from tricksurf import config, core, engine, scene
from tricksurf.themes import THEMES
from tricksurf.ui import pages, session
from tricksurf.ui.app import Editor, STYLE
from tricksurf.ui.config_files import ConfigFiles
from tricksurf.ui.creative import Designer


def change_file(dialog, text):
    dialog.text.selectAll()
    dialog.text.insertPlainText(text)
    assert dialog.text.document().isModified()


def check_drafts(w):
    defaults, svr = w.defaults, w.svr
    options = w.workspace.options.copy()
    assert not defaults.pending and not svr.pending
    # A saved value can have more decimal places than the UI, or require an
    # encoder correction. Neither counts as a new edit on opening the file.
    w.workspace.restore_options(dict(exposure=1 / 3, velo_border_size=1, velo_shadow_offset=1))
    assert not svr.pending and svr.field_value('exposure') == 1 / 3
    assert 'shadow' in svr.summary.text()
    w.workspace.restore_options(options)
    w.page(3)
    defaults.fields['show_keys'].toggle()
    defaults.fields['speed'].setValue(2)
    assert defaults.pending and svr.pending
    assert '•' in defaults.save_button.text() and '•' in svr.save_button.text()
    assert svr.values()['show_keys'] != options['show_keys']
    w.page(4)
    svr.fields['theme'].buttons['classic'].click()
    assert defaults.values()['theme'] == 'classic'
    assert w.workspace.options == options
    svr.fields['fps'].setCurrentText('144')
    svr.save()
    assert not svr.pending and defaults.pending
    assert 'Defaults' in w.status.text()
    assert defaults.values()['speed'] == 2 and w.workspace.options['speed'] == options['speed']
    assert w.workspace.options['show_keys'] != options['show_keys']

    # Undo a clip change and an applied profile change with a newer draft still open.
    svr.fields['fps'].setCurrentText('165')
    svr.fields['samples'].setCurrentText('')
    w.page(1)
    w.option('title', 'Temporary edit')
    w.workspace.undo()
    assert svr.fields['fps'].currentText() == '165' and svr.fields['samples'].currentText() == ''
    w.workspace.undo()
    assert w.workspace.options == options
    assert defaults.values()['show_keys'] == svr.field_value('show_keys') == options['show_keys']
    assert svr.fields['fps'].currentText() == '165' and svr.fields['samples'].currentText() == ''
    w.workspace.redo()
    assert w.workspace.options['fps'] == 144 and svr.fields['fps'].currentText() == '165'
    assert defaults.values()['speed'] == 2 and defaults.pending and svr.pending
    w.workspace.undo()
    defaults.fields['speed'].setValue(options['speed'])
    defaults.save()
    assert not defaults.pending and svr.pending
    assert 'SVR settings' in w.status.text()
    assert svr.fields['samples'].currentText() == '' and w.workspace.options == options
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Cancel):
        assert not w.workspace.load(core.ROOT / 'examples/custom.txt')
    assert svr.fields['fps'].currentText() == '165' and not w.workspace.dirty
    svr.fill(options)
    assert not defaults.pending and not svr.pending


def check(root):
    core.native()
    runtime = root / 'bin'
    data = runtime / 'data'
    for name in (*config.PROFILE_FILES, config.GAME_FILE, *config.OTHER_GAMES, config.START, config.END):
        (data / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(core.RUNTIME / 'data' / name, data / name)
    trick = data / config.PROFILE_FILES[1]
    original = (
        trick.read_text(encoding='utf-8').replace('video_fps=120', 'video_fps=75')
        .replace('hud_theme=glacier', 'hud_theme=ember') + '\naudio_enabled=1\n'
    )
    trick.write_bytes(b'\xef\xbb\xbf' + original.replace('\n', '\r\n').encode('utf-8'))
    original_bytes = trick.read_bytes()
    prefs = root / 'state/preferences.json'
    prefs.parent.mkdir()
    prefs.write_text(json.dumps(dict(engine.DEFAULTS, crf=17, auto_live=False, setup_done=True)))
    # All file writes go to this temporary tree, including defaults and backups.
    pages.SETTINGS = prefs
    session.DATA = prefs.parent
    core.RUNTIME = runtime
    scene.find_game = lambda: (_ for _ in ()).throw(ValueError('offline'))
    w = Editor()
    w.resize(1280, 720)
    w.show()
    w.page(4)
    app.processEvents()
    s = w.svr
    fields = s.fields
    assert s.tabs.count() == 4 and w.width() == 1280
    assert fields['input_align'].focusProxy() == fields['input_align'].axes[0]
    assert fields['input_active_color'].focusProxy() == fields['input_active_color'].edit
    assert fields['input_align'].axes[1].accessibleName().endswith('Y')
    assert fields['input_active_color'].edit.accessibleName()
    assert fields['fps'].lineEdit().accessibleName()
    assert set(config.RENDER_DEFAULTS) <= set(fields)
    assert s.values()['fps'] == 75 and s.values()['audio_enabled'] and s.values()['crf'] == 17
    assert s.values()['theme'] == w.workspace.options['theme'] == 'ember'
    assert w.themes['ember'].isChecked() and w.accent.lower() == THEMES['ember']
    initial_overrides = w.playlist.clip.options.copy()
    designer = Designer(w)
    for theme, color in THEMES.items():
        for picker in (fields['theme'], w.defaults.fields['theme'], designer.theme):
            picker.buttons[theme].click()
            assert picker.currentData() == theme
            assert sum(b.isChecked() for b in picker.buttons.values()) == 1
        assert fields['input_active_color'].color().name() == color
        assert all(example.profile['hud_theme'] == theme for example in s.examples)
        assert designer.overrides()['hud_theme'] == theme
        assert w.workspace.options['theme'] == 'ember' and w.playlist.clip.options == initial_overrides
    designer.close()
    w.defaults.reset()
    s.reset()
    assert s.values()['theme'] == w.defaults.values()['theme'] == 'ember'
    assert s.values()['fps'] == 75 and w.workspace.options['crf'] == 17
    s.fill(w.workspace.options)
    assert fields['video_x264_intra'].isEnabled() and not fields['video_dnxhr_profile'].isEnabled()
    for key, tab in (('video_fps', 0), ('velo_font_style', 1), ('input_align', 2), ('HDR scale', 3)):
        s.search.setText(key)
        s.jump()
        app.processEvents()
        assert s.tabs.currentIndex() == tab
    fields['video_encoder'].setCurrentIndex(fields['video_encoder'].findData('dnxhr'))
    assert not fields['crf'].isEnabled() and fields['video_dnxhr_profile'].isEnabled()
    s.fill(
        dict(
            video_dnxhr_profile='sq',
            size='720p',
            samples=5,
            hdr_percent=45,
            input_style='arrows',
            velo_font_weight='bold',
            velo_fps=15,
            velo_color='255 128 90 230',
            velo_border_size=2,
            input_active_color='120 66 169 255',
            input_align='20 -55',
        )
    )
    for i in range(4):
        s.tabs.setCurrentIndex(i)
        app.processEvents()
        assert not w.grab().isNull()
    fields['velo_shadow_offset'].setValue(2)
    s.save()
    assert 'shadow' in w.status.text() and w.workspace.options['video_encoder'] != 'dnxhr'
    fields['velo_shadow_offset'].setValue(0)
    fields['input_inactive_color'].edit.setText('100 50 20 300')
    s.save()
    assert 'input_inactive_color' in w.status.text()
    fields['input_inactive_color'].edit.setText('100 50 20 255')
    fields['fps'].setCurrentText('77')
    s.search.setFocus()
    QTest.keyClick(s.search, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    assert w.workspace.options['video_encoder'] == 'dnxhr' and w.workspace.options['fps'] == 77
    assert w.workspace.profile['input_active_color'] == '120 66 169 255' and w.workspace.profile['velo_fps'] == '15'
    assert w.defaults.fields['theme'].currentData() == s.values()['theme']
    saved = json.loads(prefs.read_text())
    assert saved['profile_overrides'] == 1 and saved['fps'] == 77 and 'audio_enabled' not in saved
    assert trick.read_bytes() == original_bytes and not list(data.rglob('*.bak'))
    active = s.values()
    assert pages.read_preferences()[0] == w.workspace.options
    # An external INI round trip, including display mode and game-side HDR, is opt-in.
    export = root / 'movie test 雪.ini'
    with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(export), '')):
        s.export_ini()
    assert 'video_encoder=dnxhr' in export.read_text(encoding='utf-8')
    original_export = export.read_bytes()
    s.fill({'fps': 95})
    with (
        patch.object(QFileDialog, 'getSaveFileName', return_value=(str(export.with_suffix('')), '')),
        patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Cancel),
    ):
        s.export_ini()
    assert export.read_bytes() == original_export and not list(root.glob('*.bak'))
    s.reset()
    with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(export), '')):
        s.import_ini()
    assert s.values() == active
    with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(trick), '')):
        s.export_ini()
    assert trick.read_bytes() == original_bytes
    assert 'INI & CFG' in w.status.text()
    s.fill({'input_active_color': 'auto'})
    s.save()
    assert 'input_active_color' not in w.workspace.profile
    # Restoring Defaults above also changed a local preference. Saving SVR
    # settings must leave that choice unapplied until explicitly discarded.
    assert w.defaults.pending and not s.pending and not w.workspace.options['auto_live']
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Discard) as ask:
        assert w.workspace.load(core.ROOT / 'examples/first-edit.svrproject')
        assert ask.call_count == 1 and 'Defaults' in ask.call_args.args[2]
    check_drafts(w)
    w.page(4)
    before = s.values()
    global_before = w.workspace.global_options.copy()
    s.fill(
        dict(
            fps=85,
            audio_enabled=False,
            video_encoder='libx264_444',
            input_align='-20 -30',
            video_x264_intra=True,
            input_active_color='10 20 180 100',
        )
    )
    s.save()
    assert w.workspace.dirty and w.workspace.global_options == global_before
    edited = s.values()
    w.workspace.undo()
    assert s.values() == before and not w.workspace.dirty
    w.workspace.redo()
    assert s.values() == edited and w.workspace.dirty
    project = root / 'color.svrproject'
    assert w.workspace.save_to(project)
    payload = json.loads(project.read_text(encoding='utf-8'))['settings']
    assert payload['input_align'] == '-20 -30' and payload['video_encoder'] == 'libx264_444'
    assert 'args' not in payload and 'folder' not in payload
    w.workspace.load(core.ROOT / 'examples/custom.txt')
    assert w.workspace.options['fps'] == 77 and w.workspace.options['video_encoder'] == 'dnxhr'
    w.workspace.load(project)
    assert s.values() == edited
    w.page(4)
    # Installed profiles stay separate from project controls. Confirm each write.
    dialog = ConfigFiles(s, config.PROFILE_FILES[1])
    dialog.show()
    app.processEvents()
    dialog.merge()
    assert 'video_fps=85' in dialog.text.toPlainText() and '# TRICKSURF' in dialog.text.toPlainText()
    assert dialog.save_button.isEnabled()
    answer = QMessageBox.StandardButton
    with patch.object(QMessageBox, 'question', return_value=answer.Cancel):
        dialog.save()
        dialog.picker.setCurrentIndex(dialog.picker.findData(config.START))
        assert dialog.name == config.PROFILE_FILES[1] and trick.read_bytes() == original_bytes
        dialog.reject()
        assert dialog.isVisible()
    with patch.object(QMessageBox, 'question', return_value=answer.Save):
        dialog.save()
    assert not dialog.text.document().isModified()
    backup = next(trick.parent.glob('tricksurf.ini.*.bak'))
    assert backup.read_bytes() == original_bytes and dialog.backup.isEnabled()
    assert b'video_fps=85\r\n' in trick.read_bytes() and trick.read_bytes().startswith(b'\xef\xbb\xbf')
    modified = trick.read_bytes()
    with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(backup), '')):
        dialog.load_backup()
    assert 'video_fps=75' in dialog.text.toPlainText() and trick.read_bytes() == modified
    with patch.object(QMessageBox, 'question', return_value=answer.Save):
        dialog.save()
    assert trick.read_bytes() == original_bytes
    assert modified in [f.read_bytes() for f in trick.parent.glob('tricksurf.ini.*.bak')]
    dialog.merge()
    with patch.object(QMessageBox, 'question', return_value=answer.Save):
        dialog.save()
    assert trick.read_bytes() == modified
    dialog.read(config.START)
    assert dialog.text.isReadOnly() and 'fps_max 0' in dialog.text.toPlainText()
    dialog.switch_partner()
    assert dialog.name == config.START_USER and not dialog.text.isReadOnly()
    assert not (data / config.START_USER).exists()
    idx = dialog.commands.findText('cl_drawhud', Qt.MatchFlag.MatchStartsWith)
    assert idx >= 0
    dialog.commands.setCurrentIndex(idx)
    dialog.override()
    assert dialog.text.textCursor().selectedText() == '0'
    dialog.text.insertPlainText('1')
    dialog.override()
    assert dialog.text.textCursor().selectedText() == '1'
    assert dialog.text.toPlainText() == 'cl_drawhud 1'
    assert 'cl_drawhud 0' in (data / config.START).read_text()
    dialog.text.selectAll()
    dialog.text.insertPlainText('echo Studio test\n')
    with patch.object(QMessageBox, 'question', return_value=answer.Save):
        dialog.save()
    assert (data / config.START_USER).read_bytes() == b'echo Studio test\n'
    dialog.text.moveCursor(QTextCursor.MoveOperation.End)
    dialog.text.insertPlainText('echo new\n')
    (data / config.START_USER).write_text('// another editor')
    with patch.object(QMessageBox, 'question', return_value=answer.Save):
        dialog.save()
    assert 'changed on disk' in dialog.status.text()
    assert (data / config.START_USER).read_text() == '// another editor'
    with patch.object(QMessageBox, 'question', return_value=answer.Discard):
        dialog.reload_current()
    assert dialog.text.toPlainText() == '// another editor'
    dialog.read(config.GAME_FILE)
    old = (data / config.GAME_FILE).read_bytes()
    change_file(dialog, 'name=CS:S\nother_path=unrelated.exe\nargs=-game cstrike\n')
    dialog.save()
    assert 'cstrike_win64' in dialog.status.text()
    assert (data / config.GAME_FILE).read_bytes() == old
    with patch.object(QMessageBox, 'question', return_value=answer.Discard):
        dialog.reject()
    s.reload_ini()
    assert s.values()['fps'] == 85 and not w.workspace.dirty and w.workspace.global_options['fps'] == 77
    fields['fps'].setCurrentText('155')
    with patch.object(QMessageBox, 'question', return_value=answer.Cancel):
        assert not w.close() and w.isVisible() and s.pending
    with patch.object(QMessageBox, 'question', return_value=answer.Discard):
        w.close()
    end = time.monotonic() + 15
    while w.isVisible() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert not w.isVisible()


if __name__ == '__main__':
    app = QApplication([])
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    with TemporaryDirectory() as scratch:
        check(Path(scratch))
    print('Studio controls, profile migration, shortcuts, files, backup and project isolation passed')
