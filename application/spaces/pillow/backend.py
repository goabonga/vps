# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Makes the wheel of Pillow with its correction: the published one, but for one library.

The published wheel brings its own jpeg, webp, freetype and the others, up to date: they stay. Only
`_imagingmath`, which uses none of them, is compiled again from the published source and the patch.
It needs `patch` and a C compiler, and runs with nothing but the standard library.
"""

import base64
import hashlib
import io
import platform
import shlex
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PATCH = HERE / "CVE-2026-137940.patch"
RELEASE, VERSION = "13.0.0", "13.0.0+cve.2026.137940"
FILES = "https://files.pythonhosted.org/packages/"
# From uv.lock of the release: where, and the SHA-256.
SOURCE = (
    "ce/a4/9cc30690a394a8305e8be4c9036aa16d0dfddadd09079860b582f562496d/pillow-13.0.0.tar.gz",
    "cdcd1ba258178f7356d74170c9a81ba4eab6a5d55748bc402a5a2a6fe6be3510",
)
WHEELS = {
    ("Linux", "x86_64"): (
        "ef/fe/f5cdaa2d1c4086e757430f368c271a58ee29cfe7378e7ae7b9d964015c25/pillow-13.0.0-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
        "5f56499c1a74d2b862beb0c33b8016f99d095858455df9d21583bbbc1c15b582",
    ),
    ("Linux", "aarch64"): (
        "fb/3c/cd0770e96d20bfd990db024bcbd43897ff3e88da1f4782cf90ea231b1d4f/pillow-13.0.0-cp313-cp313-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl",
        "19b66ca0a4d25cc0200b381ce824c7ea090db61427315e73cfb05dbf1b35c369",
    ),
    ("Darwin", "arm64"): (
        "98/c8/ccede3dcc4f274b80fb49199eed1ef34ba05566c8b71976b9d1f111da2e3/pillow-13.0.0-cp313-cp313-macosx_11_0_arm64.whl",
        "f11a3c1358bb3c68012a7b1f41b223c3db9f7bfde90b481df028cfe1c3363313",
    ),
}


def download(path: str, sha256: str) -> bytes:
    with urllib.request.urlopen(FILES + path, timeout=120) as answer:  # noqa: S310 - https
        content: bytes = answer.read()
    if hashlib.sha256(content).hexdigest() != sha256:
        raise RuntimeError(f"{path} is not the file that was expected")
    return content


def compiled(folder: Path) -> bytes:
    """The library `_imagingmath`, from the source and the patch."""
    with tarfile.open(fileobj=io.BytesIO(download(*SOURCE))) as archive:
        archive.extractall(folder, filter="data")
    source = folder / f"pillow-{RELEASE}"
    # Without fuzz: a patch that does not fit exactly must stop everything.
    with PATCH.open("rb") as patch:
        command = ["patch", "--strip=1", "--fuzz=0", "--batch", "--forward"]
        subprocess.run(command, cwd=source, stdin=patch, check=True)  # noqa: S603
    library = folder / "library.so"
    settings = sysconfig.get_config_vars("LDSHARED", "CCSHARED")
    linker, position = (shlex.split(str(one or "")) for one in settings)
    command = [*linker, *position, "-O2", "-DNDEBUG"]
    command += [
        f"-I{sysconfig.get_path('include')}",
        str(source / "src/_imagingmath.c"),
    ]
    subprocess.run([*command, "-lm", "-o", str(library)], check=True)  # noqa: S603
    return library.read_bytes()


def build_wheel(
    wheel_directory: str,
    config_settings: dict[str, Any] | None = None,
    metadata_directory: str | None = None,
) -> str:
    machine = platform.system(), platform.machine()
    if machine not in WHEELS or sys.version_info[:2] != (3, 13):
        raise RuntimeError(f"no wheel is listed here for {machine}, Python 3.13")
    path, sha256 = WHEELS[machine]
    before, after = f"pillow-{RELEASE}", f"pillow-{VERSION}"
    name = path.rpartition("/")[2].replace(before, after)
    with tempfile.TemporaryDirectory() as folder:
        library = compiled(Path(folder))
    record: list[str] = []
    replaced = 0
    with (
        zipfile.ZipFile(io.BytesIO(download(path, sha256))) as old,
        zipfile.ZipFile(Path(wheel_directory, name), "w", zipfile.ZIP_DEFLATED) as new,
    ):
        for item in old.infolist():
            content = old.read(item)
            item.filename = item.filename.replace(
                f"{before}.dist-info", f"{after}.dist-info"
            )
            if item.filename.startswith("PIL/_imagingmath.cpython"):
                content, replaced = library, replaced + 1
            elif item.filename == f"{after}.dist-info/METADATA":
                line = f"\nVersion: {RELEASE}\n".encode()
                if content.count(line) != 1:
                    raise RuntimeError("the version is not where it was expected")
                content = content.replace(line, f"\nVersion: {VERSION}\n".encode())
            elif item.filename == f"{after}.dist-info/RECORD":
                continue
            digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest())
            record.append(
                f"{item.filename},sha256={digest.decode().rstrip('=')},{len(content)}"
            )
            new.writestr(item, content)
        if replaced != 1:
            raise RuntimeError("the library is not where it was expected")
        record.append(f"{after}.dist-info/RECORD,,")
        new.writestr(f"{after}.dist-info/RECORD", "\n".join(record) + "\n")
    return name
