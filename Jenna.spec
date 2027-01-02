# PyInstaller onedir build. Runtime files are intentionally placed beside Jenna.exe
# because jenna_config.ROOT and all user-data paths are relative to sys.executable.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve()
datas = [(str(ROOT / "JennaIcon.jpg"), ".")]
binaries = []
hiddenimports = [
    "silero_stress",
    "vosk",
    "sounddevice",
    "_sounddevice",
    "faster_whisper",
    "ctranslate2",
    "numpy",
    "pypdf",
    "torch",
]

# collect_all captures package data and native DLLs that static analysis can miss.
for package in ("torch", "silero_stress", "vosk", "sounddevice", "faster_whisper", "ctranslate2", "numpy", "pypdf"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

a = Analysis(
    [str(ROOT / "Jenna.pyw")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "IPython", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Jenna",
    icon=str(ROOT / "Jenna.ico"),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    contents_directory="_internal",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Jenna",
    icon=str(ROOT / "Jenna.ico"),
)
