"""Framing a card picture: which square of it the card shows."""

import pytest
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, QWheelEvent
from PySide6.QtWidgets import QApplication

from birch.model import Character, Inspiration
from birch.model.story import Story
from birch.ui.boards.gallery import THUMBNAIL, fitted_thumbnail
from birch.ui.boards.inspirations_board import InspirationsBoard
from birch.ui.boards.characters_view import CharactersView
from birch.ui.boards.picture_frame import FRAME_SIDE, PictureFrameDialog
from birch.ui.boards.pictures import MAX_ZOOM, PixmapCache, crop_rect, encode_picture
from tests.test_tooltips import missing_tips

WIDE = QSize(800, 400)


def two_halves() -> QImage:
    """Red on the left, blue on the right."""
    image = QImage(WIDE, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    painter = QPainter(image)
    painter.fillRect(400, 0, 400, 400, QColor("blue"))
    painter.end()
    return image


@pytest.fixture
def dialog(qtbot):
    dialog = PictureFrameDialog(QPixmap.fromImage(two_halves()), [])
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


@pytest.fixture
def form(qtbot, tmp_path):
    two_halves().save(str(tmp_path / "wide.png"))
    view = CharactersView()
    qtbot.addWidget(view)
    view.show()
    view.set_story(Story(characters=[Character(name="Anna")]))
    view.board.select(view.board.story.characters[0].id)
    yield view.board.character_form  # the view must outlive the test


def rect_of(crop) -> tuple:
    return tuple(round(value, 3) for value in crop_rect(WIDE, crop).getRect())


def test_crop_is_a_square_that_stays_on_the_picture():
    assert rect_of([]) == (200, 0, 400, 400)
    assert rect_of([0, 0, 1]) == (0, 0, 400, 400)  # pushed back in
    assert rect_of([1, 1, 2]) == (600, 200, 200, 200)
    assert rect_of([0, 0, 0.01]) == (0, -200, 800, 800)  # the whole picture, empty above and below


def test_framed_pixmap_shows_the_chosen_part():
    pictures = {"a.jpg": encode_picture(two_halves())[0]}
    cache = PixmapCache()
    left = cache.framed("a.jpg", pictures, [0.25, 0.5, 1.0]).toImage()
    right = cache.framed("a.jpg", pictures, [0.75, 0.5, 1.0]).toImage()
    assert left.pixelColor(200, 200).red() > 240 and right.pixelColor(200, 200).blue() > 240
    whole = cache.framed("a.jpg", pictures, [0.5, 0.5, 0.5]).toImage()
    assert whole.width() == whole.height()
    assert whole.pixelColor(whole.width() // 2, 5).alpha() == 0
    assert whole.pixelColor(5, whole.height() // 2).red() > 240
    assert cache.framed("missing", pictures, []) is None


def test_dialog_buttons_and_slider(dialog):
    assert dialog.crop() == [0.5, 0.5, 1.0] and not dialog.fill_button.isEnabled()
    dialog.whole_button.click()
    assert dialog.crop() == [0.5, 0.5, 0.5] and dialog.slider.value() == 0
    assert not dialog.whole_button.isEnabled() and dialog.fill_button.isEnabled()
    dialog.slider.setValue(dialog.slider.maximum())
    assert dialog.crop()[2] == pytest.approx(MAX_ZOOM)
    dialog.fill_button.click()
    assert dialog.crop() == [0.5, 0.5, 1.0]
    assert missing_tips(dialog) == []


def test_dragging_moves_the_picture(dialog, qtbot):
    canvas = dialog.canvas
    middle = canvas.rect().center()
    qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=middle)
    qtbot.mouseMove(canvas, middle + QPoint(FRAME_SIDE // 4, 30))
    qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton)
    assert dialog.crop() == pytest.approx([0.375, 0.5, 1.0])  # a quarter of 400 px; no room up or down


def test_wheel_zooms_at_the_mouse(dialog):
    canvas = dialog.canvas
    at = canvas.frame().topLeft()
    before = crop_rect(WIDE, canvas.crop).topLeft()
    QApplication.sendEvent(canvas, QWheelEvent(at, canvas.mapToGlobal(at), QPoint(), QPoint(0, 240),
                                               Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                               Qt.ScrollPhase.NoScrollPhase, False))
    after = crop_rect(WIDE, canvas.crop).topLeft()
    assert canvas.crop[2] > 1.3 and (after - before).manhattanLength() < 0.01


def test_choosing_frames_first_and_cancel_keeps_the_old(form, tmp_path, monkeypatch):
    field, anna = form.picture_field, form.entity
    assert not field.adjust_button.isEnabled()
    monkeypatch.setattr(field, "ask_picture_path", lambda: str(tmp_path / "wide.png"))
    monkeypatch.setattr(field, "ask_crop", lambda pixmap, crop: None)
    field.choose_button.click()
    assert anna.picture == ""
    monkeypatch.setattr(field, "ask_crop", lambda pixmap, crop: [0.25, 0.5, 1.0])
    field.choose_button.click()
    first = anna.picture
    assert first and anna.picture_crop == [0.25, 0.5, 1.0] and field.adjust_button.isEnabled()

    asked, changes = [], []
    field.changed.connect(lambda: changes.append(True))
    monkeypatch.setattr(field, "ask_crop", lambda pixmap, crop: asked.append(crop) or [0.75, 0.5, 1.0])
    field.adjust_button.click()
    assert asked == [[0.25, 0.5, 1.0]] and anna.picture == first and changes == [True]
    assert form.card_for(anna).pixmap.toImage().pixelColor(200, 200).blue() > 240

    form.set_read_only(True)
    assert not field.adjust_button.isEnabled()
    form.set_read_only(False)
    field.remove_button.click()
    assert anna.picture_crop == [] and not field.adjust_button.isEnabled()


def test_cancel_in_the_gallery_changes_nothing(form, tmp_path, monkeypatch):
    form.gallery.add_files([str(tmp_path / "wide.png")])
    monkeypatch.setattr(form.gallery, "ask_crop", lambda _pixmap: None)
    form.gallery.card_button.click()
    assert form.entity.picture == "" and form.gallery.card_button.isEnabled()


def test_frame_is_saved_and_goes_with_a_promoted_inspiration(qtbot, tmp_path):
    rain = Inspiration(title="Rain", picture="r.jpg", picture_crop=[0.25, 0.5, 1.5])
    story = Story(inspirations=[rain], pictures={"r.jpg": encode_picture(two_halves())[0]})
    loaded = Story()
    loaded.load_entities(story.entities_to_dict())
    assert loaded.inspirations[0].picture_crop == [0.25, 0.5, 1.5]
    old = story.entities_to_dict()
    del old["inspirations"][0]["picture_crop"]  # a story from before 1.12
    loaded.load_entities(old)
    assert loaded.inspirations[0].picture_crop == []

    board = InspirationsBoard()
    qtbot.addWidget(board)
    board.set_story(story)
    board.select(rain.id)
    assert board.promote("place").picture_crop == [0.25, 0.5, 1.5]


def test_gallery_thumbnail_shows_the_whole_picture():
    thumbnail = fitted_thumbnail(QPixmap.fromImage(two_halves()), THUMBNAIL).toImage()
    assert thumbnail.size() == QSize(THUMBNAIL, THUMBNAIL)
    assert thumbnail.pixelColor(2, THUMBNAIL // 2).red() > 240
    assert thumbnail.pixelColor(THUMBNAIL - 3, THUMBNAIL // 2).blue() > 240
    assert thumbnail.pixelColor(THUMBNAIL // 2, 5).alpha() == 0
