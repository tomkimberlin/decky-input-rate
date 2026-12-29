"""Build a reproducible install ZIP from the verified runtime files only."""
import json
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
FILES = ("plugin.json", "package.json", "main.py", "dist/index.js",
         "README.md", "THIRD_PARTY.md", "LICENSE", "licenses/decky-api-LGPL-2.1.txt")


def package():
    info = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    name = info["name"]
    output = ROOT / f"{name}.zip"
    # Leave the previous artifact intact if a build is missing or interrupted.
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        staged = Path(temp) / output.name
        with zipfile.ZipFile(staged, "w") as archive:
            for file in FILES:
                data = (ROOT / file).read_bytes()
                if not data:
                    raise ValueError(f"Empty file {file}")
                entry = zipfile.ZipInfo(f"{name}/{file}", (2026, 1, 1, 0, 0, 0))
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(staged) as archive:
            if archive.testzip() is not None:
                raise ValueError("Archive integrity check failed")
        staged.replace(output)
    print(output.name)


if __name__ == "__main__":
    package()
