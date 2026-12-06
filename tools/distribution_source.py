"""Archive the build inputs, including the active local patch series."""
import os
from pathlib import Path
import subprocess
import tempfile


def archive_source(root, destination):
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(scratch) / 'index'))

        def git(*args):
            return subprocess.check_output(['git', *args], cwd=root, env=env)

        git('read-tree', 'HEAD')
        git('add', '-u', '--', 'patches', 'tools', 'src', 'third_party', '.gitattributes', 'README.md',
            'CHROMIUM_REVISION')
        patches = []
        for series in ('series', 'macos-series'):
            for entry in (root / 'patches' / series).read_text().splitlines():
                entry = entry.strip()
                if entry and not entry.startswith('#'):
                    if Path(entry).name != entry:
                        raise ValueError(f'Invalid patch name in {series}: {entry}')
                    patches.append('patches/' + entry)
        git('add', '--', *patches, 'src/branding/browsr.png', 'src/branding/browsr.ico',
            'tools/prepare_product_art.py', 'tools/distribution_source.py')
        tree = git('write-tree').decode().strip()
        git('archive', '--format=zip', '--output', str(destination.resolve()), tree)
