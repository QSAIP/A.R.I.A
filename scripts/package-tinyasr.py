#!/usr/bin/env python3
"""Package existing local A.R.I.A and TinyASR artifacts without downloading anything."""
import argparse
import ctypes
import hashlib
import json
import platform
import re
import shutil
import subprocess
from pathlib import Path
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def glibc_requirement(paths):
    if sys.platform != "linux" or not shutil.which("readelf"):
        return None
    versions = []
    for path in paths:
        result = subprocess.run(["readelf", "--version-info", str(path)],
                                capture_output=True, text=True, check=True)
        versions.extend(tuple(map(int, v.split(".")))
                        for v in re.findall(r"GLIBC_(\d+(?:\.\d+)+)", result.stdout))
    return ".".join(map(str, max(versions))) if versions else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-only", action="store_true",
                        help="Package only the Python SDK and TinyASR native library")
    parser.add_argument("--languages", nargs="+", choices=["en", "fa", "de"], default=["en", "fa", "de"])
    parser.add_argument("--sdk-library", type=Path)
    parser.add_argument("--tiny-library", type=Path)
    parser.add_argument("--models-dir", type=Path, default=ROOT / ".aria/tinyasr/models")
    parser.add_argument("--tiny-license", type=Path, default=ROOT / ".aria/tinyasr/source/LICENSE")
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".aria/exports/aria-tinyasr")
    args = parser.parse_args()
    if sys.platform not in ("linux", "darwin"):
        parser.error("Build this bundle on Linux or macOS")
    ext = ".dylib" if sys.platform == "darwin" else ".so"
    sdk = args.sdk_library or ROOT / "target/release" / ("libaria" + ext)
    tiny = args.tiny_library or ROOT / ".aria/tinyasr/source/target/release" / ("libtinyasr" + ext)
    out = args.output_dir.resolve()
    archive = out.with_name(out.name + ".tar.gz")
    if out.exists() or archive.exists():
        parser.error(f"Output already exists. Choose a new --output-dir: {out}")
    packs = []
    if set(args.languages) & {"en", "fa"}:
        packs.append("en-fa.tzf")
    if "de" in args.languages:
        packs.append("fr-de.tzf")
    required = ([sdk] if not args.python_only else []) + [tiny, args.tiny_license, ROOT / "LICENSE",
                args.models_dir / "silero_vad.onnx"] + [args.models_dir / p for p in packs]
    for path in required:
        if not path.is_file():
            parser.error(f"Missing file: {path}")
    try:
        if not args.python_only:
            aria = ctypes.CDLL(str(sdk.resolve()))
            getattr(aria, "aria_create_with_worker")
        native = ctypes.CDLL(str(tiny.resolve()))
        native.tinyasr_version.restype = ctypes.c_uint32
        if native.tinyasr_version() != 10:
            parser.error("TinyASR C API version 10 required")
    except (OSError, AttributeError) as exc:
        parser.error(f"Cannot load libraries: {exc}. Rebuild A.R.I.A with cargo build --release.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        bundle = Path(tmp) / out.name
        def copy(src, dest):
            target = bundle / dest
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
        if not args.python_only:
            copy(sdk, "lib/libaria" + ext)
        copy(tiny, "lib/libtinyasr" + ext)
        for pack in packs:
            copy(args.models_dir / pack, "models/" + pack)
        copy(args.models_dir / "silero_vad.onnx", "models/silero_vad.onnx")
        copy(ROOT / ("packaging/tinyasr/python_aria.py" if args.python_only
                     else "bindings/python/aria/__init__.py"), "python/aria/__init__.py")
        copy(ROOT / "workers/audio_io.py", "runtime/audio_io.py")
        copy(ROOT / "workers/tinyasr_backend.py", "runtime/tinyasr_backend.py")
        copy(ROOT / "packaging/tinyasr/worker.py", "runtime/worker.py")
        copy(ROOT / "packaging/tinyasr/env.sh", "env.sh")
        copy(ROOT / ("packaging/tinyasr/PYTHON-INTEGRATION.md" if args.python_only
                     else "packaging/tinyasr/INTEGRATION.md"), "INTEGRATION.md")
        copy(ROOT / "packaging/tinyasr/verify.py", "verify.py")
        if not args.python_only:
            copy(ROOT / "include/aria/aria.h", "include/aria/aria.h")
            copy(ROOT / "bindings/cpp/include/aria/engine.hpp", "include/aria/engine.hpp")
            go = bundle / "bindings/go/aria/aria.go"
            copy(ROOT / "bindings/go/aria/aria.go", "bindings/go/aria/aria.go")
            go.write_text(go.read_text().replace("${SRCDIR}/../../../target/release", "${SRCDIR}/../../../lib"))
            copy(ROOT / "bindings/go/go.mod", "bindings/go/go.mod")
        copy(ROOT / "LICENSE", "licenses/ARIA-MIT.txt")
        copy(args.tiny_license, "licenses/TinyASR-APACHE-2.0.txt")
        version = re.search(r'^version = "([^"]+)"', (ROOT / "crates/aria/Cargo.toml").read_text(), re.M).group(1)
        manifest = {
            "format": 1, "sdk_version": version, "platform": sys.platform, "architecture": platform.machine(),
            "sdk": "python" if args.python_only else "multilanguage",
            "glibc_required": glibc_requirement([tiny] if args.python_only else [sdk, tiny]),
            "requested_languages": args.languages, "model_packs": packs,
            "files": {str(p.relative_to(bundle)): digest(p) for p in sorted(bundle.rglob("*")) if p.is_file()},
        }
        (bundle / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        bundle.rename(out)
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(out, arcname=out.name)
    print(f"Directory: {out}\nArchive:   {archive}")


if __name__ == "__main__":
    main()
