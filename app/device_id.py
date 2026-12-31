"""이 PC 의 신분증. 같은 이름으로 들어온 다른 PC 를 가리는 데 쓴다. 화면 코드가 없다.

참여하는 PC 는 닉네임으로만 구별됐다. 다른 PC 가 그 이름을 적기만 하면 '나만 보기' 메모가
그 PC 에도 갔다. 이제 PC 마다 서명 열쇠를 하나 만들어 갖고, 공유 PC 는 그 이름을 쓰던 PC 의
공개 열쇠를 적어 둔다(표 member_devices). 처음 보는 PC 는 그 이름을 쓰던 PC 나 공유 PC 에서
허용해야 나만 보는 메모를 받는다.

통신이 평문이므로 비밀 값은 보내지 않는다. 공유 PC 가 낸 한 번 쓰는 값(nonce)에 서명해
보인다. 공유 PC 에는 공개 열쇠만 남으므로 백업 파일이 새어 나가도 그 PC 인 척할 수 없다.

서명은 Ed25519(RFC 8032)다. 표준 라이브러리에는 서명이 없고, 접속할 때 한 번만 하므로
느려도 되어 큰 암호 라이브러리를 더하지 않고 여기에 적는다. RFC 의 시험값으로 확인한다
(tests/test_device_identity.py)."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import secrets
import unicodedata
from pathlib import Path

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)

PUBLIC_HEX = 64
SIGNATURE_HEX = 128
MAX_PC_NAME = 40
_CONTEXT = b"memilmemo device v1\x00"


# ── 곡선(확장 좌표 X, Y, Z, T) ──

def _add(p, q):
    a = (p[1] - p[0]) * (q[1] - q[0]) % _P
    b = (p[1] + p[0]) * (q[1] + q[0]) % _P
    c = 2 * p[3] * q[3] * _D % _P
    d = 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _mul(s: int, p):
    q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            q = _add(q, p)
        p = _add(p, p)
        s >>= 1
    return q


def _equal(p, q) -> bool:
    return ((p[0] * q[2] - q[0] * p[2]) % _P == 0
            and (p[1] * q[2] - q[1] * p[2]) % _P == 0)


def _x_of(y: int, sign: int) -> int | None:
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    return _P - x if (x & 1) != sign else x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _x_of(_BY, 0)
_BASE = (_BX, _BY, 1, _BX * _BY % _P)


def _pack(p) -> bytes:
    zinv = pow(p[2], _P - 2, _P)
    x, y = p[0] * zinv % _P, p[1] * zinv % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _unpack(raw: bytes):
    y = int.from_bytes(raw, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _x_of(y, sign)
    return None if x is None else (x, y, 1, x * y % _P)


def _expand(seed: bytes) -> tuple[int, bytes]:
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    return (a & ((1 << 254) - 8)) | (1 << 254), h[32:]


def _hash_mod(*parts: bytes) -> int:
    return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little") % _L


def public_key(seed: bytes) -> bytes:
    return _pack(_mul(_expand(seed)[0], _BASE))


def sign(seed: bytes, message: bytes) -> bytes:
    a, prefix = _expand(seed)
    pub = _pack(_mul(a, _BASE))
    r = _hash_mod(prefix, message)
    big_r = _pack(_mul(r, _BASE))
    s = (r + _hash_mod(big_r, pub, message) * a) % _L
    return big_r + s.to_bytes(32, "little")


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    if len(public) != 32 or len(signature) != 64:
        return False
    a, r = _unpack(public), _unpack(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if a is None or r is None or s >= _L:
        return False
    if _equal(_mul(8, a), (0, 1, 1, 0)):
        return False                    # 차수가 작은 점은 아무 서명이나 맞을 수 있다
    k = _hash_mod(signature[:32], public, message)
    return _equal(_mul(s, _BASE), _add(r, _mul(k, a)))


# ── 이 앱의 쓰임 ──

def _hex(value, size: int) -> bytes | None:
    if not isinstance(value, str) or len(value) != size:
        return None
    try:
        return bytes.fromhex(value)
    except ValueError:
        return None


def valid_public(value) -> bool:
    return (isinstance(value, str) and value == value.lower()
            and _hex(value, PUBLIC_HEX) is not None)


def _message(nonce: str, nickname: str) -> bytes:
    return _CONTEXT + str(nonce).encode("utf-8") + b"\x00" + str(nickname).encode("utf-8")


def check(public_hex, nonce: str, nickname: str, signature_hex) -> bool:
    """그 PC 가 그 이름으로 이 값에 서명했는가."""
    public, signature = _hex(public_hex, PUBLIC_HEX), _hex(signature_hex, SIGNATURE_HEX)
    if public is None or signature is None:
        return False
    return verify(public, _message(nonce, nickname), signature)


def clean_pc_name(value) -> str:
    """다른 PC 가 보낸 PC 이름을 화면에 보일 글로. 줄바꿈과 제어 문자를 뺀다."""
    if not isinstance(value, str):
        return ""
    kept = "".join(c for c in value if unicodedata.category(c)[0] != "C")
    return " ".join(kept.split())[:MAX_PC_NAME]


class DeviceIdentity:
    """이 PC 의 열쇠. 씨앗(seed)은 이 PC 밖으로 나가지 않는다."""

    def __init__(self, seed: bytes, pc_name: str | None = None) -> None:
        self._seed = seed
        self.public = public_key(seed).hex()
        self.pc_name = clean_pc_name(platform.node() if pc_name is None else pc_name)

    def answer(self, nonce: str, nickname: str) -> str:
        return sign(self._seed, _message(nonce, nickname)).hex()

    @classmethod
    def new(cls, pc_name: str | None = None) -> "DeviceIdentity":
        return cls(secrets.token_bytes(32), pc_name)


def load(path: Path | str) -> DeviceIdentity | None:
    """적어 둔 열쇠를 읽고, 없으면 만들어 적는다. 적지 못하면 None(이름만으로 접속한다).

    상한 파일은 새로 만든다. 그러면 이 PC 는 처음 보는 PC 가 되어 다시 허용을 받는다."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        seed = _hex(raw.get("seed"), 64) if isinstance(raw, dict) else None
        if seed is not None:
            return DeviceIdentity(seed)
    except FileNotFoundError:
        pass
    except ValueError:
        pass
    except OSError:
        return None             # 잠깐 읽지 못한 것이다. 새로 만들어 덮지 않는다
    seed = secrets.token_bytes(32)
    part = path.with_name(path.name + ".part")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(part, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "seed": seed.hex()}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
    except OSError:
        return None
    return DeviceIdentity(seed)


__all__ = ["DeviceIdentity", "check", "clean_pc_name", "load", "public_key", "sign",
           "valid_public", "verify"]
