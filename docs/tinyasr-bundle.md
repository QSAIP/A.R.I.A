# Portable TinyASR bundle

Use the bundle when an application needs only speech recognition. It contains A.R.I.A's native library, TinyASR, selected model packs, a standard-library Python worker and language bindings. No Kokoro, PyTorch or pip packages are included.

## Build on the laptop

From the A.R.I.A repository root:

```bash
cargo build --release --locked
./scripts/setup-tinyasr.sh  # only needed if TinyASR and models are not already built
# For a Python application, use the smallest bundle:
python3 scripts/package-tinyasr.py --python-only --languages en fa de
```

For C, C++, Go or Rust, omit `--python-only` to include the A.R.I.A native library and C ABI bindings. The Python-only bundle uses TinyASR's native library through a standard-library worker and does not require the A.R.I.A native library at runtime.

The packaging step performs no downloads. It uses the SDK build and the files under `.aria/tinyasr`. Choose only the languages you need with `--languages en`, for example. English and Persian share a pack. German is bundled with French.

The output directory and archive are `.aria/exports/aria-tinyasr` and `.aria/exports/aria-tinyasr.tar.gz`. The script refuses to overwrite an existing output. For another build, use `--output-dir /path/to/new-name`. See `--help` for custom library and model paths.

## Integrate and deploy

Copy the directory into the application, such as `vendor/aria-tinyasr`. Read its `INTEGRATION.md` for the SDK examples and integration checklist. The Python binding discovers its bundled library and worker. C, C++, Go and Rust clients can source `env.sh` before launch.

```bash
python3 vendor/aria-tinyasr/verify.py
source vendor/aria-tinyasr/env.sh
```

Copy the same directory or archive to the VPS with the application. Inference uses local files. The VPS needs Python 3 and compatible system libraries, including glibc and libgcc_s. It does not need Cargo, Rust, pip packages or model downloads for this bundle.

## Platform compatibility

Build for the VPS OS, CPU architecture and system libraries. The manifest records the build platform, architecture and, on Linux with `readelf`, the maximum required glibc version. Compare it with `uname -sm` and `ldd --version` on the VPS. A newer glibc requirement than the VPS provides needs a rebuild on a compatible older system or build container. Native libraries built on Linux cannot run on macOS.

Keep the bundle with the application's deployment artifacts. After updating models or SDK binaries, generate a new bundle and verify it on the target before switching the application to it.
