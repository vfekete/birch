import json
import zipfile

import pytest

from birch.model import Character, Event, Place, Relationship, Story, Timeline, TimelineEdge, TimelineNode
from birch.storage import birch_file
from birch.storage.birch_file import BirchFileError, backup_path, load_story, save_story


def sample_story() -> Story:
    alice = Character(name="Alice", age="34", nature="curious", notes="ex-spy")
    bob = Character(name="Bob")
    cafe = Place(name="Café Roma", description="smoky", character_ids=[alice.id, bob.id])
    meeting = Event(title="First meeting", character_ids=[alice.id, bob.id], place_id=cafe.id)
    node_a = TimelineNode(title="Meeting", start=1.0, end=2.0, event_id=meeting.id)
    node_b = TimelineNode(title="Betrayal", start=5.0, end=6.0, lane=1)
    timeline = Timeline(name="Main", nodes=[node_a, node_b], edges=[TimelineEdge(node_a.id, node_b.id, "leads to")])
    return Story(
        title="Snow Day",
        manuscript_html="<h1>Chapter 1</h1><p>Žltý kôň — ünïcödé</p>",
        characters=[alice, bob],
        places=[cafe],
        events=[meeting],
        relationships=[Relationship(alice.id, bob.id, "friends")],
        timelines=[timeline, Timeline(name="Alternative")],
        document_settings={"cursor_position": 12},
    )


def test_round_trip_keeps_everything(tmp_path):
    story = sample_story()
    path = tmp_path / "story.birch"
    save_story(story, path)
    loaded = load_story(path)
    assert loaded.title == "Snow Day"
    assert loaded.manuscript_html == story.manuscript_html
    assert loaded.characters == story.characters
    assert loaded.places == story.places
    assert loaded.events == story.events
    assert loaded.relationships == story.relationships
    assert loaded.timelines == story.timelines
    assert loaded.document_settings["cursor_position"] == 12
    assert loaded.document_settings["created"]


def test_file_layout(tmp_path):
    path = tmp_path / "story.birch"
    save_story(sample_story(), path)
    with zipfile.ZipFile(path) as archive:
        assert set(archive.namelist()) == set(birch_file.REQUIRED_MEMBERS)
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["format"] == birch_file.FORMAT_VERSION
    assert manifest["title"] == "Snow Day"


def test_second_save_keeps_backup_and_created_date(tmp_path):
    path = tmp_path / "story.birch"
    story = sample_story()
    save_story(story, path)
    created = load_story(path).document_settings["created"]
    story.manuscript_html = "<p>changed</p>"
    save_story(story, path)
    assert load_story(backup_path(path)).manuscript_html == sample_story().manuscript_html
    reloaded = load_story(path)
    assert reloaded.manuscript_html == "<p>changed</p>"
    assert reloaded.document_settings["created"] == created


def test_failed_save_leaves_original_and_no_temp_files(tmp_path, monkeypatch):
    path = tmp_path / "story.birch"
    save_story(sample_story(), path)
    original = path.read_bytes()

    def broken_replace(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(birch_file.os, "replace", broken_replace)
    with pytest.raises(BirchFileError, match="No space left"):
        save_story(Story(manuscript_html="<p>new</p>"), path)
    assert path.read_bytes() == original
    assert sorted(p.name for p in tmp_path.iterdir()) == ["story.birch", "story.birch.bak"]


def test_unknown_fields_are_ignored_and_missing_get_defaults(tmp_path):
    path = tmp_path / "story.birch"
    save_story(sample_story(), path)
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    entities = json.loads(members["entities.json"])
    entities["characters"][0]["future_field"] = "ignored"
    del entities["characters"][0]["notes"]
    members["entities.json"] = json.dumps(entities).encode()
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    alice = load_story(path).characters[0]
    assert alice.name == "Alice" and alice.notes == ""


@pytest.mark.parametrize(
    "content, message",
    [
        (b"not a zip at all", "damaged or not a Birch story"),
        (None, "does not exist"),
    ],
)
def test_bad_files_give_readable_errors(tmp_path, content, message):
    path = tmp_path / "bad.birch"
    if content is not None:
        path.write_bytes(content)
    with pytest.raises(BirchFileError, match=message):
        load_story(path)


def write_zip(path, members):
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in members.items():
            archive.writestr(name, text)


def test_zip_without_manifest_is_rejected(tmp_path):
    path = tmp_path / "other.birch"
    write_zip(path, {"readme.txt": "hello"})
    with pytest.raises(BirchFileError, match="not a Birch story"):
        load_story(path)


def test_newer_format_is_rejected(tmp_path):
    path = tmp_path / "future.birch"
    write_zip(path, {"manifest.json": json.dumps({"format": 99, "app_version": "9.0.0"})})
    with pytest.raises(BirchFileError, match="newer Birch"):
        load_story(path)


def test_incomplete_file_is_rejected(tmp_path):
    path = tmp_path / "partial.birch"
    write_zip(path, {"manifest.json": json.dumps({"format": 1}), "manuscript.html": ""})
    with pytest.raises(BirchFileError, match="incomplete"):
        load_story(path)


def test_damaged_json_is_rejected(tmp_path):
    path = tmp_path / "story.birch"
    save_story(sample_story(), path)
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    members["entities.json"] = b"{broken"
    write_zip(path, members)
    with pytest.raises(BirchFileError, match="damaged story data"):
        load_story(path)


def test_older_format_is_migrated(tmp_path, monkeypatch):
    path = tmp_path / "old.birch"
    save_story(sample_story(), path)
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name).decode() for name in archive.namelist()}
    manifest = json.loads(members["manifest.json"])
    manifest["format"] = 0
    members["manifest.json"] = json.dumps(manifest)
    members["manuscript.html"] = "<p>old wording</p>"
    write_zip(path, members)

    def upgrade(old):
        return old | {"manuscript.html": old["manuscript.html"].replace("old", "new")}

    monkeypatch.setitem(birch_file.MIGRATIONS, 0, upgrade)
    assert load_story(path).manuscript_html == "<p>new wording</p>"
