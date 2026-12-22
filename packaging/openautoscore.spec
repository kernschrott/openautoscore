# PyInstaller: python -m PyInstaller packaging/openautoscore.spec   (aus dem Projektordner, siehe build_windows.ps1)
# Erwartet das gebaute Frontend unter scoreboard/frontend/dist.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).parent

hidden = (collect_submodules("uvicorn") + collect_submodules("websockets") + collect_submodules("backend")
          + ["mock_server", "sqlalchemy.dialects.sqlite", "pystray._win32", "comtypes.client"])

a = Analysis(
    [str(root / "packaging" / "launcher.py")],
    pathex=[str(root), str(root / "scoreboard")],
    datas=[(str(root / "scoreboard" / "frontend" / "dist"), "scoreboard/frontend/dist"),
           (str(root / "packaging" / "config.default.toml"), "packaging"),
           (str(root / "logos" / "pyinstaller" / "app.png"), "logos/pyinstaller")],
    hiddenimports=hidden,
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="openautoscore", console=False,  # console=False: kein Konsolenfenster
          icon=str(root / "logos" / "pyinstaller" / "app.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="openautoscore")
