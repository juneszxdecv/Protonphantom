from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib, Gtk

from .i18n import tr
from .models import Game


def label(text: str = "", css: str | None = None, xalign: float = 0, **kwargs) -> Gtk.Label:
    widget = Gtk.Label(label=tr(text), xalign=xalign, **kwargs)
    if css:
        for class_name in css.split():
            widget.add_css_class(class_name)
    return widget


def box(vertical: bool = False, spacing: int = 0, css: str | None = None) -> Gtk.Box:
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)
    if css:
        for class_name in css.split():
            widget.add_css_class(class_name)
    return widget


def icon(name: str, size: int = 16) -> Gtk.Image:
    image = Gtk.Image.new_from_icon_name(name)
    image.set_pixel_size(size)
    return image


def button(text: str, css: str = "secondary-button", icon_name: str | None = None) -> Gtk.Button:
    widget = Gtk.Button()
    widget.add_css_class(css)
    content = box(spacing=8)
    content.set_halign(Gtk.Align.CENTER)
    if icon_name:
        content.append(icon(icon_name))
    content.append(label(text, xalign=0.5))
    widget.set_child(content)
    return widget


def clear(widget: Gtk.Box) -> None:
    while child := widget.get_first_child():
        widget.remove(child)


def scaled_picture(path: Path, width: int, height: int) -> Gtk.Picture:
    try:
        source = GdkPixbuf.Pixbuf.new_from_file(str(path))
        source_width = source.get_width()
        source_height = source.get_height()
        target_ratio = width / height
        source_ratio = source_width / source_height
        if source_ratio > target_ratio:
            crop_width = int(source_height * target_ratio)
            source = source.new_subpixbuf((source_width - crop_width) // 2, 0, crop_width, source_height)
        elif source_ratio < target_ratio:
            crop_height = int(source_width / target_ratio)
            source = source.new_subpixbuf(0, (source_height - crop_height) // 2, source_width, crop_height)
        pixels = source.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)
        widget = Gtk.Picture.new_for_pixbuf(pixels)
    except GLib.Error:
        widget = Gtk.Picture.new_for_filename(str(path))
    widget.set_content_fit(Gtk.ContentFit.FILL)
    widget.set_can_shrink(True)
    return widget


def backdrop_picture(path: Path) -> Gtk.Picture:
    pixels = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 1920, 1080, True)
    widget = Gtk.Picture.new_for_pixbuf(pixels)
    widget.set_content_fit(Gtk.ContentFit.COVER)
    widget.set_can_shrink(True)
    return widget


def margins(widget: Gtk.Widget, value: int) -> None:
    for method in ["set_margin_top", "set_margin_bottom", "set_margin_start", "set_margin_end"]:
        getattr(widget, method)(value)


def heading(title: str, subtitle: str = "") -> Gtk.Box:
    result = box(True, 7)
    result.append(label(title, "page-title"))
    if subtitle:
        result.append(label(subtitle, "page-subtitle", wrap=True))
    return result


def game_dropdown(games: list[Game], selected_id: str | None = None) -> tuple[Gtk.DropDown, list[Game]]:
    names = [game.name for game in games] or [tr("Nenhum jogo detectado")]
    dropdown = Gtk.DropDown.new_from_strings(names)
    dropdown.set_hexpand(True)
    for index, game in enumerate(games):
        if game.app_id == selected_id:
            dropdown.set_selected(index)
            break
    return dropdown, games
