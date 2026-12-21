"""Build the Windows app in an isolated environment: python build.py."""

import os
from pathlib import Path
import subprocess
import sys


def main():
    if os.name != 'nt':
        raise RuntimeError('Build this Windows application on Windows.')
    if sys.version_info < (3, 12):
        raise RuntimeError('Python 3.12 or later is required to build the app.')

    project = Path(__file__).resolve().parent
    environment = project / '.venv-build'
    python = environment / 'Scripts' / 'python.exe'

    def run(*command):
        subprocess.run([str(part) for part in command], cwd=project, check=True)

    if not python.exists():
        print('Creating an isolated build environment...', flush=True)
        run(sys.executable, '-m', 'venv', environment)

    print('Installing build dependencies...', flush=True)
    run(python, '-m', 'pip', 'install', '-r', project / 'requirements.txt', 'pyinstaller')
    # Fail early with a useful error if this Python installation lacks Tk support.
    run(python, '-c', 'import tkinter; import PIL; import pillow_heif; import piexif; import pytz')

    print('Building the executable...', flush=True)
    run(
        python, '-m', 'PyInstaller',
        '--clean', '--noconfirm', '--onedir', '--noconsole',
        '--name', 'rename_files',
        '--icon', project / 'file_renamer_icon.ico',
        '--add-data', f'{project / "file_renamer_icon.ico"}{os.pathsep}.',
        '--hidden-import', 'pytz.zoneinfo',
        '--collect-all', 'pillow_heif',
        '--collect-all', 'piexif',
        '--distpath', project / 'dist',
        '--workpath', project / 'build',
        '--specpath', project,
        project / 'rename_files.py',
    )
    executable = project / 'dist' / 'rename_files' / 'rename_files.exe'
    if not executable.is_file():
        raise RuntimeError(f'The build did not produce the expected executable: {executable}')
    print(f'\nBuild complete! Double-click:\n{executable}', flush=True)
    print('Keep the entire dist\\rename_files folder together, including _internal.')
    print('Python is not required to run the built app.')
    print('For video capture dates, ffprobe (from FFmpeg) must be installed and on PATH.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f'\nBuild failed: {error}', file=sys.stderr)
        sys.exit(1)
