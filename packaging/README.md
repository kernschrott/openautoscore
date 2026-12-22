# Windows-Setup bauen

Auf Windows x64, einmalig in PowerShell:

```
winget install -e --id Python.Python.3.12
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Git.Git
winget install -e --id JRSoftware.InnoSetup
```

Dann im Projektordner:

```
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Version 0.1.0
```

Ergebnis: `packaging\Output\openautoscore-setup.exe`. Prüfen: `dist\openautoscore\openautoscore.exe --demo --no-browser` (ohne Kameras) und `dist\openautoscore\openautoscore.exe kameratest` (mit Kameras).

**Stolperstein DirectShow:** MJPG und Bildgröße im Konstruktor von `cv2.VideoCapture` übergeben (`config.win_capture`), nicht per `set()`. Sonst schaltet DirectShow auf YUY2, und von drei Kameras am Hub öffnet nur eine.
