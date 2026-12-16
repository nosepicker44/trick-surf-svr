"""Exercise the offline mode selector, setup actions and asynchronous fallback."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from tricksurf import assets, core
from tricksurf.ui import pages
from tricksurf.ui.app import Editor
from tricksurf.ui.offline import OfflineAssets

app = QApplication([])


def wait(predicate):
    deadline = time.monotonic()+25
    while not predicate():
        app.processEvents()
        time.sleep(.005)
        assert time.monotonic() < deadline, 'Offline operation timed out'


with TemporaryDirectory() as tmp:
    pages.SETTINGS = Path(tmp) / 'ui.json'
    w = Editor()
    w.show()
    w.session.choose_start(False)
    assert w.workspace.load(core.ROOT / 'examples/playlist.txt')
    wait(lambda: not w.playlist.loading)
    assert w.map_mode.currentText() == 'Textured'
    assert not w.session.job and not w.offline.active
    w.map_mode.setCurrentText('Route')
    assert w.view.overhead
    w.map_mode.setCurrentText('Sketch')
    assert not w.view.overhead
    d = OfflineAssets(w)
    assert d.table.rowCount() == len(core.CATALOG)
    with patch.object(assets, 'prepare', side_effect=assets.BSPSourceError('Download failed')) as prepare:
        d.run('prepare')
        wait(lambda: not d.busy and not w.playlist.loading)
        assert prepare.call_count == 1 and 'Download failed' in d.info.text()
    with patch.object(assets, 'verify', return_value={}) as verify:
        d.run('verify')
        wait(lambda: not d.busy)
        assert verify.call_count == len(core.CATALOG)
    d.reject()
    w.close()
    wait(lambda: not w.isVisible())
print('Offline setup, route, preview fallback and installer retry checks passed')
