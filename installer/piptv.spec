# PyInstaller recipe for the installed program. Run by tools/build_installer.py (not by hand):
# it makes the folder dist/PipTV with PipTV.exe (the window, no terminal) and piptv-cli.exe (the command line).
#
# Only what Python imports goes through here. The TV app (roku-app), ffmpeg and the licence texts are copied
# next to PipTV.exe by the build script afterwards: that is where piptv/paths.py looks for them.
import glob
import os
import sys

from PyInstaller.utils.win32 import versioninfo as vi

ROOT = os.path.dirname(SPECPATH)                    # noqa: F821 - SPECPATH is given by PyInstaller (this folder)
sys.path.insert(0, ROOT)
import piptv  # noqa: E402

VERSION = piptv.__version__
NUMBERS = tuple(int(part) if part.isdigit() else 0 for part in (VERSION.split('.') + ['0'] * 4)[:4])


def version_resource(file_name: str, description: str) -> vi.VSVersionInfo:
    """What Windows shows in the file's Properties > Details."""
    strings = [vi.StringStruct('CompanyName', 'PipTV (open source)'),
               vi.StringStruct('FileDescription', description),
               vi.StringStruct('FileVersion', VERSION),
               vi.StringStruct('InternalName', os.path.splitext(file_name)[0]),
               vi.StringStruct('LegalCopyright', 'GNU General Public License v3 or later'),
               vi.StringStruct('OriginalFilename', file_name),
               vi.StringStruct('ProductName', 'PipTV'),
               vi.StringStruct('ProductVersion', VERSION)]
    return vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS, mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1,
                             subtype=0x0, date=(0, 0)),
        kids=[vi.StringFileInfo([vi.StringTable('040904B0', strings)]),
              vi.VarFileInfo([vi.VarStruct('Translation', [0x0409, 1200])])])


ui = sorted(glob.glob(os.path.join(ROOT, 'piptv', 'app', 'ui', '*.*')))
if not any(os.path.basename(f) == 'index.html' for f in ui):
    raise SystemExit('piptv/app/ui/index.html is missing: the window would have no page')

analysis = Analysis(                                # noqa: F821
    [os.path.join(SPECPATH, 'launcher.py')],        # noqa: F821
    pathex=[ROOT],
    datas=[(f, 'piptv/app/ui') for f in ui],        # control.py looks for the page next to itself
    hiddenimports=[],
    # Things PipTV never uses. PyInstaller follows every "import" it can see, and the libraries of the window
    # mention many optional ones: without this list, whatever happens to be installed on the computer that
    # builds would go inside (and would need its licence looked at).
    excludes=[
        'tkinter', '_tkinter', 'unittest', 'pydoc_data', 'test', 'lib2to3', 'numpy', 'pytest',
        'PIL.ImageTk', 'PIL.ImageQt', 'PIL._tkinter_finder', 'PIL._imagingtk',
        # pywebview: the other systems' windows, and the certificate maker of its HTTPS mode (not used)
        'webview.platforms.android', 'webview.platforms.cocoa', 'webview.platforms.gtk', 'webview.platforms.qt',
        'webview.platforms.cef', 'cryptography', 'bcrypt',
        # bottle (inside pywebview): template engines, JSON libraries and web servers it can use if present
        'jinja2', 'mako', 'markupsafe', 'Cheetah', 'ujson', 'simplejson', 'cherrypy', 'cheroot', 'paste', 'gevent',
        'eventlet', 'tornado', 'twisted', 'waitress', 'gunicorn', 'meinheld', 'bjoern', 'uvloop', 'aiohttp_wsgi',
        'diesel', 'fapws', 'flup',
        # cffi (inside pythonnet's loader) can compile C code with these; loading .NET does not
        'setuptools', 'pkg_resources', 'distutils', '_distutils_hack', 'pyparsing', 'packaging',
        'importlib_metadata', 'win32com', 'pythoncom', 'pywintypes', 'win32api', 'win32con', 'win32ui', 'pywin',
    ],
    noarchive=False,
)
pyz = PYZ(analysis.pure)                            # noqa: F821
icon = os.path.join(ROOT, 'assets', 'piptv.ico')


def program(name: str, console: bool, description: str):
    return EXE(pyz, analysis.scripts, [], exclude_binaries=True, name=name, console=console, icon=icon,  # noqa: F821
               version=version_resource(name + '.exe', description), upx=False, debug=False,
               bootloader_ignore_signals=False, strip=False)


COLLECT(                                            # noqa: F821
    program('PipTV', False, 'PipTV'),
    program('piptv-cli', True, 'PipTV (command line)'),
    analysis.binaries, analysis.datas, name='PipTV', upx=False, strip=False,
)
