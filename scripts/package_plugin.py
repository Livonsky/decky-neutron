#!/usr/bin/env python3
from pathlib import Path
import json
import shutil
import zipfile

root = Path(__file__).resolve().parents[1]
out = root / "build"
# Keep the directory stable: Decky keys settings and route data by this name.
stage = out / "NeutronNavigator"
if stage.exists(): shutil.rmtree(stage)
stage.mkdir(parents=True)
for name in ("main.py", "plugin.json", "package.json", "README.md", "README.ru.md", "GUIDE.md", "CHANGELOG.md", "CONTRIBUTING.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "FSD_DATA_SOURCES.md", "neutron_navigator", "dist", "bin", "vendor"):
    src = root / name
    if src.is_dir(): shutil.copytree(src, stage / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.map"))
    elif src.exists(): shutil.copy2(src, stage / name)
version = json.loads((root / "package.json").read_text())["version"]
archive = out / f"DeckyNeutron-v{version}.zip"
archive.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
    for path in stage.rglob("*"):
        if path.is_file(): zf.write(path, path.relative_to(out))
print(archive)
