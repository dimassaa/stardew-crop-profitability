import json

from scripts.fetch import wiki_api_url
from scripts.raw import RawDoc, load_raw, load_raw_dir, save_raw, sha256_text


def make_doc(**overrides):
    fields = dict(
        name="crops",
        content="x",
        source_url="u",
        source_version="v",
        fetched_at="2026-12-08T00:00:00Z",
        sha256=sha256_text("x"),
    )
    fields.update(overrides)
    return RawDoc(**fields)


def test_save_raw_roundtrip(tmp_path):
    doc = make_doc()
    save_raw(tmp_path / "crops.json", doc)
    assert load_raw(tmp_path / "crops.json") == doc


def test_save_raw_writes_envelope_with_expected_keys(tmp_path):
    save_raw(tmp_path / "crops.json", make_doc())
    envelope = json.loads((tmp_path / "crops.json").read_text(encoding="utf-8"))
    assert set(envelope) == {
        "name",
        "content",
        "source_url",
        "source_version",
        "fetched_at",
        "sha256",
    }
    assert envelope["content"] == "x"


def test_load_raw_accepts_bom(tmp_path):
    p = tmp_path / "sve.json"
    p.write_text(
        '\ufeff{"name": "x", "content": "y", "source_url": "u",'
        ' "source_version": "v", "fetched_at": "t", "sha256": "s"}',
        encoding="utf-8",
    )
    assert load_raw(p).content == "y"


def test_load_raw_dir_keys_by_name_and_skips_meta(tmp_path):
    save_raw(tmp_path / "crops.json", make_doc(name="crops"))
    save_raw(tmp_path / "objects.json", make_doc(name="objects", content="o"))
    (tmp_path / "meta.json").write_text('{"fetched_at": "t"}', encoding="utf-8")
    docs = load_raw_dir(tmp_path)
    assert set(docs) == {"crops", "objects"}
    assert docs["objects"].content == "o"


def test_wiki_api_url_pins_prop():
    url = wiki_api_url("Crop_Growth_Calendars")
    assert "Crop_Growth_Calendars" in url and "format=json" in url
