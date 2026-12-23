#!/usr/bin/env python3
"""build_steamlink_runtime.py

Cross-builds a statically linked CPython interpreter for the Steam Link
(armv7, musl libc) and packages it with offkeyd into one tarball ready to
copy to the device. Runs on macOS (Apple Silicon) with Homebrew.

The Steam Link's vendor kernel (3.8.13-mrvl, 2013) and glibc (2.19) predate
most prebuilt ARM Python distributions and have no on-device compiler; this
builds a self-contained, statically linked interpreter instead, using Zig as
the cross C compiler so no separate cross toolchain needs to be installed.
See docs/usage.md (Steam Link block) for what to do with the result, and
docs/requirements.md P7 for what has been verified.

Usage:
    build_steamlink_runtime.py
    build_steamlink_runtime.py --output-dir dist/steamlink --keep-build
    build_steamlink_runtime.py --dry-run
"""

import argparse
import multiprocessing
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

VERSION = "1.0.0"
DEFAULT_PYTHON_VERSION = "3.11.11"
CPYTHON_URL_TEMPLATE = "https://www.python.org/ftp/python/{version}/Python-{version}.tar.xz"

# Modules/Setup entries to statically link into the interpreter instead of
# building as loadable .so files (which a static musl binary cannot reliably
# dlopen). Each tuple is (uncommented line prefix to match, replacement).
STATIC_MODULES = [
    "_socket socketmodule.c",
    "fcntl fcntlmodule.c",
    "select selectmodule.c",
    "_struct _struct.c",
    "array arraymodule.c",
    "math mathmodule.c",
    "cmath cmathmodule.c",
    "_random _randommodule.c",
    "_json _json.c",
    "_datetime _datetimemodule.c",
    "_pickle _pickle.c",
    "termios termios.c",
    "_asyncio _asynciomodule.c",
    "_bisect _bisectmodule.c",
    "_contextvars _contextvarsmodule.c",
    "_csv _csv.c",
    "_heapq _heapqmodule.c",
    "_opcode _opcode.c",
    "_queue _queuemodule.c",
    "_statistics _statisticsmodule.c",
    "_typing _typingmodule.c",
    "mmap mmapmodule.c",
    "_md5 md5module.c",
    "_sha1 sha1module.c",
    "_sha256 sha256module.c",
    "_sha512 sha512module.c",
    "unicodedata unicodedata.c",
    "_posixsubprocess _posixsubprocess.c",
    "grp grpmodule.c",
    "resource resource.c",
]
# _sha3 needs its own source subdirectory listed explicitly; _blake2 needs
# extra reference-implementation sources Modules/Setup's simple static-link
# path does not pull in, and neither is required by offkeyd.
STATIC_MODULES.append("_sha3 _sha3/sha3module.c")

# Lib subdirectories not needed by offkeyd and dropped to shrink the bundle.
LIB_EXCLUDES = ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3")

# offkeyd's own dependencies, copied from the repo's core/ into the bundle.
# core/mac_capture.py, core/win_capture.py, core/capture.py, core/client.py,
# core/tui.py, core/sender_setup.py and core/scan.py are sender-only and
# left out.
CORE_MODULES = [
    "__init__.py", "protocol.py", "secure_channel.py", "fallback_crypto.py",
    "daemon.py", "key_state.py", "uinput_sink.py", "config.py",
    "log_format.py", "paths.py", "pairing.py",
]


def run(cmd, cwd=None, env=None, dry_run=False) -> None:
    """Print and, unless dry_run, execute a command, raising on failure."""
    print(f"+ {' '.join(cmd)}" + (f"  (cwd={cwd})" if cwd else ""))
    if dry_run:
        return
    subprocess.run(cmd, cwd=cwd, env=env, check=True)


