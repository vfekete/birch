import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QColor, QDropEvent, QImage
from PySide6.QtWidgets import QMessageBox

from birch.model import Character, GalleryPicture, Inspiration, Place
from birch.model.story import Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.boards.characters_view import CharactersBoard
from birch.ui.boards.inspirations_board import InspirationsBoard
from birch.ui.boards.pictures import MAX_GALLERY_SIDE
from birch.ui.boards.places_board import PlacesBoard


def image(path, width=2400, height=1200, color="teal"):
    picture = QImage(width, height, QImage.Format.Format_RGB32)
    picture.fill(QColor(color))
    picture.save(str(path))
    return str(path)


@pytest.fixture
def board(qtbot):
    board = CharactersBoard()
    qtbot.addWidget(board)
    board.resize(1100, 800)
    board.show()
    board.set_story(Story(characters=[Character(name="Anna")]))
    board.card_list.setCurrentRow(0)  # as a click on the card: the details show
    return board


def gallery_of(board):
    return board.character_form.gallery


def test_pictures_are_added_with_captions_moved_and_removed(board, tmp_path, monkeypatch):
    gallery, anna = gallery_of(board), board.story.characters[0]
    assert gallery.empty_label.isVisibleTo(gallery) and not gallery.view_button.isEnabled()
    paths = [image(tmp_path / "a.png"), image(tmp_path / "b.jpg", color="red")]
    monkeypatch.setattr(gallery, "ask_picture_paths", lambda: paths)
    gallery.add_button.click()
    assert len(anna.gallery) == 2 and gallery.list.count() == 2
    stored = QImage.fromData(board.story.pictures[anna.gallery[0].picture])
    assert max(stored.width(), stored.height()) == MAX_GALLERY_SIDE  # big enough to look at
    assert gallery.list.currentRow() == 1 and not gallery.later_button.isEnabled()
    gallery.caption_edit.setText("in disguise")
    gallery.caption_edit.textEdited.emit("in disguise")
    assert anna.gallery[1].caption == "in disguise"
    gallery.earlier_button.click()
    assert [item.caption for item in anna.gallery] == ["in disguise", ""]
    assert gallery.list.currentRow() == 0 and not gallery.earlier_button.isEnabled()
    gallery.remove_button.click()
    assert [item.caption for item in anna.gallery] == [""]


def test_unreadable_files_are_reported(board, tmp_path, monkeypatch):
    gallery = gallery_of(board)
    bad = tmp_path / "notes.png"
    bad.write_text("not a picture")
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    assert gallery.add_files([str(bad), image(tmp_path / "ok.png")]) == 1
    assert "notes.png" in warnings[0]


def test_use_as_card_picture_shares_the_image(board, tmp_path, monkeypatch):
    gallery, anna = gallery_of(board), board.story.characters[0]
    monkeypatch.setattr(gallery, "ask_crop", lambda _pixmap: [0.5, 0.5, 2.0])
    gallery.add_files([image(tmp_path / "a.png")])
    gallery.card_button.click()
    assert anna.picture_crop == [0.5, 0.5, 2.0]
    assert anna.picture == anna.gallery[0].picture and not gallery.card_button.isEnabled()
    assert board.card(anna).pixmap is not None
    board.character_form.picture_field.remove_button.click()  # the card picture only
    assert anna.picture == "" and anna.gallery[0].picture in board.story.used_pictures()


def test_galleries_are_saved_and_unused_pictures_dropped(tmp_path):
    anna = Character(name="Anna", gallery=[GalleryPicture(picture="a.jpg", caption="young")])
    cafe = Place(name="Café", gallery=[GalleryPicture(picture="c.jpg")])
    idea = Inspiration(title="Rain", gallery=[GalleryPicture(picture="r.jpg", caption="tram")])
    story = Story(characters=[anna], places=[cafe], inspirations=[idea],
                  pictures={"a.jpg": b"1", "c.jpg": b"2", "r.jpg": b"3", "gone.jpg": b"4"})
    save_story(story, tmp_path / "s.birch")
    loaded = load_story(tmp_path / "s.birch")
    assert loaded.characters[0].gallery[0] == anna.gallery[0]
    assert loaded.inspirations[0].gallery[0].caption == "tram"
    assert set(loaded.pictures) == {"a.jpg", "c.jpg", "r.jpg"}


def test_viewer_steps_through_the_gallery(board, tmp_path):
    gallery = gallery_of(board)
    gallery.add_files([image(tmp_path / f"{name}.png") for name in "abc"])
    gallery.list.setCurrentRow(0)
    gallery.view_current()
    viewer = gallery.viewer
    assert viewer.isVisible() and viewer.counter_label.text() == "1 / 3"
    assert not viewer.previous_button.isEnabled() and viewer.next_button.isEnabled()
    viewer.next_button.click()
    viewer.next_button.click()
    assert viewer.counter_label.text() == "3 / 3" and not viewer.next_button.isEnabled()
    assert viewer.image_label.pixmap() is not None and not viewer.image_label.pixmap().isNull()
    viewer.close()


def test_dropping_image_files_adds_them(board, tmp_path):
    gallery, anna = gallery_of(board), board.story.characters[0]
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(image(tmp_path / "drop.png")), QUrl.fromLocalFile(str(tmp_path / "x.txt"))])
    event = QDropEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
    gallery.list.dropEvent(event)
    assert len(anna.gallery) == 1


def test_read_only_gallery_can_be_looked_at_only(board, tmp_path):
    gallery = gallery_of(board)
    gallery.add_files([image(tmp_path / "a.png")])
    board.set_read_only(True)
    assert not gallery.add_button.isEnabled() and not gallery.remove_button.isEnabled()
    assert gallery.caption_edit.isReadOnly() and gallery.view_button.isEnabled()
    assert gallery.add_files([image(tmp_path / "b.png")]) == 0


def test_places_and_inspirations_have_galleries_and_promotion_copies_it(qtbot, tmp_path):
    places = PlacesBoard()
    qtbot.addWidget(places)
    places.set_story(Story(places=[Place(name="Café")]))
    places.card_list.setCurrentRow(0)
    assert places.place_form.gallery.add_files([image(tmp_path / "c.png")]) == 1
    story = Story(inspirations=[Inspiration(title="Rain")])
    inspirations = InspirationsBoard()
    qtbot.addWidget(inspirations)
    inspirations.set_story(story)
    inspirations.card_list.setCurrentRow(0)
    inspirations.inspiration_form.gallery.add_files([image(tmp_path / "r.png")])
    inspirations.inspiration_form.gallery.caption_edit.textEdited.emit("tram")
    story.inspirations[0].gallery[0].caption = "tram"
    character = inspirations.promote("character")
    assert [(item.picture, item.caption) for item in character.gallery] == \
        [(story.inspirations[0].gallery[0].picture, "tram")]
    assert character.gallery[0].id != story.inspirations[0].gallery[0].id
