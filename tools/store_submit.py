"""Microsoft Store 제출 API 로 업데이트를 제출한다.

    python tools/store_submit.py login                    # 접속 정보를 저장한다(사람이 직접 입력한다)
    python tools/store_submit.py look                     # 지금 스토어에 있는 제출을 읽어 저장한다(바꾸지 않는다)
    python tools/store_submit.py plan --section 11 --files etc/store/upload-1.4.0
                                                          # 무엇이 바뀌는지 보인다(바꾸지 않는다)
    python tools/store_submit.py draft --section 11 --files etc/store/upload-1.4.0
                                                          # 새 제출을 만들고 파일을 올린다. 인증은 시작하지 않는다
    python tools/store_submit.py commit <제출 번호>        # 인증을 요청한다
    python tools/store_submit.py status <제출 번호>
    python tools/store_submit.py discard <제출 번호>       # draft 로 만든 제출을 지운다

새 제출은 마지막으로 게시된 제출의 사본이므로 가격, 시장, 연령 등급, 검색어, 로고, 16:9 대표 그림은 건드리지 않는다.
API 로 만든 제출을 파트너 센터 화면에서 고치면 API 로 더 다룰 수 없다. 고칠 것이 있으면 discard 하고 다시 만든다.
API 설명: https://learn.microsoft.com/en-us/windows/uwp/monetize/manage-app-submissions

접속 정보는 Windows 자격 증명 관리자에만 저장한다. 파일로 남기거나 화면에 보이지 않는다.
"""
import argparse
import base64
import copy
import getpass
import json
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

import store_import

ROOT = Path(__file__).resolve().parent.parent
APP = "9MVF2H21PKRJ"
API = "https://manage.devcenter.microsoft.com"
LOGIN = "https://login.microsoftonline.com"
SERVICE = "MemilMemo-Store"
KEEP = ROOT / "etc/store/api"                 # 읽어 온 제출과 계획(깃에 올리지 않는 폴더)
BLOCK = 4 * 1024 * 1024                       # 옛 API 버전의 주소에서도 되는 크기
THREADS = 4
SCREENSHOT = "Screenshot"
WAITING = ("CommitStarted",)
# 2 GiB 를 넘으면 파이썬은 ZIP64 로 바꾼다. .NET 처럼 4 GiB 까지는 보통 ZIP 으로 적어 받는 쪽을 가리지 않는다.
zipfile.ZIP64_LIMIT = (1 << 32) - 2


class StoreError(SystemExit):
    pass


# ── 접속 ─────────────────────────────────────────────────────────────

def login():
    import keyring
    print("파트너 센터에 연결한 Entra 앱의 값을 입력하세요. 비밀 값은 입력해도 화면에 표시되지 않습니다.")
    tenant = input("테넌트 ID: ").strip()
    client = input("클라이언트 ID: ").strip()
    secret = getpass.getpass("클라이언트 암호의 값: ").strip()
    guid = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
    if not guid.fullmatch(tenant) or not guid.fullmatch(client):
        raise StoreError("테넌트 ID와 클라이언트 ID를 다시 확인하세요.")
    if not secret or guid.fullmatch(secret):
        raise StoreError("암호의 'ID'가 아니라 '값'을 입력하세요.")
    fetch_token(tenant, client, secret)
    for name, value in (("tenant", tenant), ("client", client), ("secret", secret)):
        keyring.set_password(SERVICE, name, value)
    print("접속을 확인하고 저장했습니다.")


def fetch_token(tenant, client, secret):
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": client,
                                   "client_secret": secret, "resource": API}).encode()
    request = urllib.request.Request(f"{LOGIN}/{tenant}/oauth2/token", body)
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            return json.load(answer)["access_token"]
    except urllib.error.HTTPError as error:
        reason = json.loads(error.read() or b"{}").get("error_description", "").splitlines()
        raise StoreError(f"접속하지 못했습니다({error.code}). {reason[0] if reason else ''}") from None


