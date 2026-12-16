"""Build the native preview and stage the private Windows Python/Qt runtime."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
INPUTS = {
    'av-16.1.0-cp314-cp314-win_amd64.whl': '53585986fd431cd436f290fba662cfb44d9494fbc2949a183de00acc5b33fa88',
    'numpy-2.5.5-cp314-cp314-win_amd64.whl': '20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710',
    'srctools-2.7.0-cp314-cp314-win_amd64.whl': 'faa4372ac172840d30475f47ed6e611d0d68f6240a4dec0a1c8d845b3b8b1995',
    'attrs-26.1.0-py3-none-any.whl': 'c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309',
    'typing_extensions-4.16.0-py3-none-any.whl': '481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8',
    'useful_types-0.2.1-py3-none-any.whl': '0dca32763d7271b5c8c7c395c44c10d09dba47a41aec97dcb085041ad096e0e9',
    'python.zip': '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964',
    'pyside6_essentials-6.10.2-cp39-abi3-win_amd64.whl': '0741018c2b6395038cad4c41775cfae3f13a409e87995ac9f7d89e5b1fb6b22a',
    'shiboken6-6.10.2-cp39-abi3-win_amd64.whl': '10f3c8c5e1b8bee779346f21c10dbc14cff068f0b0b4e62420c82a6bf36ac2e7',
    'zlib.tar.gz': 'bb329a0a2cd0274d05519d61c667c062e06990d72e125ee2dfa8de64f0119d16',
}
SOURCES = ['src/editor/preview.cpp', 'src/editor/scene.cpp', 'deps/json11/json11.cpp']
QT = {'PySide6/' + name for name in (
    'Qt6OpenGL.dll', 'QtOpenGL.pyd', 'Qt6Core.dll', 'Qt6Gui.dll', 'Qt6Widgets.dll', 'QtCore.pyd', 'QtGui.pyd', 'QtWidgets.pyd',
    'pyside6.abi3.dll', 'plugins/platforms/qwindows.dll', 'plugins/styles/qmodernwindowsstyle.dll',
    '__init__.py', '_config.py', '_git_pyside_version.py')}


def build(inputs):
    for name, digest in INPUTS.items():
        with (inputs / name).open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != digest:
                raise ValueError(f'Unexpected SHA-256 for {name}')
    prefix = '' if os.name == 'nt' else 'x86_64-w64-mingw32-'
    output = ROOT / 'bin'
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        with tarfile.open(inputs / 'zlib.tar.gz') as f:
            f.extractall(work, filter='data')
        z = Path(work) / 'zlib-1.3.2'
        subprocess.run([prefix+'gcc', '-O2', '-c', 'inflate.c', 'inftrees.c', 'inffast.c',
                        'adler32.c', 'crc32.c', 'zutil.c'], cwd=z, check=True)
        cpp = [prefix+'g++', '-std=c++17', '-O3', '-s', '-static', '-Wl,--no-insert-timestamp']
        subprocess.run([*cpp, '-shared', '-I', z, *SOURCES, *sorted(z.glob('*.o')),
                        '-o', output / 'svr_preview64.dll'], cwd=ROOT, check=True)
        subprocess.run([*cpp, '-municode', '-mwindows', 'src/editor/start.cpp', '-o', output / 'Edit-Replays.exe'],
                       cwd=ROOT, check=True)
    stage = ROOT / 'build/editor'
    stage.mkdir(parents=True, exist_ok=True)
    inventory = []
    for name in INPUTS:
        if name.endswith('gz'):
            continue
        with zipfile.ZipFile(inputs / name) as z:
            for item in z.namelist():
                if item.endswith(('/', '.lib')):
                    continue
                if not name.startswith(('pyside6_', 'shiboken6-')) or item in QT or (
                        item.startswith('shiboken6/') and item.endswith(('.py', '.pyd', '.dll'))):
                    z.extract(item, stage)
                    inventory.append(item)
    (stage / 'python314._pth').write_bytes(b'python314.zip\r\n.\r\n..\r\n')
    (ROOT / 'build/editor-files.txt').write_text('\n'.join(sorted(inventory))+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--linux', action='store_true', help='Build the native Linux preview for a source checkout')
    parser.add_argument('--inputs', type=Path, default=ROOT / 'build/editor-inputs')
    args = parser.parse_args()
    if args.linux:
        (ROOT / 'build').mkdir(exist_ok=True)
        subprocess.run(['g++', '-std=c++17', '-O3', '-shared', '-fPIC', *SOURCES, '-lz',
                        '-o', 'build/libsvr_preview.so'], cwd=ROOT, check=True)
    else:
        build(args.inputs.resolve())
