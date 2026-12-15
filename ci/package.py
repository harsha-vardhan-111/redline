"""Build the redistributable skill from tracked Python and Markdown sources."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
(root / "dist").mkdir(exist_ok=True)
with ZipFile(root / "dist/redline.zip", "w") as archive:
    for path in sorted((root / "skills/redline").rglob("*")):
        if path.is_file() and path.suffix in (".md", ".py"):
            entry = ZipInfo(path.relative_to(root / "skills").as_posix())
            entry.external_attr = (0o100755 if path.suffix == ".py" else 0o100644) << 16
            archive.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED)