def saved_token():
    import keyring
    values = [keyring.get_password(SERVICE, name) for name in ("tenant", "client", "secret")]
    if not all(values):
        raise StoreError("접속 정보가 없습니다. python tools/store_submit.py login 을 먼저 실행하세요.")
    return fetch_token(*values)


class Store:
    """제출 API. 토큰은 60분이면 끝나므로 50분이 지나면 새로 받는다."""

    def __init__(self, token=saved_token):
        self._new_token = token
        self._token = None
        self._since = 0.0

    def call(self, method, path="", body=None):
        if not self._token or time.monotonic() - self._since > 50 * 60:
            self._token, self._since = self._new_token(), time.monotonic()
        data = json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
        request = urllib.request.Request(
            f"{API}/v1.0/my/applications/{APP}{path}", data, method=method,
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"})
        tries = 4 if method == "GET" else 1          # 바꾸는 요청은 두 번 보내지 않는다
        for left in reversed(range(tries)):
            try:
                with urllib.request.urlopen(request, timeout=300) as answer:
                    raw = answer.read()
                return json.loads(raw) if raw.strip() else {}
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", "replace")
                if left and error.code in (429, 500, 502, 503, 504):
                    time.sleep(5)
                    continue
                raise StoreError(f"{method} {path or '/'} 실패({error.code})\n{detail[:3000]}") from None
            except (urllib.error.URLError, TimeoutError) as error:
                if left:
                    time.sleep(5)
                    continue
                raise StoreError(f"{method} {path or '/'} 실패: {error}") from None

    def app(self):
        return self.call("GET")

    def get(self, number):
        return self.call("GET", f"/submissions/{number}")


# ── 글과 파일 ─────────────────────────────────────────────────────────

def notes_for_certification():
    full = (ROOT / "etc/store/listing.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    part = full[full.index("\n### 인증 참고 사항"):full.index("\n### 연령 등급")]
    lines = [line for line in part.strip().split("\n")[1:] if not line.startswith(">")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def trailer_titles(section):
    """{그림 폴더: 트레일러 제목}. 그 절의 '언어 | 트레일러 | 제목' 표에서 읽는다."""
    full = (ROOT / "etc/store/listing.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    part = re.split(r"\n## ", full[full.index(f"\n## {section}. ") + 1:])[0]
    return dict(re.findall(r"^\|[^|]+\| `dist/promo/([^/`]+)/[^`]+\.mp4` \| (.+?) \|$", part, re.M))


def package_info(path):
    with zipfile.ZipFile(path) as package:
        identity = next(node for node in ElementTree.fromstring(package.read("AppxManifest.xml"))
                        if node.tag.endswith("}Identity"))
    return {key: identity.get(key) for key in ("Name", "Version", "ProcessorArchitecture")}


def gather(section, folder):
    """제출에 넣을 글과 파일. ZIP 안의 이름은 모두 맨 위 폴더에 놓는다(경로 구분자를 가리지 않게)."""
    made = {"notes": notes_for_certification(), "packages": sorted(folder.glob("*.msix")), "languages": {}}
    if not made["packages"]:
        raise StoreError(f"{folder} 에 msix 가 없습니다.")
    titles, texts = trailer_titles(section), store_import.texts(section)
    for column, (_, name) in store_import.LANGS.items():
        text = texts[column]
        for field, value in (("Description", text["description"]), ("ReleaseNotes", text["news"]),
                             ("ShortDescription", text["short"]), ("SortTitle", text["sort"])):
            if not 0 < len(value) <= store_import.LIMITS[field]:
                raise StoreError(f"{column} {field}: {len(value)}자")
        if (len(text["features"]) > store_import.FEATURES
                or any(len(line) > store_import.FEATURE_LIMIT for line in text["features"])):
            raise StoreError(f"{column}: 제품 기능이 한도를 넘음")
        shots = sorted((ROOT / "etc/store" / name).glob("[01][0-9]-*.png"))
        video, thumbnail = folder / f"store-trailer-{name}.mp4", folder / f"store-trailer-{name}-thumbnail.png"
        for path in (video, thumbnail):
            if not path.is_file():
                raise StoreError(f"없는 파일: {path}")
        if not 1 <= len(shots) <= 10 or name not in titles:
            raise StoreError(f"{column}: 스크린샷 {len(shots)}장, 트레일러 제목 {titles.get(name)}")
        made["languages"][column] = {"text": text, "video": video, "thumbnail": thumbnail, "title": titles[name],
                                     "shots": [(f"{column}-{shot.name}", shot) for shot in shots]}
    return made


# ── 제출 내용 ─────────────────────────────────────────────────────────

def listing_of(submission, column):
    """스토어의 언어 이름은 대소문자가 다를 수 있다."""
    for key in submission["listings"]:
        if key.lower() == column.lower():
            return key
    raise StoreError(f"스토어 목록에 없는 언어: {column} (있는 언어: {', '.join(submission['listings'])})")


def build(clone, made):
    """마지막 제출의 사본에 새 글과 파일을 넣는다. (보낼 내용, {ZIP 안의 이름: 파일}) 을 돌려준다."""
    new = copy.deepcopy(clone)
    files = {}

    def attach(name, path):
        if files.setdefault(name, path) != path:
            raise StoreError(f"ZIP 안의 이름이 겹침: {name}")
        return name

    new["notesForCertification"] = made["notes"]
    for old in new["applicationPackages"]:
        old["fileStatus"] = "PendingDelete"
    new["applicationPackages"] += [
        {"fileName": attach(path.name, path), "fileStatus": "PendingUpload",
         "minimumDirectXVersion": "None", "minimumSystemRam": "None"} for path in made["packages"]]

    new["trailers"] = []
    for column, item in made["languages"].items():
        key = listing_of(new, column)
        base, text = new["listings"][key]["baseListing"], item["text"]
        base.update(description=text["description"], releaseNotes=text["news"], features=list(text["features"]),
                    shortDescription=text["short"], sortTitle=text["sort"])
        # 지울 그림도 PendingDelete 로 함께 보내야 스토어에서 없어진다.
        old = base.get("images") or []
        for image in old:
            if image["imageType"] == SCREENSHOT:
                image["fileStatus"] = "PendingDelete"
        base["images"] = [{"fileName": attach(name, path), "fileStatus": "PendingUpload", "description": "",
                           "imageType": SCREENSHOT} for name, path in item["shots"]] + old
        new["trailers"].append({
            "videoFileName": attach(item["video"].name, item["video"]),
            "trailerAssets": {key: {"title": item["title"], "imageList": [
                {"fileName": attach(item["thumbnail"].name, item["thumbnail"]), "description": item["title"]}]}}})
    return new, files


def report(clone, new, made):
    """바뀌는 것을 사람이 읽을 수 있게 적는다."""
    out = []
    unchanged = ("applicationCategory", "visibility", "targetPublishMode", "hardwarePreferences")
    out.append("바뀌지 않는 것: " + ", ".join(f"{name}={clone.get(name)}" for name in unchanged)
               + f", 가격={(clone.get('pricing') or {}).get('priceId')}")
    for old in clone["applicationPackages"]:
        out.append(f"묶음 삭제 {old.get('fileName')} {old.get('version')} {old.get('architecture')}")
    for path in made["packages"]:
        info = package_info(path)
        out.append(f"묶음 추가 {path.name} {info['Version']} {info['ProcessorArchitecture']} "
                   f"({path.stat().st_size / 1e6:.0f}MB)")
    out.append(f"인증 참고 사항 {len(clone.get('notesForCertification') or '')}자 -> {len(made['notes'])}자")
    out.append(f"트레일러 {len(clone.get('trailers') or [])}개 -> {len(new['trailers'])}개")
    for column in made["languages"]:
        key = listing_of(clone, column)
        before, after = clone["listings"][key]["baseListing"], new["listings"][key]["baseListing"]
        kinds = {}
        for image in before.get("images") or []:
            kinds[image["imageType"]] = kinds.get(image["imageType"], 0) + 1
        added = sum(image["fileStatus"] == "PendingUpload" for image in after["images"])
        out += ["", f"== {key}", f"   지금 그림 {kinds}, 새 스크린샷 {added}장",
                f"   검색어(그대로) {', '.join(before.get('keywords') or [])}"]
        for name, field in (("설명", "description"), ("새로운 기능", "releaseNotes"),
                            ("짧은 설명", "shortDescription"), ("정렬 제목", "sortTitle"), ("제품 기능", "features")):
            old, now = (value if isinstance(value, str) else "\n".join(value or [])
                        for value in (before.get(field), after[field]))
            lines = store_import.changed(old, now)
            out.append(f"   [{name}] " + ("같음" if not lines else f"{len(lines)}줄 바뀜"))
            out += ["      " + line for line in lines]
    others = [key for key in clone["listings"] if key.lower() not in {c.lower() for c in made["languages"]}]
    if others:
        out += ["", "손대지 않는 언어: " + ", ".join(others)]
    return "\n".join(out)


def check_live(app, submission):
    """이 도구로 다룰 수 없는 상태면 멈춘다."""
    if not app.get("hasAdvancedListingPermission"):
        raise StoreError("이 앱은 API로 트레일러를 바꿀 수 없습니다(hasAdvancedListingPermission).")
    price = (submission.get("pricing") or {}).get("priceId")
    if price != "Free":
        raise StoreError(f"가격이 'Free'가 아닌 '{price}'로 읽힙니다. 파트너 센터에서 제출하세요.")


# ── 올리기 ───────────────────────────────────────────────────────────

def pack(files, target):
    need = sum(path.stat().st_size for path in files.values())
    if need > (1 << 32) - (1 << 26):
        raise StoreError(f"파일이 4GB를 넘음: {need / 1e9:.1f}GB")
    if shutil.disk_usage(target.parent).free < need * 1.1:
        raise StoreError("디스크 공간이 부족합니다.")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
        for name, path in files.items():
            archive.write(path, name)
    return target


def put_blob(url, data, tries=5):
    for left in reversed(range(tries)):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, method="PUT"), timeout=300):
                return
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            code = getattr(error, "code", None)
            if left and code not in (400, 403, 404):
                time.sleep(3)
                continue
            # 주소에는 올리는 권한이 들어 있으므로 화면에 보이지 않는다.
            raise StoreError(f"파일을 올리지 못했습니다({code or type(error).__name__}).") from None


def upload(target, url):
    url = url.replace("+", "%2B")
    size = target.stat().st_size
    names = [base64.b64encode(f"{number:06d}".encode()).decode() for number in range((size + BLOCK - 1) // BLOCK)]
    done, since = 0, time.monotonic()

    def send(number):
        with target.open("rb") as source:
            source.seek(number * BLOCK)
            put_blob(f"{url}&comp=block&blockid={urllib.parse.quote(names[number], safe='')}", source.read(BLOCK))

    with ThreadPoolExecutor(THREADS) as pool:
        for _ in pool.map(send, range(len(names))):
            done += 1
            if done % 100 == 0 or done == len(names):
                print(f"  {done * BLOCK / 1e6:.0f} / {size / 1e6:.0f}MB, {time.monotonic() - since:.0f}초", flush=True)
    listed = "".join(f"<Latest>{name}</Latest>" for name in names)
    put_blob(f"{url}&comp=blocklist", f'<?xml version="1.0" encoding="utf-8"?><BlockList>{listed}</BlockList>'.encode())


# ── 명령 ─────────────────────────────────────────────────────────────

def save(name, submission):
    """올리는 주소(fileUploadUrl)는 빼고 저장한다."""
    KEEP.mkdir(parents=True, exist_ok=True)
    kept = {key: value for key, value in submission.items() if key != "fileUploadUrl"}
    path = KEEP / name
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def look(store):
    app = store.app()
    last = (app.get("lastPublishedApplicationSubmission") or {}).get("id")
    pending = (app.get("pendingApplicationSubmission") or {}).get("id")
    print(f"앱 {app.get('primaryName')}, 게시된 제출 {last}, 진행 중인 제출 {pending or '없음'}")
    if not last:
        raise StoreError("게시된 제출이 없습니다.")
    submission = store.get(last)
    print("저장:", save("live.json", submission))
    check_live(app, submission)
    return app, submission, pending


def plan(store, args):
    _, live, pending = look(store)
    made = gather(args.section, args.files)
    new, files = build(live, made)
    print(report(live, new, made))
    print(f"\n올릴 파일 {len(files)}개, {sum(path.stat().st_size for path in files.values()) / 1e9:.2f}GB")
    save("plan.json", new)
    if pending:
        print(f"진행 중인 제출 {pending} 이 있어 새 제출을 만들 수 없습니다.")


def draft(store, args):
    _, live, pending = look(store)
    if pending:
        raise StoreError(f"진행 중인 제출 {pending} 이 있습니다. 인증이 끝난 뒤에 하거나, 초안이면 discard 하세요.")
    made = gather(args.section, args.files)
    KEEP.mkdir(parents=True, exist_ok=True)
    target = KEEP / "upload.zip"
    pack(build(live, made)[1], target)

    clone = store.call("POST", "/submissions")
    number = clone["id"]
    print(f"새 제출 {number}")
    new, _ = build(clone, made)
    print(report(clone, new, made))
    save("plan.json", new)
    try:
        answer = store.call("PUT", f"/submissions/{number}", new)
        save("draft.json", answer)
        upload(target, clone["fileUploadUrl"])
    except BaseException:
        print(f"끝내지 못했습니다. 지우려면: python tools/store_submit.py discard {number}")
        raise
    finally:
        target.unlink()
    print(f"준비를 마쳤습니다. 인증을 요청하려면: python tools/store_submit.py commit {number}")


def show(state):
    detail = state.get("statusDetails") or {}
    print("상태:", state.get("status"))
    for name, title in (("errors", "오류"), ("warnings", "주의")):
        for item in detail.get(name) or []:
            print(f"  {title} {item.get('code')}: {item.get('details')}")
    for item in detail.get("certificationReports") or []:
        print(f"  인증 보고서 {item.get('date')}: {item.get('reportUrl')}")


def commit(store, args, pause=20, longest=40 * 60):
    store.call("POST", f"/submissions/{args.number}/commit")
    until = time.monotonic() + longest
    while True:
        state = store.call("GET", f"/submissions/{args.number}/status")
        if state.get("status") not in WAITING or time.monotonic() > until:
            break
        time.sleep(pause)
    show(state)
    if state.get("status") == "CommitFailed":
        raise StoreError("제출하지 못했습니다.")


def main(argv=None, store=None):
    parser = argparse.ArgumentParser(description="Microsoft Store 제출")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("login", "look"):
        actions.add_parser(name)
    for name in ("plan", "draft"):
        action = actions.add_parser(name)
        action.add_argument("--section", type=int, required=True, help="listing.md 에서 이 버전의 절")
        action.add_argument("--files", type=Path, required=True, help="msix 와 트레일러가 있는 폴더")
    for name in ("commit", "status", "discard"):
        actions.add_parser(name).add_argument("number", help="제출 번호")
    args = parser.parse_args(argv)

    if args.action == "login":
        return login()
    store = store or Store()
    if args.action == "look":
        look(store)
    elif args.action == "status":
        show(store.call("GET", f"/submissions/{args.number}/status"))
    elif args.action == "discard":
        store.call("DELETE", f"/submissions/{args.number}")
        print("제출을 지웠습니다.")
    else:
        {"plan": plan, "draft": draft, "commit": commit}[args.action](store, args)
    return None


if __name__ == "__main__":
    main()
