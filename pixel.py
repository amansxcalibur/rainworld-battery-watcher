import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
import cairo
import math
import time
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
from gi.repository import Gdk
import cairo
import math
import time


class RainWorldKarmaAll(Gtk.Window):
    def __init__(self):
        super().__init__(title="Rain World Karma Cycles")
        self.set_default_size(500, 500)

        self.pixel_size = 6
        self.start_time = time.time()

        self.current_karma = 1

        drawing_area = Gtk.DrawingArea()
        drawing_area.connect("draw", self.on_draw)
        self.add(drawing_area)

        self.connect("key-press-event", self.on_key_press)

        GLib.timeout_add(16, lambda: [drawing_area.queue_draw(), True][1])

    def draw_k1_wrath(self, ctx, cx, cy, r):
        ctx.arc(cx, cy, r, 0, 2 * math.pi)
        ctx.stroke()
        ctx.move_to(cx - r * 0.7, cy - r * 0.2)
        ctx.line_to(cx + r * 0.7, cy - r * 0.2)
        ctx.stroke()
        ctx.arc(cx + r * 0.1, cy + r * 0.1, r * 0.35, 1.2 * math.pi, 0.1 * math.pi)
        ctx.stroke()
        ctx.arc(cx - r * 0.15, cy + r * 0.2, r * 0.15, 0, math.pi)
        ctx.stroke()

    def draw_k2_lust(self, ctx, cx, cy, r):
        ctx.arc(cx, cy, r, 0, 2 * math.pi)
        ctx.stroke()
        ctx.move_to(cx, cy - r * 0.6)
        ctx.line_to(cx, cy + r * 0.2)
        ctx.stroke()
        ctx.move_to(cx, cy + r * 0.2)
        ctx.line_to(cx - r * 0.4, cy + r * 0.7)
        ctx.stroke()
        ctx.move_to(cx, cy + r * 0.2)
        ctx.line_to(cx + r * 0.4, cy + r * 0.7)
        ctx.stroke()

    def draw_k3_companionship(self, ctx, cx, cy, r):
        ctx.arc(cx, cy, r, 0, 2 * math.pi)
        ctx.stroke()
        ctx.move_to(cx - r * 0.25, cy - r * 0.5)
        ctx.line_to(cx - r * 0.25, cy + r * 0.5)
        ctx.move_to(cx + r * 0.25, cy - r * 0.5)
        ctx.line_to(cx + r * 0.25, cy + r * 0.5)
        ctx.stroke()

    def draw_k4_gluttony(self, ctx, cx, cy, r):
        ctx.arc(cx, cy, r, 0, 2 * math.pi)
        ctx.stroke()
        ctx.move_to(cx - r * 0.45, cy - r * 0.45)
        ctx.line_to(cx + r * 0.45, cy - r * 0.45)
        ctx.stroke()
        ctx.move_to(cx - r * 0.45, cy - r * 0.15)
        ctx.line_to(cx + r * 0.45, cy - r * 0.15)
        ctx.stroke()
        ctx.move_to(cx - r * 0.45, cy + r * 0.15)
        ctx.line_to(cx + r * 0.45, cy + r * 0.15)
        ctx.stroke()
        ctx.move_to(cx - r * 0.45, cy + r * 0.45)
        ctx.line_to(cx + r * 0.45, cy + r * 0.45)
        ctx.stroke()
        ctx.move_to(cx, cy - r * 0.45)
        ctx.line_to(cx, cy + r * 0.45)
        ctx.stroke()

    def draw_k5_survival(self, ctx, cx, cy, r):
        ctx.arc(cx, cy, r, 0, 2 * math.pi)
        ctx.stroke()
        ctx.move_to(cx - r * 0.5, cy - r * 0.2)
        ctx.line_to(cx + r * 0.05, cy - r * 0.42)

        ctx.line_to(cx + r * 0.5, cy - r * 0.2)
        ctx.stroke()

    def draw_k6_unlight(self, ctx, cx, cy, r):
        ctx.arc(cx, cy + r * 0.1, r * 0.5, math.pi, 2 * math.pi)
        ctx.stroke()
        ctx.move_to(cx - r * 0.5, cy + r * 0.1)
        ctx.line_to(cx + r * 0.5, cy + r * 0.1)
        ctx.move_to(cx, cy - r * 0.4)
        ctx.line_to(cx, cy + r * 0.6)
        ctx.stroke()

    def draw_k7_monk(self, ctx, cx, cy, r):
        ctx.move_to(cx, cy - r * 0.5)
        ctx.line_to(cx, cy + r * 0.5)
        ctx.stroke()
        ctx.arc(cx - r * 0.3, cy, r * 0.3, 1.5 * math.pi, 0)
        ctx.stroke()
        ctx.arc(cx + r * 0.3, cy, r * 0.3, math.pi, 1.5 * math.pi)
        ctx.stroke()

    def draw_k8_hunter(self, ctx, cx, cy, r):
        ctx.move_to(cx - r * 0.6, cy - r * 0.2)
        ctx.line_to(cx + r * 0.6, cy - r * 0.2)
        ctx.stroke()
        ctx.arc(cx - r * 0.3, cy, r * 0.3, 0, math.pi)
        ctx.arc(cx + r * 0.3, cy, r * 0.3, 0, math.pi)
        ctx.stroke()

    def draw_k9_scholar(self, ctx, cx, cy, r):
        ctx.arc(cx - r * 0.3, cy, r * 0.3, 0, 2 * math.pi)
        ctx.arc(cx + r * 0.3, cy, r * 0.3, 0, 2 * math.pi)
        ctx.stroke()
        ctx.move_to(cx, cy - r * 0.6)
        ctx.line_to(cx, cy + r * 0.6)
        ctx.stroke()

    def draw_k10_ascension(self, ctx, cx, cy, r):
        ctx.move_to(cx - r * 0.5, cy - r * 0.3)
        ctx.line_to(cx + r * 0.5, cy + r * 0.5)
        ctx.move_to(cx + r * 0.5, cy - r * 0.3)
        ctx.line_to(cx - r * 0.5, cy + r * 0.5)
        ctx.stroke()
        ctx.arc(cx, cy - r * 0.1, r * 0.6, math.pi, 2 * math.pi)
        ctx.stroke()

    def on_draw(self, widget, ctx):
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        lowres_w, lowres_h = int(width / self.pixel_size), int(height / self.pixel_size)

        if lowres_w <= 0 or lowres_h <= 0:
            return False

        lowres_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, lowres_w, lowres_h)
        lowres_ctx = cairo.Context(lowres_surface)
        lowres_ctx.scale(1 / self.pixel_size, 1 / self.pixel_size)

        lowres_ctx.set_source_rgb(0.06, 0.06, 0.07)
        lowres_ctx.paint()

        elapsed = time.time() - self.start_time
        pulse = 1.0 + 0.03 * math.sin(elapsed * 4.5)
        radius = 75 * pulse
        cx, cy = width / 2, height / 2

        lowres_ctx.set_line_width(4.5)
        lowres_ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        lowres_ctx.set_line_join(cairo.LINE_JOIN_ROUND)

        lowres_ctx.set_source_rgb(0.93, 0.91, 0.84)

        karma_map = {
            1: self.draw_k1_wrath,
            2: self.draw_k2_lust,
            3: self.draw_k3_companionship,
            4: self.draw_k4_gluttony,
            5: self.draw_k5_survival,
            6: self.draw_k6_unlight,
            7: self.draw_k7_monk,
            8: self.draw_k8_hunter,
            9: self.draw_k9_scholar,
            10: self.draw_k10_ascension,
        }

        karma_map[self.current_karma](lowres_ctx, cx, cy, radius)

        ctx.save()
        ctx.scale(self.pixel_size, self.pixel_size)
        ctx.set_source_surface(lowres_surface, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_NEAREST)
        ctx.paint()
        ctx.restore()
        return False

    def on_key_press(self, widget, event):
        keyval = event.keyval
        key_char = chr(Gdk.keyval_to_unicode(keyval))

        if key_char in "123456789":
            self.current_karma = int(key_char)
            self.start_time = time.time()
        elif key_char == "0":
            self.current_karma = 10
            self.start_time = time.time()


if __name__ == "__main__":
    win = RainWorldKarmaAll()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
