import os

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # type: ignore

import karma_widget as kw

BG = (0.03, 0.03, 0.06)
STAGE_W, STAGE_H = 400, 330  # game px
CELL = 74  # showcase cell, game px
SHOWCASE_COLS, SHOWCASE_ROWS = 5, 2
SCALE = 2


def make_pixel_area(w, h, draw):
    area = Gtk.DrawingArea()
    area.set_size_request(w * SCALE, h * SCALE)
    area.connect("draw", lambda _area, ctx: draw(ctx))
    return area


# draw at game resolution, then blow it up nearest-neighbour
def paint_upscaled(ctx, w, h, paint):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    low = cairo.Context(surface)
    low.set_source_rgb(*BG)
    low.paint()
    paint(low)
    ctx.scale(SCALE, SCALE)
    ctx.set_source_surface(surface, 0, 0)
    ctx.get_source().set_filter(cairo.FILTER_NEAREST)
    ctx.paint()


class Playground(Gtk.Window):
    def __init__(self):
        super().__init__(title="Karma playground")
        self.connect("destroy", Gtk.main_quit)
        self.sprite_dir = os.path.join(kw.HERE, "textures")
        self.meter = kw.Meter(5, kw.MAX_KARMA, False, kw.Sprites(self.sprite_dir), True)
        self.speed = 1.0
        self.is_paused = False
        self.pending_time = 0.0
        self.blend = 0.0
        self.last_frame_time = GLib.get_monotonic_time()

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, margin=12)
        self.add(root)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.pack_start(left, False, False, 0)
        self.stage = make_pixel_area(STAGE_W, STAGE_H, self._draw_stage)
        left.pack_start(self.stage, False, False, 0)
        left.pack_start(
            Gtk.Label(label="All symbols — click to jump there", xalign=0),
            False,
            False,
            0,
        )
        self.showcase = make_pixel_area(
            CELL * SHOWCASE_COLS, CELL * SHOWCASE_ROWS, self._draw_showcase
        )
        self.showcase.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.showcase.connect("button-press-event", self._on_showcase_click)
        left.pack_start(self.showcase, False, False, 0)

        root.pack_start(self._build_controls(), False, False, 0)

        GLib.timeout_add(16, self._on_frame)
        self.show_all()

    def _build_controls(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        def add_heading(title):
            label = Gtk.Label(xalign=0)
            label.set_markup(f"<b>{title}</b>")
            box.pack_start(label, False, False, 6)

        def add_button_row(*buttons):
            row = Gtk.Box(spacing=6)
            for text, on_click in buttons:
                button = Gtk.Button(label=text)
                button.connect("clicked", lambda _b, handler=on_click: handler())
                row.pack_start(button, True, True, 0)
            box.pack_start(row, False, False, 0)

        def add_level_picker(initial, label, command):
            row = Gtk.Box(spacing=6)
            spin = Gtk.SpinButton.new_with_range(1, kw.MAX_KARMA, 1)
            spin.set_value(initial)
            button = Gtk.Button(label=label)
            button.connect(
                "clicked",
                lambda _b: self.meter.enqueue(command, spin.get_value_as_int()),
            )
            row.pack_start(spin, False, False, 0)
            row.pack_start(button, True, True, 0)
            box.pack_start(row, False, False, 0)
            return spin

        def add_toggle(text, tooltip, is_active, on_toggle):
            check = Gtk.CheckButton(label=text)
            check.set_tooltip_text(tooltip)
            check.set_active(is_active)
            check.connect("toggled", lambda w: on_toggle(w.get_active()))
            box.pack_start(check, False, False, 0)

        add_heading("Play")
        add_button_row(
            ("Level up", lambda: self.meter.enqueue("up")),
            ("Level down", lambda: self.meter.enqueue("down")),
        )
        add_button_row(
            ("Guard on", lambda: self.meter.enqueue("reinforce")),
            ("Guard lost", lambda: self.meter.enqueue("lose")),
        )
        add_button_row(("Death", lambda: self.meter.enqueue("death")))
        self.level_spin = add_level_picker(self.meter.karma, "Go to level", "set")
        self.cap_spin = add_level_picker(self.meter.cap, "Set max", "max")

        add_heading("Effects")
        add_toggle(
            "Charge swell",
            "Level-up ring slowly expands before it contracts",
            self.meter.should_swell,
            lambda is_on: setattr(self.meter, "should_swell", is_on),
        )
        add_toggle(
            "Shockwaves",
            "Level-up burst and the karma guard rings",
            self.meter.should_show_waves,
            lambda is_on: setattr(self.meter, "should_show_waves", is_on),
        )
        add_toggle(
            "Sprites",
            "Symbols from textures/ (off: vector glyphs)",
            True,
            self._set_sprites_enabled,
        )
        add_toggle(
            "Guard ring",
            "Show the karma guard ring right now, no animation",
            self.meter.is_reinforced,
            self._set_guard_instantly,
        )

        add_heading("Time")
        speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.05, 1.0, 0.05)
        speed.set_value(1.0)
        speed.add_mark(0.25, Gtk.PositionType.BOTTOM, "¼")
        speed.add_mark(0.5, Gtk.PositionType.BOTTOM, "½")
        speed.connect("value-changed", lambda w: setattr(self, "speed", w.get_value()))
        box.pack_start(Gtk.Label(label="Speed", xalign=0), False, False, 0)
        box.pack_start(speed, False, False, 0)
        row = Gtk.Box(spacing=6)
        pause = Gtk.ToggleButton(label="Pause")
        pause.connect("toggled", lambda w: setattr(self, "is_paused", w.get_active()))
        step = Gtk.Button(label="Step")
        step.set_tooltip_text("Advance one 40 Hz tick")
        step.connect("clicked", lambda _b: self._step_one_tick())
        row.pack_start(pause, True, True, 0)
        row.pack_start(step, True, True, 0)
        box.pack_start(row, False, False, 0)

        add_heading("State")
        self.status_label = Gtk.Label(xalign=0)
        self.status_label.set_selectable(True)
        box.pack_start(self.status_label, False, False, 0)
        return box

    def _set_sprites_enabled(self, is_on):
        self.meter.sprites = kw.Sprites(self.sprite_dir if is_on else None)

    def _set_guard_instantly(self, is_on):
        m = self.meter
        m.is_reinforced = m.is_ring_visible = is_on
        m.guard_up_age = m.guard_loss_age = None

    # cut straight to a level, dropping whatever is playing
    def _jump_to_level(self, level):
        m = self.meter
        m.queue.clear()
        m.change = None
        m.waves.clear()
        m.flicker_ticks = 0
        m.glyph_alpha = 1.0
        m.cap = max(m.cap, level)
        m.karma = level
        self.cap_spin.set_value(m.cap)
        self.level_spin.set_value(level)

    def _step_one_tick(self):
        self.meter.tick()
        self.blend = 0.0

    def _on_frame(self):
        now = GLib.get_monotonic_time()
        elapsed = min(0.125, (now - self.last_frame_time) / 1e6)
        self.last_frame_time = now
        if not self.is_paused:
            self.pending_time += elapsed * self.speed
            while self.pending_time >= kw.TICK:
                self.pending_time -= kw.TICK
                self.meter.tick()
            self.blend = self.pending_time / kw.TICK
        self._update_status_label()
        self.stage.queue_draw()
        self.showcase.queue_draw()
        return True

    def _update_status_label(self):
        m = self.meter
        if m.change:
            playing = f"level {m.change.old} → {m.change.new}, tick {m.change.age}"
        elif m.guard_up_age is not None:
            playing = f"karma guard on, tick {m.guard_up_age}"
        elif m.guard_loss_age is not None:
            playing = f"karma guard lost, tick {m.guard_loss_age}"
        else:
            playing = "idle"
        text = (
            f"karma {m.karma} / {m.cap}{'  (guarded)' if m.is_reinforced else ''}\n"
            f"playing: {playing}\nqueued: {len(m.queue)}"
        )
        if self.status_label.get_text() != text:
            self.status_label.set_text(text)

    def _draw_stage(self, ctx):
        cx, cy = STAGE_W / 2, STAGE_H / 2 + 28

        def paint(low):
            low.save()
            low.translate(cx - kw.CENTER_X, cy - kw.CENTER_Y)
            self.meter.draw(low, self.blend)
            low.restore()
            low.set_antialias(cairo.ANTIALIAS_NONE)
            for wave in self.meter.waves:
                wave.draw(low, cx, cy, self.blend)

        paint_upscaled(ctx, STAGE_W, STAGE_H, paint)

    def _draw_showcase(self, ctx):
        m = self.meter

        def paint(low):
            low.set_antialias(cairo.ANTIALIAS_NONE)
            low.set_line_cap(cairo.LINE_CAP_SQUARE)
            for i in range(kw.MAX_KARMA):
                level = i + 1
                x = (i % SHOWCASE_COLS) * CELL + CELL / 2
                y = (i // SHOWCASE_COLS) * CELL + CELL / 2
                is_unlocked = level <= m.cap
                m.draw_glyph(low, level, x, y, 1.0 if is_unlocked else 0.3)
                low.set_source_rgba(*kw.BONE, 0.6)
                low.move_to(x - CELL / 2 + 3, y - CELL / 2 + 9)
                low.set_font_size(8)
                low.show_text(str(level))
                if level == m.karma:
                    low.set_source_rgba(*kw.BONE, 0.8)
                    low.set_line_width(1.0)
                    low.rectangle(
                        x - CELL / 2 + 1.5, y - CELL / 2 + 1.5, CELL - 3, CELL - 3
                    )
                    low.stroke()

        paint_upscaled(ctx, CELL * SHOWCASE_COLS, CELL * SHOWCASE_ROWS, paint)

    def _on_showcase_click(self, _widget, event):
        col = int(event.x / SCALE // CELL)
        row = int(event.y / SCALE // CELL)
        if 0 <= col < SHOWCASE_COLS and 0 <= row < SHOWCASE_ROWS:
            self._jump_to_level(row * SHOWCASE_COLS + col + 1)


def main():
    Playground()
    Gtk.main()


if __name__ == "__main__":
    main()
