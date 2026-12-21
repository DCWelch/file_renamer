"""Build the Windows app in an isolated environment: python scripts/build.py."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--desktop-shortcut', action='store_true',
                        help='Create or update a File Renamer shortcut on your Desktop.')
    args = parser.parse_args()
    if os.name != 'nt':
        raise RuntimeError('Build this Windows application on Windows.')
    if sys.version_info < (3, 12):
        raise RuntimeError('Python 3.12 or later is required to build the app.')

    project = Path(__file__).resolve().parent.parent
    environment = project / '.venv-build'
    python = environment / 'Scripts' / 'python.exe'
    build_env = os.environ.copy()

    def run(*command):
        subprocess.run([str(part) for part in command], cwd=project, env=build_env, check=True)

    if not python.exists():
        print('Creating an isolated build environment...', flush=True)
        run(sys.executable, '-m', 'venv', environment)

    # A double-click launch does not activate Conda. Discover the installation
    # used by the build venv, which may differ from the Python running this script.
    result = subprocess.run([
        str(python), '-c',
        'import json, sys; print(json.dumps([sys.prefix, sys.base_prefix]))',
    ], cwd=project, env=build_env, check=True, capture_output=True, text=True)
    search_directories = []
    for prefix in json.loads(result.stdout):
        for relative in ('Library/bin', 'DLLs', ''):
            directory = Path(prefix) / relative
            if directory.is_dir() and str(directory) not in search_directories:
                search_directories.append(str(directory))
    # Scope this to build subprocesses; do not change the user's system PATH.
    build_env['PATH'] = os.pathsep.join(search_directories + [build_env.get('PATH', '')])

    print('Installing build dependencies...', flush=True)
    run(python, '-m', 'pip', 'install', '-r', project / 'scripts' / 'requirements.txt', 'pyinstaller')
    # Fail early with a useful error if this Python installation lacks Tk support.
    run(python, '-c', 'import tkinter; import PIL; import pillow_heif; import piexif; import pytz')

    # Conda-based virtual environments can find Tcl/Tk on the builder's PATH
    # without PyInstaller including those DLLs in the executable.
    result = subprocess.run([
        str(python), '-c',
        'import json; from PyInstaller.utils.hooks.tcl_tk import tcltk_info; '
        'print(json.dumps([tcltk_info.tcl_shared_library, tcltk_info.tk_shared_library]))',
    ], cwd=project, env=build_env, check=True, capture_output=True, text=True)
    tk_libraries = json.loads(result.stdout)
    if len(tk_libraries) != 2 or any(not path or not Path(path).is_file() for path in tk_libraries):
        raise RuntimeError('Could not locate the Tcl/Tk DLLs in the build Python installation. '
                           f'Searched: {os.pathsep.join(search_directories)}. '
                           'Check that this Python installation includes Tcl/Tk support.')
    tk_arguments = []
    for path in tk_libraries:
        tk_arguments.extend(['--add-binary', f'{path}{os.pathsep}.'])

    print('Building the executable...', flush=True)
    run(
        python, '-m', 'PyInstaller',
        '--clean', '--noconfirm', '--onefile', '--noconsole',
        '--name', 'rename_files',
        '--icon', project / 'assets' / 'file_renamer_icon.ico',
        '--add-data', f'{project / "assets" / "file_renamer_icon.ico"}{os.pathsep}.',
        '--hidden-import', 'pytz.zoneinfo',
        '--collect-all', 'pillow_heif',
        '--collect-all', 'piexif',
        *tk_arguments,
        '--distpath', project,
        '--workpath', project / 'build',
        '--specpath', project / 'build',
        project / 'src' / 'rename_files.py',
    )
    executable = project / 'rename_files.exe'
    if not executable.is_file():
        raise RuntimeError(f'The build did not produce the expected executable: {executable}')
    print(f'\nBuild complete! Double-click:\n{executable}', flush=True)
    print('This is a standalone executable; Python and an _internal folder are not required.')
    print('For video capture dates, ffprobe (from FFmpeg) must be installed and on PATH.')
    if args.desktop_shortcut:
        run('powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', project / 'scripts' / 'create_shortcut.ps1', '-ExecutablePath', executable)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f'\nBuild failed: {error}', file=sys.stderr)
        sys.exit(1)