def find_tool(name: str, brew_formulas: list) -> str:
    """Return a usable path to `name`, checked on PATH then via Homebrew.

    Raises:
        SystemExit: If the tool cannot be found anywhere.
    """
    found = shutil.which(name)
    if found:
        return found
    for formula in brew_formulas:
        try:
            prefix = subprocess.run(
                ["brew", "--prefix", formula], capture_output=True, text=True, check=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            continue
        candidate = Path(prefix) / "bin" / name
        if candidate.exists():
            return str(candidate)
    formulas = " ".join(brew_formulas)
    sys.exit(f"error: {name} not found. Install it: brew install {formulas}")


def check_prerequisites() -> dict:
    """Locate the required build tools.

    Raises:
        SystemExit: If a required tool is missing.
    """
    zig = find_tool("zig", ["zig"])
    readelf = find_tool("llvm-readelf", ["llvm", "llvm@22", "llvm@21", "llvm@20"])
    build_python = shutil.which("python3.11")
    if not build_python:
        sys.exit(
            "error: python3.11 not found on PATH. It bootstraps the cross build "
            "(freezes stdlib modules) and must match the target version. "
            "Install it: brew install python@3.11"
        )
    return {"zig": zig, "readelf": readelf, "build_python": build_python}


def download_cpython(version: str, build_dir: Path, dry_run: bool) -> Path:
    """Download and extract the CPython source tree if not already present."""
    src_dir = build_dir / f"Python-{version}"
    if src_dir.exists():
        print(f"{src_dir} already present, skipping download")
        return src_dir
    if dry_run:
        print(f"+ download {CPYTHON_URL_TEMPLATE.format(version=version)}")
        return src_dir
    build_dir.mkdir(parents=True, exist_ok=True)
    tarball = build_dir / f"Python-{version}.tar.xz"
    url = CPYTHON_URL_TEMPLATE.format(version=version)
    print(f"downloading {url}")
    urllib.request.urlretrieve(url, tarball)  # noqa: S310 (fixed, known host)
    with tarfile.open(tarball) as tar:
        tar.extractall(build_dir)  # noqa: S202 (trusted source, see URL above)
    return src_dir


def write_config_site(build_dir: Path) -> Path:
    """Write the cross-compile answers configure cannot probe by running a
    target binary. Both are standard on Linux."""
    path = build_dir / "config.site"
    path.write_text("ac_cv_file__dev_ptmx=yes\nac_cv_file__dev_ptc=no\n")
    return path


def cross_env(tools: dict, config_site: Path) -> dict:
    """Build the environment for configure and make."""
    env = os.environ.copy()
    cc = f"zig cc -target arm-linux-musleabihf -mcpu=generic+v7a+vfp3 -Wno-error=date-time"
    env["CC"] = cc
    env["CXX"] = cc.replace("zig cc", "zig c++")
    env["AR"] = "zig ar"
    env["RANLIB"] = "zig ranlib"
    env["LDFLAGS"] = "-static"
    env["READELF"] = tools["readelf"]
    env["CONFIG_SITE"] = str(config_site)
    return env


def patch_osx_support(src_dir: Path) -> None:
    """Guard a macOS-only distutils helper against a None result when the
    build Python's own platform (macOS) is not the cross-compile target."""
    target = src_dir / "Lib" / "_osx_support.py"
    text = target.read_text()
    marker = "    in_incdirs = False\n    for line in contents.splitlines():"
    guard = (
        "    if contents is None:\n"
        "        _cache_default_sysroot = '/'\n"
        "        return _cache_default_sysroot\n"
    )
    if guard in text:
        return
    target.write_text(text.replace(marker, guard + marker, 1))


def enable_static_modules(src_dir: Path) -> None:
    """Uncomment the Modules/Setup entries this build links in statically."""
    setup_file = src_dir / "Modules" / "Setup"
    lines = setup_file.read_text().splitlines(keepends=True)
    wanted = {f"#{entry}\n" for entry in STATIC_MODULES}
    out = [line[1:] if line in wanted else line for line in lines]
    setup_file.write_text("".join(out))


def configure(src_dir: Path, tools: dict, env: dict, dry_run: bool) -> None:
    """Run CPython's configure for the cross build."""
    # The macOS-native triplet config.guess reports (aarch64-apple-darwin on
    # Apple Silicon), not `uname -m`'s "arm64".
    run([
        "./configure",
        "--host=arm-linux-musleabihf",
        "--build=aarch64-apple-darwin",
        f"--with-build-python={tools['build_python']}",
        "--disable-shared",
        "--disable-ipv6",
        "--without-ensurepip",
        "--without-pydebug",
    ], cwd=src_dir, env=env, dry_run=dry_run)


def build(src_dir: Path, env: dict, jobs: int, dry_run: bool) -> None:
    """Run make, then verify the interpreter is a static ARM binary."""
    run(["make", f"-j{jobs}"], cwd=src_dir, env=env, dry_run=dry_run)
    if dry_run:
        return
    binary = src_dir / "python.exe"
    if not binary.exists():
        sys.exit(f"error: build finished but {binary} is missing")
    readelf = env["READELF"]
    header = subprocess.run([readelf, "-h", str(binary)], capture_output=True, text=True).stdout
    if "ARM" not in header:
        sys.exit(f"error: {binary} is not an ARM binary:\n{header}")
    dynamic = subprocess.run([readelf, "-d", str(binary)], capture_output=True, text=True).stdout
    if dynamic.strip():
        print(f"warning: {binary} has a dynamic section; expected fully static:\n{dynamic}")


def package(src_dir: Path, output_dir: Path, repo_root: Path, dry_run: bool) -> None:
    """Assemble the deployable bundle: interpreter, trimmed stdlib, offkeyd."""
    if dry_run:
        print(f"+ package into {output_dir}")
        return
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)

    shutil.copy2(src_dir / "python.exe", output_dir / "python.exe")

    lib_dst = output_dir / "Lib"
    shutil.copytree(
        src_dir / "Lib", lib_dst,
        ignore=shutil.ignore_patterns("__pycache__", *LIB_EXCLUDES),
    )

    core_dst = output_dir / "core"
    core_dst.mkdir()
    for name in CORE_MODULES:
        source = repo_root / "core" / name
        if source.exists():
            shutil.copy2(source, core_dst / name)

    scripts_dst = output_dir / "scripts"
    scripts_dst.mkdir()
    shutil.copy2(repo_root / "scripts" / "offkeyd.py", scripts_dst / "offkeyd.py")

    config_dst = output_dir / "config"
    config_dst.mkdir()
    shutil.copy2(repo_root / "config" / "offkeyd.toml", config_dst / "offkeyd.toml")

    tarball = output_dir.with_suffix(".tar.gz")
    with tarfile.open(tarball, "w:gz") as tar:
        tar.add(output_dir, arcname=output_dir.name)
    print(f"\nBundle ready: {tarball}")
    print(
        "\nNext steps (see docs/usage.md, Steam Link block):\n"
        f"  scp {tarball} root@<steamlink host>:/mnt/scratch/offkeyd-steamlink.tar.gz\n"
        "  ssh root@<steamlink host>\n"
        "  cd /mnt/scratch && tar xzf offkeyd-steamlink.tar.gz && cd steamlink\n"
        "  export PYTHONHOME=$(pwd) PYTHONPATH=$(pwd)/Lib:$(pwd)\n"
        "  chmod 600 config/offkeyd.toml  # after you add a key\n"
        "  ./python.exe scripts/offkeyd.py --psk-file <path to your psk file>"
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Cross-build a static musl Python for the Steam Link and "
                     "package it with offkeyd."
    )
    parser.add_argument("-v", "--version", action="version",
                         version=f"build_steamlink_runtime {VERSION}")
    parser.add_argument("--python-version", default=DEFAULT_PYTHON_VERSION,
                         help=f"CPython version to build (default {DEFAULT_PYTHON_VERSION})")
    parser.add_argument("--build-dir", default="build/steamlink-python",
                         help="scratch directory for the cross build")
    parser.add_argument("--output-dir", default="dist/steamlink",
                         help="where the packaged bundle is written")
    parser.add_argument("--jobs", type=int, default=multiprocessing.cpu_count(),
                         help="parallel make jobs (default: CPU count)")
    parser.add_argument("--keep-build", action="store_true",
                         help="keep the scratch build directory afterward")
    parser.add_argument("--dry-run", action="store_true",
                         help="print the steps without building anything")
    return parser


def main(argv=None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    if sys.platform != "darwin":
        print("warning: only verified on macOS (Apple Silicon); continuing anyway")

    repo_root = Path(__file__).resolve().parent.parent
    build_dir = Path(args.build_dir).resolve()
    output_dir = Path(args.output_dir).resolve()

    tools = check_prerequisites()
    src_dir = download_cpython(args.python_version, build_dir, args.dry_run)
    if not args.dry_run:
        config_site = write_config_site(build_dir)
        patch_osx_support(src_dir)
        enable_static_modules(src_dir)
    else:
        config_site = build_dir / "config.site"
    env = cross_env(tools, config_site)

    try:
        configure(src_dir, tools, env, args.dry_run)
        build(src_dir, env, args.jobs, args.dry_run)
        package(src_dir, output_dir, repo_root, args.dry_run)
    except subprocess.CalledProcessError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if not args.keep_build and not args.dry_run:
        shutil.rmtree(build_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
