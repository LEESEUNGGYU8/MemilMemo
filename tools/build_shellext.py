"""스토어판의 탐색기 우클릭 메뉴 DLL(shellext/memil_menu.cpp)을 빌드한다.

    python tools/build_shellext.py                  (x64 와 ARM64)
    python tools/build_shellext.py --arch arm64     (하나만)

산출물(C 런타임을 안에 넣어 따로 필요 없다)
* x64: build/shellext/MemilMenu.dll
* ARM64: build/shellext/arm64/MemilMenu.dll
DLL 옆의 MemilMenu.source 에는 빌드한 소스의 해시를 적는다. make_msix.py 가 이것으로 옛 DLL 을
가려낸다.

Visual Studio 빌드 도구(C++)와 Windows SDK 가 있어야 한다. ARM64 는 'MSVC ARM64/ARM64EC 빌드
도구'도 있어야 한다. 없으면 이미 있는 ARM64 DLL 이 지금 소스로 빌드한 것인지만 확인한다. 소스가
달라졌으면 그 도구를 설치하거나, 다른 PC 에서 이 스크립트로 빌드한 두 파일(DLL 과 .source)을
build/shellext/arm64 에 넣는다."""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "shellext" / "memil_menu.cpp"
DEF = ROOT / "shellext" / "memil_menu.def"
OUT_DIR = ROOT / "build" / "shellext"
DLL_NAME = "MemilMenu.dll"


class Arch(NamedTuple):
    folder: Path
    machine: int            # PE 머리말의 CPU 번호
    tools: str              # vcvarsall.bat 에서 부르는 이름
    component: str          # Visual Studio 설치 구성 요소

    @property
    def dll(self) -> Path:
        return self.folder / DLL_NAME

    @property
    def stamp(self) -> Path:
        return self.dll.with_suffix(".source")


ARCHES = {
    "x64": Arch(OUT_DIR, 0x8664, "amd64",
                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"),
    "arm64": Arch(OUT_DIR / "arm64", 0xAA64, "arm64",
                  "Microsoft.VisualStudio.Component.VC.Tools.ARM64"),
}


def source_hash() -> str:
    """소스의 해시. 줄바꿈의 꼴(CRLF, LF)은 저장소를 받은 PC 마다 다르므로 세지 않는다."""
    digest = hashlib.sha256()
    for path in (SOURCE, DEF):
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
        digest.update(b"\0")
    return digest.hexdigest()


def machine_of(path: Path) -> int:
    """PE 파일이 어느 CPU 의 것인지. PE 가 아니면 0."""
    data = path.read_bytes()
    at = int.from_bytes(data[0x3C:0x40], "little")
    if data[:2] != b"MZ" or data[at:at + 4] != b"PE\0\0":
        return 0
    return int.from_bytes(data[at + 4:at + 6], "little")


def problem(name: str) -> str:
    """묶음에 넣을 수 없는 까닭. 넣을 수 있으면 빈 글."""
    arch = ARCHES[name]
    if not arch.dll.is_file():
        return f"우클릭 메뉴 DLL 이 없습니다: {arch.dll}"
    if machine_of(arch.dll) != arch.machine:
        return f"{name} 용 DLL 이 아닙니다: {arch.dll}"
    if (not arch.stamp.is_file()
            or arch.stamp.read_text(encoding="ascii").strip() != source_hash()):
        return f"지금 소스로 빌드한 DLL 이 아닙니다: {arch.dll}"
    return ""


def find_vcvars(arch: Arch) -> Path | None:
    pf86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    vswhere = pf86 / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.is_file():
        return None
    done = subprocess.run(
        [str(vswhere), "-latest", "-products", "*", "-requires", arch.component,
         "-property", "installationPath"],
        capture_output=True, text=True)
    for line in done.stdout.splitlines():
        bat = Path(line.strip()) / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"
        if bat.is_file():
            return bat
    return None


def toolset(arch: Arch) -> str:
    """vcvarsall.bat 에 줄 이름. 이 PC 의 CPU 와 다르면 '이 PC_목표' 꼴이다."""
    host = "arm64" if platform.machine().upper() == "ARM64" else "amd64"
    return arch.tools if arch.tools == host else f"{host}_{arch.tools}"


def build(name: str, vcvars: Path) -> int:
    arch = ARCHES[name]
    out = arch.folder
    out.mkdir(parents=True, exist_ok=True)
    arch.stamp.unlink(missing_ok=True)
    script = out / "build.cmd"
    script.write_text(
        "@echo off\n"
        f'call "{vcvars}" {toolset(arch)} >nul\n'
        "if errorlevel 1 exit /b 1\n"
        f'cl /nologo /utf-8 /LD /EHsc /O1 /MT /W4 /DUNICODE /D_UNICODE '
        f'/Fo"{out}\\\\" "{SOURCE}" '
        f'/link /DEF:"{DEF}" /OUT:"{arch.dll}" /IMPLIB:"{out}\\MemilMenu.lib" '
        f'shell32.lib shlwapi.lib ole32.lib uuid.lib\n', encoding="mbcs")
    done = subprocess.run(["cmd", "/c", str(script)], capture_output=True)
    text = (done.stdout + done.stderr).decode("mbcs", "replace").strip()
    if text:
        print(text)
    if done.returncode != 0 or not arch.dll.is_file():
        return done.returncode or 1
    arch.stamp.write_text(source_hash() + "\n", encoding="ascii")
    wrong = problem(name)
    if wrong:
        print(wrong)
        return 1
    print(f"빌드({name}): {arch.dll} ({arch.dll.stat().st_size:,} bytes)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arch", choices=(*ARCHES, "all"), default="all")
    args = ap.parse_args()
    failed = 0
    for name in ARCHES if args.arch == "all" else (args.arch,):
        vcvars = find_vcvars(ARCHES[name])
        if vcvars is not None:
            failed = build(name, vcvars) or failed
            continue
        wrong = problem(name)
        if wrong:
            print(f"{name} 용 C++ 빌드 도구를 찾지 못했습니다. {wrong}")
            failed = 1
        else:
            print(f"빌드 도구가 없어 있는 것을 사용({name}): {ARCHES[name].dll}")
    return failed


if __name__ == "__main__":
    sys.exit(main())
