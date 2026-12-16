"""Prepare and verify private map assets without launching Counter-Strike: Source."""
import argparse
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if sys.platform == 'linux':
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'build/editor-linux'))

from tricksurf import assets, maps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'rebuild', 'verify', 'clear', 'status'])
    parser.add_argument('maps', nargs='*', metavar='BSP_STEM', help='Default: all catalogued maps')
    parser.add_argument('--root', type=Path, default=assets.CACHE, help='Private asset cache')
    parser.add_argument('--game', type=Path, help='CS:S installation containing cstrike/ and hl2/')
    parser.add_argument('--maps-dir', type=Path, default=maps.MAPS, help='Folder with verified *.bsp.bz2')
    parser.add_argument('--no-download', action='store_true', help='Require BSPSource to already be installed')
    args = parser.parse_args()
    failed = False
    for stem in args.maps or assets.STEMS:
        try:
            if args.action in ('prepare', 'rebuild'):
                info = assets.prepare(stem, root=args.root, game=args.game, maps_dir=args.maps_dir,
                                      download=not args.no_download, rebuild=args.action == 'rebuild')
            elif args.action == 'clear':
                assets.clear(stem, root=args.root)
                print(stem, 'cleared', flush=True)
                continue
            elif args.action == 'verify':
                info = assets.verify(stem, root=args.root)
            else:
                info = assets.status(stem, root=args.root)
            if info:
                print(stem, f"{info['files']} assets ({info['external']} external), "
                      f"{info['bytes'] / 1048576:.1f} MiB, {len(info['missing'])} missing, "
                      f"{len(info['optional_missing'])} optional unavailable", flush=True)
                failed |= bool(info['missing'])
            else:
                print(stem, 'not prepared', flush=True)
        except assets.BSPSourceError as exc:
            print(exc, file=sys.stderr, flush=True)
            return 1
        except (OSError, ValueError, ImportError) as exc:
            print(stem, str(exc), file=sys.stderr, flush=True)
            failed = True
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
