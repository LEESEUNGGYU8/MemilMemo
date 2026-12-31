"""스토어 제출 도구: 마지막 제출의 사본에서 정한 것만 바꾸고, 주소와 비밀 값을 남기지 않는다."""
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import store_import  # noqa: E402
import store_submit  # noqa: E402


def live():
    def listing(name):
        return {"baseListing": {
            "title": name, "description": "앞 문단\n\n- 옛 줄", "releaseNotes": "- 옛 소식", "features": ["옛 기능"],
            "keywords": ["메모"], "shortDescription": "짧은 글", "sortTitle": "정렬",
            "images": [{"id": "1", "fileName": "old.png", "fileStatus": "Uploaded", "imageType": "Screenshot"},
                       {"id": "2", "fileName": "hero.png", "fileStatus": "Uploaded", "imageType": "PromotionalArt16x9"}]},
            "platformOverrides": {}}
    return {"id": "100", "fileUploadUrl": "https://blob.test/a?sig=secret+1", "pricing": {"priceId": "Free"},
            "notesForCertification": "옛 글", "listings": {"ko-KR": listing("메밀메모"), "en-us": listing("MemilMemo")},
            "applicationPackages": [{"id": "9", "fileName": "old.msix", "fileStatus": "Uploaded", "version": "1.0.0.0"}],
            "trailers": [{"id": "7", "videoFileName": "old.mp4", "trailerAssets": {}}]}


@pytest.fixture
def made(tmp_path):
    def file(name, data=b"x"):
        path = tmp_path / name
        path.write_bytes(data)
        return path

    package = tmp_path / "App.msix"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("AppxManifest.xml",
                         '<Package xmlns="urn:x"><Identity Name="A" Version="2.0.0.0" ProcessorArchitecture="x64"/></Package>')
    text = {"description": "앞 문단\n\n- 새 줄", "news": "- 새 소식", "features": ["새 기능"], "short": "짧은 글", "sort": "정렬"}
    return {"notes": "새 글", "packages": [package], "languages": {
        column: {"text": text, "title": "제목", "video": file(f"{column}.mp4"), "thumbnail": file(f"{column}.png"),
                 "shots": [(f"{column}-01-a.png", file(f"{column}-1.png")), (f"{column}-02-b.png", file(f"{column}-2.png"))]}
        for column in ("ko-kr", "en-us")}}


def test_only_the_chosen_parts_change(made):
    before = live()
    new, files = store_submit.build(before, made)
    assert before == live()                                       # 받은 사본은 바꾸지 않는다
    base = new["listings"]["ko-KR"]["baseListing"]                # 스토어가 쓰는 언어 이름을 따른다
    assert [(i["imageType"], i["fileStatus"]) for i in base["images"]] == [
        ("Screenshot", "PendingUpload"), ("Screenshot", "PendingUpload"),
        ("Screenshot", "PendingDelete"), ("PromotionalArt16x9", "Uploaded")]
    assert base["keywords"] == ["메모"] and base["title"] == "메밀메모" and base["features"] == ["새 기능"]
    assert [p["fileStatus"] for p in new["applicationPackages"]] == ["PendingDelete", "PendingUpload"]
    assert [list(t["trailerAssets"]) for t in new["trailers"]] == [["ko-KR"], ["en-us"]]
    assert new["pricing"] == before["pricing"] and new["notesForCertification"] == "새 글"
    named = {p["fileName"] for p in new["applicationPackages"] if p["fileStatus"] == "PendingUpload"}
    for item in new["listings"].values():
        named |= {i["fileName"] for i in item["baseListing"]["images"] if i["fileStatus"] == "PendingUpload"}
    for item in new["trailers"]:
        named.add(item["videoFileName"])
        named |= {i["fileName"] for asset in item["trailerAssets"].values() for i in asset["imageList"]}
    assert named == set(files)                                    # ZIP 에 빠지거나 남는 파일이 없다


def test_a_missing_language_stops(made):
    before = live()
    del before["listings"]["en-us"]
    with pytest.raises(SystemExit):
        store_submit.build(before, made)


def test_the_report_names_what_changes(made):
    before = live()
    new, _ = store_submit.build(before, made)
    text = store_submit.report(before, new, made)
    assert "묶음 삭제 old.msix" in text and "묶음 추가 App.msix 2.0.0.0 x64" in text
    assert "- - 옛 줄" in text and "+ - 새 줄" in text and "[짧은 설명] 같음" in text


class Fake:
    def __init__(self, pending=None, price="Free"):
        self.calls, self.pending, self.live = [], pending, live() | {"pricing": {"priceId": price}}

    def app(self):
        made = {"primaryName": "메밀메모", "hasAdvancedListingPermission": True,
                "lastPublishedApplicationSubmission": {"id": "100"}}
        return made | ({"pendingApplicationSubmission": {"id": self.pending}} if self.pending else {})

    def get(self, number):
        return self.live

    def call(self, method, path="", body=None):
        self.calls.append((method, path))
        if path.endswith("/status"):
            return {"status": "CommitStarted" if len(self.calls) < 3 else "PreProcessing"}
        return (live() | {"id": "200"}) if method == "POST" and path == "/submissions" else (body or {})


@pytest.fixture
def offline(made, monkeypatch, tmp_path):
    sent = []
    monkeypatch.setattr(store_submit, "KEEP", tmp_path / "api")
    monkeypatch.setattr(store_submit, "gather", lambda section, folder: made)
    monkeypatch.setattr(store_submit, "put_blob", lambda url, data, tries=5: sent.append((url, bytes(data))))
    return sent


def test_draft_uploads_but_never_commits(offline, tmp_path, made):
    fake = Fake()
    store_submit.main(["draft", "--section", "1", "--files", str(tmp_path)], fake)
    assert fake.calls == [("POST", "/submissions"), ("PUT", "/submissions/200")]
    assert offline[-1][0].endswith("comp=blocklist") and all("secret%2B1" in url for url, _ in offline)
    whole = tmp_path / "again.zip"
    whole.write_bytes(b"".join(data for _, data in offline[:-1]))
    with zipfile.ZipFile(whole) as archive:
        assert archive.testzip() is None and "App.msix" in archive.namelist()
    kept = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "api").iterdir())
    assert "secret" not in kept and not (tmp_path / "api" / "upload.zip").exists()


@pytest.mark.parametrize("fake", [Fake(pending="300"), Fake(price="Base")])
def test_draft_stops_before_changing_anything(offline, tmp_path, fake):
    with pytest.raises(SystemExit):
        store_submit.main(["draft", "--section", "1", "--files", str(tmp_path)], fake)
    assert fake.calls == [] and offline == []


def test_commit_waits_for_the_answer(monkeypatch, capsys):
    monkeypatch.setattr(store_submit.time, "sleep", lambda seconds: None)
    fake = Fake()
    store_submit.main(["commit", "200"], fake)
    assert fake.calls[0] == ("POST", "/submissions/200/commit") and "PreProcessing" in capsys.readouterr().out


def test_paragraphs_are_joined_but_lists_are_not():
    text = "**제목**\n\n첫 줄 \n둘째 줄\n\n목록\n- 하나\n- 둘"
    assert store_import.joined(text, False) == "제목\n\n첫 줄 둘째 줄\n\n목록\n- 하나\n- 둘"
    assert store_import.joined("一。 \n二。", True) == "一。二。"
