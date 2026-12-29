"""Package the built plugin, excluding dependencies, tests and machine state."""
from pathlib import Path
import json
import zipfile

root = Path(__file__).resolve().parent
package = json.loads((root / "package.json").read_text())
name = package["name"]
output = root / f"{name}-{package['version']}.zip"
with zipfile.ZipFile(output, "w") as archive:
    for file in ("plugin.json", "package.json", "main.py", "dist/index.js",
                 "README.md", "THIRD_PARTY.md", "LICENSE-decky-api.txt"):
        entry = zipfile.ZipInfo(f"{name}/{file}", (2026, 1, 1, 0, 0, 0))
        entry.external_attr = 0o100644 << 16
        archive.writestr(entry, (root / file).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
print(output.name)
