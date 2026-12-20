# -*- coding: utf-8 -*-
"""Package the Windows executable and write checksums into dist/."""
import hashlib
from pathlib import Path
import zipfile

BASE = Path(__file__).resolve().parent
NAME = "ClippyPet-v0.2.7"


def main():
    source = BASE / "dist" / (NAME + ".exe")
    archive = source.with_name(NAME + "-windows.zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        bundle.write(source, source.name)
    lines = [hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name
             for path in (source, archive)]
    source.with_name("SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    print(archive)
    print("ZIP MiB:", round(archive.stat().st_size / 1048576, 2))


if __name__ == "__main__":
    main()
