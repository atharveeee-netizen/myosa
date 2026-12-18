#!/usr/bin/env python3
"""Cross-platform builder for C++17 qcrt_core shared library, test_core, firmware_native, and optional gcov coverage."""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE_DIR = ROOT / "core"
BUILD_DIR = ROOT / "build"

CORE_SOURCES = [
    CORE_DIR / "src" / "types.cpp",
    CORE_DIR / "src" / "config.cpp",
    CORE_DIR / "src" / "dsp.cpp",
    CORE_DIR / "src" / "bootstrap.cpp",
    CORE_DIR / "src" / "gates.cpp",
    CORE_DIR / "src" / "fsm.cpp",
    CORE_DIR / "src" / "protocol.cpp",
    CORE_DIR / "src" / "self_check.cpp",
]


def _find_vcvars64() -> Path | None:
    candidates = [
        Path(r"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat"),
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"),
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"),
        Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars64.bat"),
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _run_cmd(cmd: list[str] | str, shell: bool = False) -> None:
    res = subprocess.run(cmd, cwd=str(ROOT), shell=shell, text=True, capture_output=True)
    if res.stdout:
        print(res.stdout.rstrip())
    if res.returncode != 0:
        if res.stderr:
            print(res.stderr.rstrip(), file=sys.stderr)
        raise RuntimeError(f"Command failed ({res.returncode}): {cmd}")


def build_with_msvc(vcvars: Path) -> Path:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    inc = str(CORE_DIR / "include")
    fw_inc = str(ROOT / "firmware" / "include")
    core_srcs = " ".join(f'"{p}"' for p in CORE_SOURCES)
    capi_src = f'"{CORE_DIR / "src" / "capi.cpp"}"'
    dll_out = BUILD_DIR / "qcrt_core.dll"
    test_out = BUILD_DIR / "test_core.exe"
    fw_out = BUILD_DIR / "firmware_native.exe"

    fo_dir = BUILD_DIR.as_posix() + "/"
    bat_lines = [
        "@echo off",
        f'call "{vcvars}" >nul',
        "if errorlevel 1 exit /b 1",
        f'cl /nologo /std:c++17 /O2 /EHsc /W3 /DQCRT_BUILD_DLL /I"{inc}" {core_srcs} {capi_src} /LD /Fe:"{dll_out}" /Fo"{fo_dir}"',
        "if errorlevel 1 exit /b 1",
        f'cl /nologo /std:c++17 /O2 /EHsc /W3 /I"{inc}" /I"{fw_inc}" {core_srcs} "{ROOT / "firmware" / "src" / "sim_hal.cpp"}" "{ROOT / "tests" / "cpp" / "test_core.cpp"}" /Fe:"{test_out}" /Fo"{fo_dir}"',
        "if errorlevel 1 exit /b 1",
        f'cl /nologo /std:c++17 /O2 /EHsc /W3 /I"{inc}" /I"{fw_inc}" {core_srcs} "{ROOT / "firmware" / "src" / "sim_hal.cpp"}" "{ROOT / "firmware" / "src" / "main.cpp"}" /Fe:"{fw_out}" /Fo"{fo_dir}"',
        "if errorlevel 1 exit /b 1",
    ]
    bat_path = BUILD_DIR / "msvc_build.bat"
    bat_path.write_text("\r\n".join(bat_lines) + "\r\n", encoding="utf-8")
    _run_cmd(f'"{bat_path}"', shell=True)
    return dll_out


def build_with_unix_cxx(compiler: str, coverage: bool = False) -> Path:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    ext = ".dylib" if platform.system() == "Darwin" else ".so"
    shared_out = BUILD_DIR / f"libqcrt_core{ext}"
    test_out = BUILD_DIR / "test_core"
    fw_out = BUILD_DIR / "firmware_native"
    inc = str(CORE_DIR / "include")
    fw_inc = str(ROOT / "firmware" / "include")
    srcs = [str(p) for p in CORE_SOURCES]

    opt_flags = ["-O0", "-g", "--coverage"] if coverage else ["-O2"]
    _run_cmd([
        compiler, "-std=c++17", *opt_flags, "-Wall", "-Wextra", "-fPIC", "-shared",
        f"-I{inc}", *srcs, str(CORE_DIR / "src" / "capi.cpp"), "-o", str(shared_out),
    ])
    _run_cmd([
        compiler, "-std=c++17", *opt_flags, "-Wall", "-Wextra",
        f"-I{inc}", f"-I{fw_inc}", *srcs,
        str(ROOT / "firmware" / "src" / "sim_hal.cpp"),
        str(ROOT / "tests" / "cpp" / "test_core.cpp"),
        "-lm", "-o", str(test_out),
    ])
    _run_cmd([
        compiler, "-std=c++17", *opt_flags, "-Wall", "-Wextra",
        f"-I{inc}", f"-I{fw_inc}", *srcs,
        str(ROOT / "firmware" / "src" / "sim_hal.cpp"),
        str(ROOT / "firmware" / "src" / "main.cpp"),
        "-lm", "-o", str(fw_out),
    ])
    return shared_out


def main() -> int:
    parser = argparse.ArgumentParser(description="Build C++17 qcrt_core and native firmware/test binaries.")
    parser.add_argument("--coverage", action="store_true", help="Instrument C++ test_core with gcov/lcov (GCC/Clang only)")
    args = parser.parse_args()

    system = platform.system()
    if system == "Windows":
        vcvars = _find_vcvars64()
        if vcvars is not None and not args.coverage:
            lib = build_with_msvc(vcvars)
        elif shutil.which("g++"):
            lib = build_with_unix_cxx("g++", coverage=args.coverage)
        elif vcvars is not None:
            print("[build_core] --coverage requires g++/gcov; falling back to MSVC release build.")
            lib = build_with_msvc(vcvars)
        else:
            raise RuntimeError("No C++17 compiler found on Windows (MSVC or g++).")
        test_bin = BUILD_DIR / "test_core.exe"
        fw_bin = BUILD_DIR / "firmware_native.exe"
    else:
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            raise RuntimeError("No C++17 compiler found (g++ or clang++).")
        lib = build_with_unix_cxx(compiler, coverage=args.coverage)
        test_bin = BUILD_DIR / "test_core"
        fw_bin = BUILD_DIR / "firmware_native"

    print(f"[build_core] Built shared library: {lib}")
    _run_cmd([str(test_bin)])
    _run_cmd([str(fw_bin)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
