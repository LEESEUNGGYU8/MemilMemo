"""빌드한 폴더에 빠진 것이 없는지 본다. 앱을 켜지 않는다.

    python tools/check_bundle.py dist/SyncNotes

``SyncNotes.spec`` 이 쓰지 않는 파일을 빼므로, 남은 DLL 이 찾는 DLL 이 폴더나 Windows 에 모두
있는지, 기능마다 필요한 파일이 들어 있는지 확인한다. 배포하기 전에 돌린다."""
from __future__ import annotations

import os
import sys
from pathlib import Path

NEEDED = [
    "SyncNotes.exe",
    "memil.exe",                                                    # AI 에이전트용 명령
    "_internal/PySide6/plugins/platforms/qwindows.dll",
    "_internal/PySide6/plugins/imageformats/qjpeg.dll",
    "_internal/PySide6/plugins/imageformats/qwebp.dll",
    "_internal/PySide6/plugins/imageformats/qgif.dll",
    "_internal/PySide6/plugins/imageformats/qsvg.dll",
    "_internal/PySide6/plugins/tls/qschannelbackend.dll",           # 업데이트 확인
    "_internal/PySide6/plugins/multimedia/ffmpegmediaplugin.dll",   # 동영상
    "_internal/PySide6/QtMultimedia.pyd",
    "_internal/PySide6/QtPdf.pyd",                                  # 슬라이드
    "_internal/PySide6/QtPrintSupport.pyd",
    "_internal/Resources/Font/Pretendard/PretendardVariable.ttf",
    "_internal/Resources/Font/Noto/NotoSansSC-Subset.ttf",
]
# 들어오면 안 되는 것(빌드하는 PC 의 다른 패키지가 딸려 온 것).
UNWANTED = ("numpy", "numpy.libs", "yaml", "PIL", "scipy", "pandas", "charset_normalizer")


def problems(root: Path) -> list[str]:
    import pefile
    out = [f"없음: {name}" for name in NEEDED if not (root / name).is_file()]
    out += [f"필요 없는 패키지: {name}" for name in UNWANTED
            if (root / "_internal" / name).exists()]
    cli = root / "memil.exe"
    if cli.is_file() and b"consoleAllocationPolicy" not in cli.read_bytes():
        out.append("memil.exe 의 매니페스트에 consoleAllocationPolicy 가 없음"
                   "(에이전트가 부를 때마다 명령 창이 뜬다)")
    files = [f for f in root.rglob("*")
             if f.suffix.lower() in (".dll", ".pyd")
             or f.name in ("SyncNotes.exe", "memil.exe")]
    have = {f.name.lower() for f in files}
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    for f in files:
        pe = pefile.PE(str(f), fast_load=True)
        pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                   pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
        for kind in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
            for entry in getattr(pe, kind, []):
                name = entry.dll.decode("ascii", "replace").lower()
                # api-ms-win-* 은 파일이 아니라 Windows 가 이어 주는 이름이다.
                if (name in have or name.startswith(("api-ms-win-", "ext-ms-"))
                        or (system / name).is_file()):
                    continue
                out.append(f"{f.relative_to(root)} 가 찾는 {name} 이 없음")
        pe.close()
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/SyncNotes")
    found = problems(root)
    size = sum(f.stat().st_size for f in root.rglob("*")
               if f.is_file() and not f.name.endswith("-Setup.exe"))
    print(f"{root}: {size / 1048576:.1f} MB")
    print("\n".join(found) if found else "빠진 것이 없습니다.")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
