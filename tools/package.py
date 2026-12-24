"""Build a local review archive without touching a Home Assistant installation."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
project = root
version = json.loads(
    (root / "custom_components/echo_unified/manifest.json").read_text()
)["version"]
out = project / f"build/echo-unified-{version}.zip"
out.parent.mkdir(exist_ok=True)
files = sorted((root / "custom_components/echo_unified").rglob("*"))
with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
    for file in files:
        if not file.is_file() or "__pycache__" in file.parts or file.suffix == ".pyc":
            continue
        info = ZipInfo(str(file.relative_to(root)), date_time=(2026, 11, 9, 0, 0, 0))
        info.compress_type = ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        archive.writestr(info, file.read_bytes())
    for name in ("README.md", "NOTICE.md"):
        info = ZipInfo(name, date_time=(2026, 11, 9, 0, 0, 0))
        info.compress_type = ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        archive.writestr(info, (root / name).read_bytes())
print(out)
