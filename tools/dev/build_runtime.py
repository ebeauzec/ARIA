"""Build runtime/win-x64: the Python interpreter and the compiled packages AutoTAM uses, so a fresh Windows machine runs it with nothing installed.

    python tools/dev/build_runtime.py            download and unpack (needs internet, needs pip on the machine that builds)
    python tools/dev/build_runtime.py --check    only report what is there

It takes the official embeddable Python (python.org, redistributable under the Python licence) and the Windows wheels of the packages in requirements.txt
(except pywebview, which only the desktop window needs; the desktop build bundles it). Wheels are unpacked into the interpreter's Lib/site-packages.
start_dashboard.bat uses runtime/win-x64/python/python.exe when it exists. Re-run this when requirements.txt or the Python version changes.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
PY_VERSION = '3.12.10'                    # keep equal to the version the wheels are chosen for (cp312)
PY_TAG = '312'
OUT = os.path.join(ROOT, 'runtime', 'win-x64')
PYDIR = os.path.join(OUT, 'python')
SITE = os.path.join(PYDIR, 'Lib', 'site-packages')
URL = f'https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip'
SKIP = ('pywebview', 'graphql-core')      # graphql-core is pure Python and already ships in vendor/


def requirements():
    out = []
    for line in open(os.path.join(ROOT, 'requirements.txt'), encoding='utf-8'):
        line = line.split('#')[0].strip()
        if line and not any(line.lower().startswith(s) for s in SKIP):
            out.append(line)
    return out


def check():
    exe = os.path.join(PYDIR, 'python.exe')
    print('interpreter:', 'present' if os.path.exists(exe) else 'MISSING', exe)
    print('packages   :', sorted(d for d in os.listdir(SITE) if d.endswith('.dist-info')) if os.path.isdir(SITE) else 'MISSING')
    return 0 if os.path.exists(exe) and os.path.isdir(SITE) else 1


def build():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(PYDIR)
    tmp = tempfile.mkdtemp()
    try:
        z = os.path.join(tmp, 'python.zip')
        print('downloading', URL)
        with urllib.request.urlopen(URL, timeout=180) as r, open(z, 'wb') as f:
            shutil.copyfileobj(r, f)
        zipfile.ZipFile(z).extractall(PYDIR)
        req = os.path.join(tmp, 'req.txt')
        open(req, 'w').write('\n'.join(requirements()) + '\n')
        whl = os.path.join(tmp, 'wheels')
        subprocess.check_call([sys.executable, '-m', 'pip', 'download', '-r', req, '--platform', 'win_amd64', '--python-version', '3.12', '--implementation', 'cp',
                               '--only-binary=:all:', '-d', whl, '-q', '--disable-pip-version-check'])
        os.makedirs(SITE, exist_ok=True)
        for w in sorted(os.listdir(whl)):
            if w.lower().startswith('graphql_core'):
                continue
            zipfile.ZipFile(os.path.join(whl, w)).extractall(SITE)
            print('  unpacked', w)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # the embeddable interpreter reads only this file for its search path: add the packages and the AutoTAM folder (three levels up; the embeddable interpreter does not add the script's folder by itself)
    pth = os.path.join(PYDIR, f'python{PY_TAG}._pth')
    open(pth, 'w', newline='\n').write(f'python{PY_TAG}.zip\n.\nLib\\site-packages\n..\\..\\..\nimport site\n')
    # licence text of the interpreter stays beside it (LICENSE.txt is in the zip); record where everything came from
    open(os.path.join(OUT, 'README.txt'), 'w', newline='\n').write(
        f'Python {PY_VERSION} embeddable distribution (python.org, Python Software Foundation licence, see python/LICENSE.txt)\n'
        'plus the Windows wheels of the packages in requirements.txt, unpacked into python/Lib/site-packages.\n'
        'Rebuilt by tools/dev/build_runtime.py. Nothing here is edited by hand.\n')
    return check()


if __name__ == '__main__':
    sys.exit(check() if '--check' in sys.argv else build())
