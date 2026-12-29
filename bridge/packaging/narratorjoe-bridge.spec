# PyInstaller spec: builds the player-ready bridge (no Python needed on the player's machine).
# Run it through build_bundle.py, which also tests and zips the result.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

BRIDGE = Path(SPECPATH).parent

datas = [
    (str(BRIDGE.parent / "LICENSE"), "."),
    (str(BRIDGE / "packaging" / "THIRD_PARTY_NOTICES.md"), "."),
]
for package in ("kokoro_onnx", "espeakng_loader", "phonemizer"):
    datas += collect_data_files(package)
# Only the phoneme data: the other Piper folders are training code and other languages' lexicons
datas += collect_data_files("piper_tts", includes=["espeak-ng-data/**"])

a = Analysis(
    [str(BRIDGE / "narrator_bridge" / "__main__.py")],
    pathex=[str(BRIDGE)],
    datas=datas,
    binaries=collect_dynamic_libs("espeakng_loader"),
    hiddenimports=["google.genai", "kokoro_onnx", "onnxruntime", "piper_tts", "piper", "soundfile", "sounddevice"],
    excludes=["tkinter", "matplotlib", "IPython", "PIL", "pytest", "torch", "scipy", "pandas", "piper_tts.train"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="narratorjoe-bridge",
    console=False,  # No terminal window over the game
    disable_windowed_traceback=True,
    upx=False,  # Compressed executables trip antivirus heuristics
)
# A folder build starts in ~1s; a one-file build would unpack itself to %TEMP% on every launch
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="narratorjoe-bridge")
