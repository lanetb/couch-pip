"""Package the Decky installer from the checked-out source and built frontend."""
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
version = json.loads((root / "package.json").read_text())["version"]
out = root / f"Couch-Air-{version}.zip"
paths = ("LICENSE README.md THIRD_PARTY_NOTICES.md build.mjs dist/index.js "
         "main.py mirror.py package*.json plugin.json setup-receiver.sh "
         "src/* test_*.py tsconfig*.json types/* vendor/*").split()
with ZipFile(out, "w", ZIP_DEFLATED) as archive:
    for pattern in paths:
        matches = sorted(root.glob(pattern))
        if not matches:
            raise FileNotFoundError(pattern)
        for path in matches:
            if path.is_file():
                archive.write(path, "couch-air/" + path.relative_to(root).as_posix())
print(out.name)
