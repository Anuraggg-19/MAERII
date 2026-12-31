"""Uploads: real type, limits, hidden location removed, private, and no leftovers."""
import io
import struct
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from app.tekaim import media
from tests.tekaim.test_contributions import start

PLACE = b"+20.2961+085.8245/"


def photo(color="green", fmt="JPEG", size=(40, 20), **options):
    out = io.BytesIO()
    Image.new(options.pop("mode", "RGB"), size, color).save(out, fmt, **options)
    return out.getvalue()


def photo_with_location():
    exif = Image.Exif()
    exif[0x0112] = 6  # rotated phone photo
    exif[0x010F] = "SecretPhone"
    exif.get_ifd(0x8825)[29] = "2026:01:01"
    return photo(exif=exif)


def box(kind, content=b""):
    return struct.pack(">I4s", 8 + len(content), kind) + content


def recording(handler=b"vide", brand=b"isom", extra=b""):
    track = box(b"trak", box(b"mdia", box(b"hdlr", b"\0" * 8 + handler + b"\0" * 12)) + box(b"udta", PLACE))
    movie = box(b"moov", track + box(b"udta", box(b"\xa9xyz", PLACE)) + box(b"meta", PLACE))
    return box(b"ftyp", brand + b"\0" * 8) + movie + box(b"mdat", b"sound and pictures" + extra)


PDF = b"%PDF-1.4 sample"
MP3 = b"ID3" + b"\0" * 50


@pytest.fixture
def draft(login):
    client = login("coord")
    return client, start(client)


def upload(client, draft, data, caption="", **params):
    params = {"stage": "raw", "people_agreed": "true", **params}
    url = f"/api/tekaim/contributions/{draft['contribution_id']}/media"
    return client.post(url, params=params, content=data, headers={"x-caption": caption})


def media_in(client, draft):
    return client.get(f"/api/tekaim/contributions/{draft['contribution_id']}").json()["contribution"]["media"]


@pytest.mark.parametrize("data,kind,mime", [
    (photo(), "photo", "image/jpeg"),
    (photo(fmt="PNG", mode="RGBA", color=(0, 0, 0, 0)), "photo", "image/jpeg"),
    (photo(fmt="WEBP"), "photo", "image/jpeg"),
    (recording(), "video", "video/mp4"),
    (recording(brand=b"qt  "), "video", "video/quicktime"),
    (recording(b"soun", b"M4A "), "audio", "audio/mp4"),
    (recording(b"soun"), "audio", "audio/mp4"),  # voice recorder labelled as video
    (b"\x1aE\xdf\xa3....webm" + b"\0" * 9, "video", "video/webm"),
    (MP3, "audio", "audio/mpeg"), (b"\xff\xfb\x90\0", "audio", "audio/mpeg"),
    (b"OggS" + b"\0" * 9, "audio", "audio/ogg"), (b"RIFF\0\0\0\0WAVEfmt ", "audio", "audio/wav"),
    (PDF, "document", "application/pdf"),
])
def test_accepted_files_open_again(draft, media_dir, data, kind, mime):
    client, item = draft
    response = upload(client, item, data, caption="%E0%A4%AE%E0%A4%B9%E0%A5%81%E0%A4%86", private="true")
    assert response.status_code == 201, response.text
    saved = response.json()["media"]
    assert (saved["kind"], saved["mime"], saved["caption"], saved["private"]) == (kind, mime, "महुआ", True)
    assert media_in(client, item) == [saved]
    opened = client.get(f"/api/tekaim/media/{saved['media_id']}")
    assert opened.status_code == 200 and len(opened.content) == saved["size"]
    assert opened.headers["content-type"] == mime and opened.headers["x-content-type-options"] == "nosniff"
    assert opened.headers["content-disposition"].startswith("attachment" if kind == "document" else "inline")
    assert [f.name for f in media_dir.iterdir()] == [saved["media_id"]]


@pytest.mark.parametrize("data", [
    b"", b"MZ program", b"<html><script>alert(1)</script></html>", b"<svg xmlns='x'/>", b"PK\x03\x04 zip",
    box(b"ftyp", b"heic" + b"\0" * 8), photo()[:200], b"\xff\xd8\xffnot a photo",
    recording()[:60], box(b"ftyp", b"isom" + b"\0" * 8),
])
def test_other_and_damaged_files_are_refused_without_leftovers(draft, media_dir, data):
    client, item = draft
    assert upload(client, item, data).status_code == 422
    assert media_in(client, item) == [] and list(media_dir.iterdir()) == []


def test_photo_location_and_device_are_removed_but_rotation_kept(draft):
    client, item = draft
    original = photo_with_location()
    assert b"SecretPhone" in original
    saved = upload(client, item, original).json()["media"]
    content = client.get(f"/api/tekaim/media/{saved['media_id']}").content
    image = Image.open(io.BytesIO(content))
    assert b"SecretPhone" not in content and not image.getexif()
    assert image.size == (20, 40)


def test_video_location_is_removed_and_the_recording_kept(draft):
    client, item = draft
    original = recording()
    assert original.count(PLACE) == 3
    saved = upload(client, item, original).json()["media"]
    content = client.get(f"/api/tekaim/media/{saved['media_id']}").content
    assert PLACE not in content and len(content) == len(original)
    assert content.endswith(b"sound and pictures")


