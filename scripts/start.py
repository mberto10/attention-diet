#!/usr/bin/env python3
"""Bootstrap the plugin's private runtime, then run the preset command."""
import os
from pathlib import Path
import subprocess
import sys
import venv


def main():
    if sys.version_info < (3, 10):
        sys.exit('Attention Diet needs Python 3.10 or later.')
    scripts = Path(__file__).resolve().parent
    env = Path.home() / '.cache/attention-diet-venv'
    python = env / 'bin/python'
    requirements = scripts.parent / 'requirements.txt'
    marker = env / '.attention-requirements'
    if not python.is_file():
        venv.create(env, with_pip=True)
        marker.unlink(missing_ok=True)
    if not marker.exists() or marker.read_bytes() != requirements.read_bytes():
        subprocess.run([python, '-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', requirements],
                       check=True, stdout=sys.stderr)
        marker.write_bytes(requirements.read_bytes())
    os.execv(python, [str(python), str(scripts / 'presets.py'), *sys.argv[1:]])


if __name__ == '__main__':
    main()