def test_size_limits(draft, media_dir, monkeypatch):
    client, item = draft
    for kind, data in (("document", PDF), ("video", recording(extra=b"x" * 6000)), ("photo", photo())):
        limit = {**media.LIMITS[kind], "max_bytes": len(data)}
        monkeypatch.setitem(media.LIMITS, kind, limit)
        assert upload(client, item, data).status_code == 201
        monkeypatch.setitem(media.LIMITS, kind, {**limit, "max_bytes": len(data) - 1, "max_count": 9})
        refused = upload(client, item, data)
        assert refused.status_code == 422 and "too big" in refused.json()["detail"]
    assert len(list(media_dir.iterdir())) == 3


def test_large_upload_stops_early():
    incoming = media.Incoming(io.BytesIO())
    incoming.write(PDF + b"\0" * media.HEAD)
    with pytest.raises(media.MediaError):
        for _ in range(11):
            incoming.write(b"\0" * media.MB)
    assert incoming.size < 11 * media.MB


def test_huge_dimensions_are_refused(draft, monkeypatch):
    monkeypatch.setattr(media, "MAX_PIXELS", 100)
    assert "too many pixels" in upload(*draft, photo()).json()["detail"]


def test_count_limits_share_audio_and_documents(draft):
    client, item = draft
    assert [upload(client, item, photo(c)).status_code for c in ("red", "blue", "white", "black", "pink", "gray")] \
        == [201] * 5 + [422]
    assert upload(client, item, recording()).status_code == 201
    assert upload(client, item, recording(extra=b"2")).status_code == 422
    assert upload(client, item, PDF).status_code == 201
    assert upload(client, item, MP3).status_code == 201
    assert upload(client, item, PDF + b"2").status_code == 422


def test_same_file_twice_is_refused(draft, media_dir):
    client, item = draft
    assert [upload(client, item, PDF).status_code for _ in range(2)] == [201, 422]
    assert len(list(media_dir.iterdir())) == 1


def test_parallel_uploads_cannot_pass_the_limit(draft, store):
    if type(store).__name__ == "MemoryStore":
        pytest.skip("Concurrency is a database guarantee")
    _, item = draft
    def add(name):
        record = {"media_id": name, "contribution_id": item["contribution_id"], "kind": "video", "sha256": name}
        return store.add_media(record, ["video"], 1)
    with ThreadPoolExecutor(8) as pool:
        for turn in range(30):
            added = [r for r in pool.map(add, [f"{turn}-{i}" for i in range(8)]) if r]
            assert len(added) == 1
            store.delete_media(added[0]["media_id"])


def test_people_must_have_agreed_and_details_are_checked(draft):
    client, item = draft
    assert "recognised" in upload(client, item, PDF, people_agreed="false").json()["detail"]
    assert upload(client, item, PDF, stage="unknown").status_code == 422
    assert upload(client, item, PDF, caption="x" * 301).status_code == 422


def test_media_is_private_to_the_recorder(draft, login):
    client, item = draft
    url = f"/api/tekaim/media/{upload(client, item, PDF).json()['media']['media_id']}"
    for username, status in (("coord2", 404), ("expert", 404), ("reviewer", 403), ("admin", 403)):
        other = login(username)
        # Reviewers may open files, but never those of a draft.
        assert other.get(url).status_code == (404 if username == "reviewer" else status)
        assert other.delete(url).status_code == status
        assert other.patch(url, json={"private": False}).status_code == status
        assert upload(other, item, MP3).status_code == status
    assert client.get("/api/tekaim/media/missing").status_code == 404


def test_change_privacy_and_delete(draft, media_dir):
    client, item = draft
    url = f"/api/tekaim/media/{upload(client, item, PDF).json()['media']['media_id']}"
    assert client.patch(url, json={"private": True}).json()["media"]["private"] is True
    assert media_in(client, item)[0]["private"] is True
    assert client.delete(url).json() == {"deleted": True}
    assert client.get(url).status_code == 404 and list(media_dir.iterdir()) == []


def test_deleting_a_draft_deletes_its_files(draft, media_dir, store):
    client, item = draft
    media_id = upload(client, item, PDF).json()["media"]["media_id"]
    assert client.delete(f"/api/tekaim/contributions/{item['contribution_id']}").status_code == 200
    assert store.get_media(media_id) is None and list(media_dir.iterdir()) == []


def test_withdrawn_consent_stops_uploads_but_allows_deleting(draft):
    client, item = draft
    url = f"/api/tekaim/media/{upload(client, item, PDF).json()['media']['media_id']}"
    client.post(f"/api/tekaim/profiles/{item['profile_id']}/withdraw")
    assert upload(client, item, MP3).status_code == 422
    assert client.delete(url).status_code == 200


def test_storage_problems_leave_nothing_behind(draft, media_dir, store, monkeypatch):
    client, item = draft
    def full(*_):
        raise OSError("disk full at /secret")
    with monkeypatch.context() as patch:
        patch.setattr(media.LocalFiles, "keep", full)
        failed = upload(client, item, PDF)
    assert failed.status_code == 503 and "secret" not in failed.text
    with monkeypatch.context() as patch:
        patch.setattr(store, "add_media", full, raising=False)
        assert upload(client, item, PDF).status_code == 503
    assert media_in(client, item) == [] and list(media_dir.iterdir()) == []


def test_options_include_limits(login):
    assert login("expert").get("/api/tekaim/options").json()["media"]["limits"]["photo"]["max_count"] == 5
