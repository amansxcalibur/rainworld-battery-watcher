import argparse
import json
import math
import os
import random
import sys
from collections import deque
from dataclasses import dataclass

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, Gio, GLib, Gtk, GtkLayerShell  # type: ignore

APP_ID = "dev.local.KarmaWidget"
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(GLib.get_user_state_dir(), "karma-widget", "state.json")

TICK = 1.0 / 40.0  # the game runs its logic at 40 Hz

# everything is in game pixels, the canvas gets scaled up nearest-neighbour
CANVAS_W, CANVAS_H = 210, 266
CENTER_X, CENTER_Y = 77.0, CANVAS_H - 63.0
GLYPH_RAD = 31.5
GLYPH_LINE_WIDTH = 4.0
GUARD_RING_RAD = 38.0  # centre line of the guard ring
BONE = (0.93, 0.91, 0.84)

PI = math.pi


def polyline(*coords):
    return ("line", coords)


def arc(cx, cy, r, start, end, is_ccw=False):
    return ("arc", cx, cy, r, start, end, is_ccw)


def dot(cx, cy, r):
    return ("dot", cx, cy, r)


def triangle(*corners):
    return ("triangle", corners)


SPOKE_REACH = 0.64
ORB_OFFSET = 0.36
ORB_RAD = 0.27


def spoke(sx, sy):
    return polyline(0, 0, sx * SPOKE_REACH, sy * SPOKE_REACH)


def orb(sx, sy):
    return arc(sx * ORB_OFFSET, sy * ORB_OFFSET, ORB_RAD, 0, 2 * PI)


def notch(ax, ay):
    # little wedge on the ring between two orbs, tip pointing inward
    px, py = -ay, ax
    return triangle(
        (ax * 0.7, ay * 0.7),
        (ax * 0.9 + px * 0.12, ay * 0.9 + py * 0.12),
        (ax * 0.9 - px * 0.12, ay * 0.9 - py * 0.12),
    )


# inner marks of each symbol, in glyph radii (y down), traced from references/all-karma.png
GLYPHS = [
    # 1
    [
        polyline(-0.56, -0.43, 0.38, -0.43, -0.3, 0.06),
        arc(0.04, 0.3, 0.4, PI + 0.62, -0.35, is_ccw=True),
    ],
    # 2
    [
        polyline(-0.56, -0.45, 0.5, -0.45, 0.5, 0.38, 0.6, 0.46),
        arc(-0.02, 0.02, 0.56, 0.68, 2.65),
    ],
    # 3
    [
        polyline(-0.56, -0.43, -0.36, -0.43, -0.36, 0.22),
        arc(-0.6, 0.22, 0.24, 0, PI / 2),
        polyline(0.18, -0.43, 0.58, -0.43),
        polyline(0.18, 0.03, 0.58, 0.03),
        polyline(0.18, -0.43, 0.18, 0.22),
        arc(0.42, 0.22, 0.24, PI / 2, PI),
        polyline(0.42, 0.46, 0.58, 0.46),
    ],
    # 4
    [polyline(-0.45, y, 0.45, y) for y in (-0.45, -0.15, 0.15, 0.45)]
    + [polyline(0, -0.45, 0, 0.45)],
    # 5
    [
        polyline(-0.52, -0.14, 0, -0.46, 0.52, -0.14),
        polyline(0, -0.3, 0, 0.6),
        polyline(-0.34, -0.02, -0.34, 0.26, -0.42, 0.36),
        polyline(0.34, -0.02, 0.34, 0.26, 0.42, 0.36),
    ],
    # 6
    [
        orb(-1, -1),
        orb(1, -1),
        orb(-1, 1),
        orb(1, 1),
        dot(0, 0, 0.09),
        notch(0, -1),
        notch(1, 0),
        notch(0, 1),
        notch(-1, 0),
    ],
    # 7
    [orb(-1, -1), orb(-1, 1), orb(1, 1), spoke(1, -1), notch(-1, 0), notch(0, 1)],
    # 8
    [orb(-1, -1), orb(1, 1), spoke(1, -1), spoke(-1, 1)],
    # 9
    [orb(1, 1), spoke(-1, -1), spoke(1, -1), spoke(-1, 1), polyline(0, 0, 0.18, 0.18)],
    # 10
    [spoke(-1, -1), spoke(1, 1), spoke(1, -1), spoke(-1, 1)],
]
MAX_KARMA = len(GLYPHS)


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def clamp_karma(level, cap=MAX_KARMA):
    return max(1, min(cap, level))


class Sprites:
    def __init__(self, directory):
        self.directory = directory
        self.cache = {}

    def _load_png(self, name):
        if not self.directory:
            return None
        if name not in self.cache:
            path = os.path.join(self.directory, name + ".png")
            surface = None
            if os.path.isfile(path):
                try:
                    surface = cairo.ImageSurface.create_from_png(path)
                except Exception as e:
                    print(f"karma-widget: cannot load {path}: {e}", file=sys.stderr)
            self.cache[name] = surface
        return self.cache[name]

    def glyph(self, karma, cap):
        index = karma - 1  # the game counts from 0
        return (
            self._load_png(f"karma{index}-{cap - 1}")
            or self._load_png(f"karma{index}")
            or self._load_png(f"karma{index}-9")
        )

    def symbol_circle(self):
        return self._load_png("karmaRing")

    def guard_ring(self):
        return self._load_png("karmaRingReinforced")


class Shockwave:
    # shoots out, damps hard, then creeps outward while fading. radii in glyph radii
    def __init__(self, start_rad, reach, tau, lifetime, alpha, width, fade_in_ticks):
        self.start_rad = start_rad
        self.reach = reach
        self.tau = tau
        self.lifetime = lifetime
        self.alpha = alpha
        self.width = width
        self.fade_in_ticks = fade_in_ticks
        self.age = 0

    @property
    def is_alive(self):
        return self.age < self.lifetime

    def tick(self):
        self.age += 1

    def draw(self, ctx, cx, cy, blend):
        t = self.age + blend
        progress = min(1.0, t / self.lifetime)
        rad = self.start_rad + self.reach * (1 - math.exp(-t / self.tau))
        fade_in = min(1.0, t / self.fade_in_ticks) if self.fade_in_ticks else 1.0
        ctx.set_source_rgba(*BONE, self.alpha * fade_in * (1 - progress) ** 1.5)
        ctx.set_line_width(lerp(self.width, 1.0, min(1.0, t / 12.0)))
        ctx.new_sub_path()
        ctx.arc(cx, cy, GLYPH_RAD * rad, 0, 2 * PI)
        ctx.stroke()


def make_level_up_wave(start_rad):
    return Shockwave(
        start_rad,
        reach=6.0,
        tau=4.0,
        lifetime=40,
        alpha=0.85,
        width=2.5,
        fade_in_ticks=3.0,
    )


def make_guard_wave():
    return Shockwave(
        2.0, reach=9.0, tau=5.0, lifetime=55, alpha=0.7, width=2.5, fade_in_ticks=1.0
    )


class InhaleRing:
    # faint ring drifting out while the guard charges up, gone right before the flash
    START_RAD, END_RAD, TAU = 2.0, 3.8, 7.0
    PEAK_ALPHA = 0.5
    FADE_OUT_TICKS = 10

    def __init__(self, lifetime):
        self.lifetime = lifetime
        self.age = 0
        self.is_dead = False

    @property
    def is_alive(self):
        return not self.is_dead and self.age < self.lifetime

    def tick(self):
        self.age += 1

    def draw(self, ctx, cx, cy, blend):
        t = self.age + blend
        travel = 1 - math.exp(-t / self.TAU)
        rad = lerp(self.START_RAD, self.END_RAD, travel)
        alpha = self.PEAK_ALPHA * min(1.0, t / 2.0) * (1 - 0.65 * travel)
        alpha *= 1 - smoothstep(
            (t - (self.lifetime - self.FADE_OUT_TICKS)) / self.FADE_OUT_TICKS
        )
        if alpha <= 0.005:
            return
        ctx.set_source_rgba(*BONE, alpha)
        ctx.set_line_width(1.0)
        ctx.new_sub_path()
        ctx.arc(cx, cy, GLYPH_RAD * rad, 0, 2 * PI)
        ctx.stroke()


@dataclass
class LevelChange:
    old: int
    new: int
    is_up: bool
    is_guarded: bool
    age: int = 0

    @property
    def direction(self):
        return 1 if self.is_up else -1


class Meter:
    # level up timeline (ticks), timed off the game's clip:
    # glow -> ladder scroll -> settle -> ring swells, thickens, rebounds out, snaps back, eases in
    UP_GLOW_TICKS = 5
    UP_SCROLL_AT = 20
    SCROLL_TICKS = 28
    UP_SWELL_END = 72
    UP_PULSE_AT = 90
    UP_REBOUND_AT = 95
    UP_SNAP_AT = 98
    SETTLE_TICKS = 40
    UP_END_AT = UP_SNAP_AT + 60
    DOWN_TAIL_TICKS = 24

    # karma guard timeline (ticks)
    GUARD_INHALE_AT = 12
    GUARD_RELEASE_AT = 43
    GUARD_FLASH_AT = 47
    GUARD_END_AT = GUARD_FLASH_AT + 20
    GUARD_LOSS_TICKS = 40

    LADDER_DIM = 0.55
    RUNG_HEIGHT = 112.0
    LADDER_DAMPING = 0.75  # spring overshoots the rung by ~3% right as it lands
    LADDER_FREQ = 0.169

    RING_RAD = 1.45  # these are in glyph radii
    SWELL_RAD = 1.8
    REBOUND_RAD = 2.8
    SNAP_RAD = 2.1
    RING_THICK = 3.5  # these are in px
    GUARD_THICK = 3.0
    MAX_THICK = 11.0
    SPOKE_FADE_TICKS = 10
    SPOKE_FADE_IN_AFTER_UP = 32
    GLYPH_SQUEEZE = 0.8
    GUARD_POP_FROM = 0.8

    LINGER_TICKS = 80

    def __init__(
        self,
        karma,
        cap,
        is_reinforced,
        sprites,
        should_show_waves,
        should_autohide=False,
    ):
        self.cap = clamp_karma(cap)
        self.karma = clamp_karma(karma, self.cap)
        self.is_reinforced = is_reinforced
        self.sprites = sprites
        self.should_show_waves = should_show_waves
        self.should_swell = True

        self.queue = deque()
        self.change = None
        self.guard_up_age = None
        self.guard_loss_age = None
        self.flicker_ticks = 0
        self.glyph_alpha = 1.0
        self.is_ring_visible = is_reinforced
        self.glow = self.prev_glow = 0.0
        self.flash = self.prev_flash = 0.0
        self.inhale_ring = None
        self.waves = []

        self.should_autohide = should_autohide
        self.is_hovered = False
        self.linger_ticks = self.LINGER_TICKS  # show briefly at startup
        self.fade = self.prev_fade = 0.0 if should_autohide else 1.0

    def enqueue(self, command, value=None):
        self.queue.append((command, value))

    def _start_command(self, command, value):
        if command == "max":
            self.cap = clamp_karma(value)
            command, value = "set", min(self.karma, self.cap)
        if command == "up":
            command, value = "set", self.karma + 1
        elif command == "down":
            command, value = "set", self.karma - 1
        elif command in ("death", "lose"):
            if self.is_reinforced:
                self.guard_loss_age = 0
                return
            if command == "lose":
                return
            command, value = "set", self.karma - 1

        if command == "set":
            new = clamp_karma(value, self.cap)
            if new == self.karma:
                self.glow = max(self.glow, 0.5)  # already there, just a nudge
            else:
                self.change = LevelChange(
                    self.karma, new, new > self.karma, self.is_reinforced
                )
        elif command == "reinforce":
            if self.is_reinforced:
                self.glow = max(self.glow, 0.5)
            else:
                self.guard_up_age = 0

    def _scroll_start_and_land(self, change):
        start = self.UP_SCROLL_AT if change.is_up else 0
        if change.is_guarded:
            start = max(start, self.SPOKE_FADE_TICKS)  # spokes fade out first
        return start, start + self.SCROLL_TICKS

    @property
    def is_animating(self):
        return (
            self.change is not None
            or self.guard_up_age is not None
            or self.guard_loss_age is not None
        )

    @property
    def should_be_visible(self):
        is_active = self.is_animating or self.waves or self.flicker_ticks > 0
        return bool(
            not self.should_autohide or self.is_hovered or is_active or self.queue
        )

    @property
    def is_idle(self):
        should_show = self.should_be_visible
        return (
            not self.is_animating
            and not self.queue
            and not self.waves
            and self.flicker_ticks == 0
            and self.flash == 0
            and self.prev_flash == 0
            and self.glow < 0.005
            and self.prev_glow < 0.005
            and self.fade == self.prev_fade
            and self.fade == (1.0 if should_show else 0.0)
            and (should_show or self.linger_ticks == 0)
        )

    # returns True when karma or the guard changed, so the caller knows to save
    def tick(self):
        should_show = self.should_be_visible
        if should_show:
            self.linger_ticks = self.LINGER_TICKS
        elif self.linger_ticks > 0:
            self.linger_ticks -= 1
        self.prev_fade = self.fade
        if should_show or self.linger_ticks > 0:
            self.fade = min(1.0, self.fade + 0.1)
        else:
            self.fade = max(0.0, self.fade - 0.04)

        # wait for the fade in so changes don't happen off screen
        if not self.is_animating and self.queue and self.fade >= 1.0:
            self._start_command(*self.queue.popleft())

        self.prev_glow = self.glow
        self.glow *= 0.9
        self.prev_flash = self.flash
        self.flash = max(0.0, self.flash - 1.0 / 8.0)

        has_changed = False
        if self.change:
            has_changed |= self._tick_level_change()
        if self.guard_up_age is not None:
            has_changed |= self._tick_guard_up()
        if self.guard_loss_age is not None:
            has_changed |= self._tick_guard_loss()

        if self.flicker_ticks > 0:
            self.flicker_ticks -= 1
            self.glyph_alpha = (
                1.0 if self.flicker_ticks == 0 else random.choice((0.25, 0.6, 1.0))
            )

        for wave in self.waves:
            wave.tick()
        self.waves = [w for w in self.waves if w.is_alive]
        return has_changed

    def _tick_level_change(self):
        change = self.change
        change.age += 1
        age = change.age
        _, land = self._scroll_start_and_land(change)
        has_changed = False

        if change.is_up and age < self.UP_GLOW_TICKS:
            self.glow = max(self.glow, 0.8)
        if age == land:
            self.karma = change.new
            has_changed = True
            if not change.is_up:
                self.flicker_ticks = 16

        if not change.is_up:
            tail = max(
                self.DOWN_TAIL_TICKS, self.SPOKE_FADE_TICKS if change.is_guarded else 0
            )
            if age >= land + tail:
                self.change = None
            return has_changed

        if age == self.UP_PULSE_AT:
            self.glow = 1.0
        elif age == self.UP_REBOUND_AT and self.should_show_waves:
            self.waves.append(make_level_up_wave(self.REBOUND_RAD))
        if age > self.UP_PULSE_AT:
            # long afterglow
            self.glow = max(
                self.glow, 0.9 * max(0.0, 1 - (age - self.UP_PULSE_AT) / 60.0) ** 0.8
            )
        if age >= self.UP_END_AT:
            self.change = None
        return has_changed

    def _tick_guard_up(self):
        self.guard_up_age += 1
        age = self.guard_up_age
        if age < self.GUARD_INHALE_AT:
            self.is_ring_visible = False
            self.glow = max(self.glow, 0.7 * age / self.GUARD_INHALE_AT)
        elif age < self.GUARD_RELEASE_AT:
            if age == self.GUARD_INHALE_AT and self.should_show_waves:
                self.inhale_ring = InhaleRing(
                    self.GUARD_FLASH_AT - self.GUARD_INHALE_AT
                )
                self.waves.append(self.inhale_ring)
            self.glow *= 0.7
            self.glyph_alpha = lerp(
                1.0, 0.5, smoothstep((age - self.GUARD_INHALE_AT) / 5.0)
            )
        elif age < self.GUARD_FLASH_AT:
            self.glyph_alpha = 1.0
        elif age == self.GUARD_FLASH_AT:
            if self.inhale_ring:
                self.inhale_ring.is_dead = True
                self.inhale_ring = None
            self.is_ring_visible = self.is_reinforced = True
            self.flash = 1.0
            self.glow = 1.0
            if self.should_show_waves:
                self.waves.append(make_guard_wave())
            return True
        elif age > self.GUARD_END_AT:
            self.guard_up_age = None
        return False

    def _tick_guard_loss(self):
        self.guard_loss_age += 1
        age = self.guard_loss_age
        self.is_ring_visible = random.random() > (age / self.GUARD_LOSS_TICKS) ** 0.7
        if age < self.GUARD_LOSS_TICKS:
            return False
        self.is_ring_visible = self.is_reinforced = False
        self.guard_loss_age = None
        self.flicker_ticks = 10
        return True

    def draw_glyph(self, ctx, karma, cx, cy, alpha, scale=1.0):
        if alpha <= 0.01:
            return
        sprite = self.sprites.glyph(karma, self.cap)
        if sprite is not None:
            # composite opaque first then fade, so overlapping lines don't stack brighter
            circle = self.sprites.symbol_circle()
            ctx.push_group()
            if circle is not None:
                self._draw_sprite(ctx, circle, cx, cy, scale)
            self._draw_sprite(ctx, sprite, cx, cy, scale)
            ctx.pop_group_to_source()
            ctx.paint_with_alpha(alpha)
            return
        if abs(scale - 1.0) > 1e-3:
            ctx.save()
            ctx.translate(cx, cy)
            ctx.scale(scale, scale)
            self.draw_glyph(ctx, karma, 0, 0, alpha)
            ctx.restore()
            return
        self._draw_vector_glyph(ctx, karma, cx, cy, alpha)

    @staticmethod
    def _draw_vector_glyph(ctx, karma, cx, cy, alpha):
        k = GLYPH_RAD
        ctx.set_source_rgba(*BONE, alpha)
        ctx.set_line_width(GLYPH_LINE_WIDTH)
        ctx.new_sub_path()
        ctx.arc(cx, cy, GLYPH_RAD - GLYPH_LINE_WIDTH / 2, 0, 2 * PI)
        filled = []
        for shape in GLYPHS[karma - 1]:
            kind = shape[0]
            if kind == "line":
                coords = shape[1]
                ctx.move_to(cx + coords[0] * k, cy + coords[1] * k)
                for i in range(2, len(coords), 2):
                    ctx.line_to(cx + coords[i] * k, cy + coords[i + 1] * k)
            elif kind == "arc":
                _, ax, ay, r, start, end, is_ccw = shape
                ctx.new_sub_path()
                (ctx.arc_negative if is_ccw else ctx.arc)(
                    cx + ax * k, cy + ay * k, r * k, start, end
                )
            else:
                filled.append(shape)
        ctx.stroke()
        for shape in filled:
            if shape[0] == "dot":
                ctx.new_sub_path()
                ctx.arc(cx + shape[1] * k, cy + shape[2] * k, shape[3] * k, 0, 2 * PI)
            else:
                (x0, y0), *rest = shape[1]
                ctx.move_to(cx + x0 * k, cy + y0 * k)
                for x, y in rest:
                    ctx.line_to(cx + x * k, cy + y * k)
                ctx.close_path()
        if filled:
            ctx.fill()

    @staticmethod
    def _draw_sprite(ctx, surface, cx, cy, scale=1.0):
        # sprites are white, used as a mask so they come out bone.
        # snap the sprite's centre (not its corner) to the pixel grid and scale around it,
        # otherwise it jitters sideways while pulsing
        w, h = surface.get_width(), surface.get_height()
        px = math.floor(cx + 0.5) - w // 2 + w / 2
        py = math.floor(cy + 0.5) - h // 2 + h / 2
        pattern = cairo.SurfacePattern(surface)
        pattern.set_filter(cairo.FILTER_NEAREST)
        pattern.set_matrix(
            cairo.Matrix(
                1 / scale, 0, 0, 1 / scale, w / 2 - px / scale, h / 2 - py / scale
            )
        )
        ctx.set_source_rgba(*BONE, 1.0)
        ctx.mask(pattern)

    @staticmethod
    def _draw_radial_blob(ctx, cx, cy, rad, rgb, alpha):
        gradient = cairo.RadialGradient(cx, cy, 0, cx, cy, rad)
        gradient.add_color_stop_rgba(0.0, *rgb, alpha)
        gradient.add_color_stop_rgba(0.5, *rgb, alpha * 0.35)
        gradient.add_color_stop_rgba(1.0, *rgb, 0.0)
        ctx.set_source(gradient)
        ctx.paint()

    @staticmethod
    def _draw_ring(ctx, cx, cy, outer, thick, alpha=1.0):
        ctx.set_source_rgba(*BONE, alpha)
        ctx.set_line_width(thick)
        ctx.new_sub_path()
        ctx.arc(cx, cy, outer - thick / 2, 0, 2 * PI)
        ctx.stroke()

    @classmethod
    def _draw_guard_ring(cls, ctx, cx, cy, outer, thick, spoke_alpha):
        cls._draw_ring(ctx, cx, cy, outer, thick)
        if spoke_alpha <= 0.01:
            return
        r = outer - thick / 2
        ctx.set_source_rgba(*BONE, spoke_alpha)
        ctx.set_line_width(GLYPH_LINE_WIDTH)
        for i in range(4):
            angle = PI / 4 + i * PI / 2
            dx, dy = math.cos(angle), math.sin(angle)
            ctx.move_to(
                cx + dx * (GLYPH_RAD - GLYPH_LINE_WIDTH / 2),
                cy + dy * (GLYPH_RAD - GLYPH_LINE_WIDTH / 2),
            )
            ctx.line_to(cx + dx * r, cy + dy * r)
        ctx.stroke()

    def _ladder_progress(self, ticks):
        # damped spring 0 -> 1 with a little overshoot
        if ticks <= 0:
            return 0.0
        z, w = self.LADDER_DAMPING, self.LADDER_FREQ
        wd = w * math.sqrt(1 - z * z)
        return 1 - math.exp(-z * w * ticks) * (
            math.cos(wd * ticks) + z * w / wd * math.sin(wd * ticks)
        )

    def _draw_level_change(self, ctx, cx, cy, blend):
        change = self.change
        t = change.age + blend
        start, land = self._scroll_start_and_land(change)
        dim = self.LADDER_DIM
        if t < start:
            self.draw_glyph(ctx, change.old, cx, cy, 1.0)
            return

        if t < land:
            # old symbol sinks a rung, the new one drops in
            ticks = t - start
            progress = self._ladder_progress(ticks)
            p = min(1.0, progress)
            old_alpha = lerp(1.0, dim, min(1.0, ticks / 4.0)) * (1 - p * p)
            self.draw_glyph(
                ctx,
                change.old,
                cx,
                cy + change.direction * progress * self.RUNG_HEIGHT,
                old_alpha,
            )
            new_y = cy - change.direction * (1 - progress) * self.RUNG_HEIGHT
            self.draw_glyph(ctx, change.new, cx, new_y, dim * min(1.0, p * 1.5))
            return

        progress = self._ladder_progress(t - start)
        alpha = lerp(dim, 1.0, smoothstep((t - land) / 12.0))
        if not change.is_up:
            alpha *= self.glyph_alpha  # flicker
        self.draw_glyph(
            ctx,
            change.new,
            cx,
            cy - change.direction * (1 - progress) * self.RUNG_HEIGHT,
            alpha,
        )
        if (
            change.is_up and not change.is_guarded
        ):  # when guarded the guard ring does this instead
            outer, thick, alpha = self._level_up_ring_shape(
                t, land, GLYPH_RAD * self.RING_RAD, self.RING_THICK, self.MAX_THICK
            )
            self._draw_ring(ctx, cx, cy, outer, thick, alpha)

    # (outer radius, thickness, alpha) of the level up ring at tick t
    def _level_up_ring_shape(self, t, land, normal_rad, normal_thick, max_thick):
        swell_rad = GLYPH_RAD * self.SWELL_RAD if self.should_swell else normal_rad
        thick, alpha = normal_thick, 1.0
        if t < self.UP_SWELL_END:
            q = (t - land) / (self.UP_SWELL_END - land)
            outer = lerp(normal_rad, swell_rad, smoothstep(q))
            alpha = lerp(0.25, 1.0, smoothstep(q))
        elif t < self.UP_PULSE_AT:
            # contract back while thickening inward
            q = (t - self.UP_SWELL_END) / (self.UP_PULSE_AT - self.UP_SWELL_END)
            outer = lerp(swell_rad, normal_rad, smoothstep(q))
            thick = lerp(normal_thick, max_thick, q**1.5)
        elif t < self.UP_REBOUND_AT:
            # inner edge bursts out and thins the band, then drags the whole ring out with it
            q = (t - self.UP_PULSE_AT) / (self.UP_REBOUND_AT - self.UP_PULSE_AT)
            inner = lerp(
                normal_rad - max_thick,
                GLYPH_RAD * self.REBOUND_RAD - normal_thick,
                q * q,
            )
            outer = max(normal_rad, inner + normal_thick)
            thick = outer - inner
        elif t < self.UP_SNAP_AT:
            q = (t - self.UP_REBOUND_AT) / (self.UP_SNAP_AT - self.UP_REBOUND_AT)
            outer = GLYPH_RAD * lerp(self.REBOUND_RAD, self.SNAP_RAD, q)
        else:
            ticks = t - self.UP_SNAP_AT
            q = min(1.0, ticks / self.SETTLE_TICKS)
            outer = lerp(GLYPH_RAD * self.SNAP_RAD, normal_rad, 1 - (1 - q) ** 3)
            alpha = 1 - smoothstep((ticks - 20) / 40.0)
        return outer, thick, alpha

    # symbol gets squeezed (trembling) while the guard charges, then springs back
    def _guard_charge_glyph_scale(self, blend):
        if self.guard_up_age is None:
            return 1.0
        t = self.guard_up_age + blend
        if t < self.GUARD_INHALE_AT:
            return 1.0
        depth = 1 - self.GLYPH_SQUEEZE
        if t < self.GUARD_RELEASE_AT:
            q = (t - self.GUARD_INHALE_AT) / (
                self.GUARD_RELEASE_AT - self.GUARD_INHALE_AT
            )
            tremble = 0.02 * q**3 * math.sin(t * 2.6)
            return 1 - depth * q**1.8 + tremble
        ticks = t - self.GUARD_RELEASE_AT
        return 1 - depth * math.exp(-ticks / 4.5) * math.cos(0.55 * ticks)

    # (outer radius, thickness, spoke alpha) of the guard ring right now
    def _guard_ring_shape(self, blend):
        normal_rad = GUARD_RING_RAD + self.GUARD_THICK / 2
        if self.guard_up_age is not None and self.guard_up_age >= self.GUARD_FLASH_AT:
            # pops out from a bit smaller with a tight overshoot
            ticks = self.guard_up_age + blend - self.GUARD_FLASH_AT
            k = 1 - (1 - self.GUARD_POP_FROM) * math.exp(-ticks / 2.5) * math.cos(
                0.9 * ticks
            )
            return normal_rad * k, self.GUARD_THICK, 1.0
        change = self.change
        if not (change and change.is_guarded):
            return normal_rad, self.GUARD_THICK, 1.0

        t = change.age + blend
        start, land = self._scroll_start_and_land(change)
        if t < land:
            spoke_alpha = 1 - smoothstep(
                (t - (start - self.SPOKE_FADE_TICKS)) / self.SPOKE_FADE_TICKS
            )
            return normal_rad, self.GUARD_THICK, spoke_alpha
        fade_in_ticks = (
            self.SPOKE_FADE_IN_AFTER_UP if change.is_up else self.SPOKE_FADE_TICKS
        )
        spoke_alpha = smoothstep((t - land) / fade_in_ticks)
        if not change.is_up:
            return normal_rad, self.GUARD_THICK, spoke_alpha
        max_thick = min(
            self.MAX_THICK, normal_rad - GLYPH_RAD - 2
        )  # don't eat into the symbol
        outer, thick, _ = self._level_up_ring_shape(
            t, land, normal_rad, self.GUARD_THICK, max_thick
        )
        return outer, thick, spoke_alpha

    def draw(self, ctx, blend):
        fade = lerp(self.prev_fade, self.fade, blend)
        if fade <= 0.0:
            return
        cx, cy = CENTER_X, CENTER_Y
        glow = lerp(self.prev_glow, self.glow, blend)
        ctx.push_group()

        self._draw_radial_blob(ctx, cx, cy, 67, (0, 0, 0), 0.45)
        self._draw_radial_blob(ctx, cx, cy, 42 + 70 * glow, (1, 1, 1), 0.2 + 0.6 * glow)

        ctx.set_antialias(cairo.ANTIALIAS_NONE)
        ctx.set_line_cap(cairo.LINE_CAP_SQUARE)

        if self.change:
            self._draw_level_change(ctx, cx, cy, blend)
        else:
            self.draw_glyph(
                ctx,
                self.karma,
                cx,
                cy,
                self.glyph_alpha,
                self._guard_charge_glyph_scale(blend),
            )

        if self.is_ring_visible:
            sprite = self.sprites.guard_ring()
            is_guarded_change = self.change and self.change.is_guarded
            if sprite is not None and not is_guarded_change:
                outer, _, _ = self._guard_ring_shape(blend)
                self._draw_sprite(
                    ctx, sprite, cx, cy, outer / (GUARD_RING_RAD + self.GUARD_THICK / 2)
                )
            else:  # sprites can't stretch, so the vector ring does the animated bits
                self._draw_guard_ring(ctx, cx, cy, *self._guard_ring_shape(blend))

        flash = lerp(self.prev_flash, self.flash, blend)
        if flash > 0.0:
            r = GLYPH_RAD * lerp(1.45, 1.8, flash)
            gradient = cairo.RadialGradient(cx, cy, 0, cx, cy, r * 1.4)
            gradient.add_color_stop_rgba(0.0, 1, 1, 1, 0.8 * flash)
            gradient.add_color_stop_rgba(0.7, 1, 1, 1, 0.8 * flash)
            gradient.add_color_stop_rgba(1.0, 1, 1, 1, 0.0)
            ctx.set_source(gradient)
            ctx.paint()

        ctx.pop_group_to_source()
        ctx.paint_with_alpha(fade)


def setup_layer_window(window, namespace, layer, monitor):
    window.set_app_paintable(True)
    visual = window.get_screen().get_rgba_visual()
    if visual:
        window.set_visual(visual)
    GtkLayerShell.init_for_window(window)
    GtkLayerShell.set_namespace(window, namespace)
    GtkLayerShell.set_layer(window, layer)
    GtkLayerShell.set_exclusive_zone(window, -1)
    GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE)
    if monitor is not None:
        GtkLayerShell.set_monitor(window, monitor)


# click-through overlay that paints a low-res canvas and scales it up
class PixelWindow(Gtk.Window):
    def __init__(self, app, namespace, monitor, layer, scale, paint):
        super().__init__(application=app)
        self.scale = scale
        self.paint = paint
        self.canvas = None
        setup_layer_window(self, namespace, layer, monitor)
        self.connect("draw", self._on_draw)
        self.connect("realize", lambda w: w.input_shape_combine_region(cairo.Region()))

    def _on_draw(self, _widget, ctx):
        w = math.ceil(self.get_allocated_width() / self.scale)
        h = math.ceil(self.get_allocated_height() / self.scale)
        if w <= 0 or h <= 0:
            return False
        if self.canvas is None or (
            self.canvas.get_width(),
            self.canvas.get_height(),
        ) != (w, h):
            self.canvas = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        low = cairo.Context(self.canvas)
        low.set_operator(cairo.OPERATOR_CLEAR)
        low.paint()
        low.set_operator(cairo.OPERATOR_OVER)
        self.paint(low, w, h)

        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.scale(self.scale, self.scale)
        ctx.set_source_surface(self.canvas, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_NEAREST)
        ctx.paint()
        return False


# invisible little window in the bottom-left corner that tells us when the pointer is there
class HotCorner(Gtk.Window):
    def __init__(self, app, monitor, size, on_hover):
        super().__init__(application=app)
        self.set_size_request(size, size)
        setup_layer_window(
            self, "karma-hotcorner", GtkLayerShell.Layer.OVERLAY, monitor
        )
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.BOTTOM, True)
        self.add_events(
            Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.connect("draw", self._paint_transparent)
        self.connect("enter-notify-event", lambda *_: on_hover(True))
        self.connect("leave-notify-event", lambda *_: on_hover(False))

    @staticmethod
    def _paint_transparent(_widget, ctx):
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.set_source_rgba(0, 0, 0, 0)
        ctx.paint()
        return False


class Battery:
    SYSFS_ROOT = "/sys/class/power_supply"

    def __init__(self):
        self.directory = self._find_battery_dir()

    @property
    def is_present(self):
        return self.directory is not None

    def _find_battery_dir(self):
        try:
            names = sorted(os.listdir(self.SYSFS_ROOT))
        except OSError:
            return None
        for name in names:
            directory = os.path.join(self.SYSFS_ROOT, name)
            if (
                self._read_attr(directory, "type") == "Battery"
                and self._read_attr(directory, "scope")
                != "Device"  # skip mice, headsets etc
                and self._read_attr(directory, "capacity") is not None
            ):
                return directory
        return None

    @staticmethod
    def _read_attr(directory, name):
        try:
            with open(os.path.join(directory, name)) as f:
                return f.read().strip()
        except OSError:
            return None

    # (percent, is_plugged_in) or None
    def read_charge(self):
        try:
            percent = int(self._read_attr(self.directory, "capacity"))
        except (TypeError, ValueError):
            return None
        # "Full" and "Not charging" still mean we're on AC, just held at a charge limit
        return percent, self._read_attr(self.directory, "status") != "Discharging"


def karma_for_percent(percent, cap):
    return clamp_karma(1 + percent * cap // 100, cap)


class KarmaApp(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE
        )
        self.meter = None
        self.battery = None
        self.charge = None
        self.frame_timer = None
        self.blend = 0.0

    def _load_state(self):
        try:
            with open(STATE_FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_state(self):
        m = self.meter
        try:
            os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
            with open(STATE_FILE, "w") as f:
                json.dump(
                    {"karma": m.karma, "max": m.cap, "reinforced": m.is_reinforced}, f
                )
        except OSError as e:
            print(f"karma-widget: cannot save state: {e}", file=sys.stderr)

    def _setup(self, opts):
        saved = self._load_state()
        cap = clamp_karma(opts.max or saved.get("max", MAX_KARMA))
        karma = opts.karma or saved.get("karma", 1)
        is_reinforced = bool(saved.get("reinforced", False))

        if opts.source != "manual":
            battery = Battery()
            charge = battery.read_charge() if battery.is_present else None
            if charge:
                self.battery, self.charge = battery, charge
                karma, is_reinforced = karma_for_percent(charge[0], cap), charge[1]
                GLib.timeout_add_seconds(opts.poll, self._poll_battery)
            elif opts.source == "battery":
                print(
                    "karma-widget: no battery found, staying in manual mode",
                    file=sys.stderr,
                )

        self.meter = Meter(
            karma,
            cap,
            is_reinforced,
            Sprites(opts.textures),
            not opts.no_wave,
            should_autohide=not opts.always_show,
        )
        self.meter.should_swell = not opts.no_swell

        monitor = (
            Gdk.Display.get_default().get_monitor(opts.monitor)
            if opts.monitor is not None
            else None
        )
        layer = {
            "top": GtkLayerShell.Layer.TOP,
            "overlay": GtkLayerShell.Layer.OVERLAY,
            "bottom": GtkLayerShell.Layer.BOTTOM,
        }[opts.layer]
        self.scale = opts.scale
        self.margin = (opts.margin_x, opts.margin_y)

        self.meter_window = PixelWindow(
            self,
            "karma-meter",
            monitor,
            layer,
            opts.scale,
            lambda ctx, w, h: self.meter.draw(ctx, self.blend),
        )
        self.meter_window.set_size_request(CANVAS_W * opts.scale, CANVAS_H * opts.scale)
        for edge, margin in (
            (GtkLayerShell.Edge.LEFT, opts.margin_x),
            (GtkLayerShell.Edge.BOTTOM, opts.margin_y),
        ):
            GtkLayerShell.set_anchor(self.meter_window, edge, True)
            GtkLayerShell.set_margin(self.meter_window, edge, margin)
        self.meter_window.show_all()

        # fullscreen overlay for the shockwaves, only shown while one is alive
        self.wave_window = PixelWindow(
            self,
            "karma-wave",
            monitor,
            GtkLayerShell.Layer.OVERLAY,
            opts.scale,
            self._draw_waves,
        )
        for edge in (
            GtkLayerShell.Edge.LEFT,
            GtkLayerShell.Edge.RIGHT,
            GtkLayerShell.Edge.TOP,
            GtkLayerShell.Edge.BOTTOM,
        ):
            GtkLayerShell.set_anchor(self.wave_window, edge, True)

        if not opts.always_show:
            self.hot_corner = HotCorner(self, monitor, opts.hot_size, self._on_hover)
            self.hot_corner.show_all()
        self.hold()

    def _on_hover(self, is_inside):
        self.meter.is_hovered = is_inside
        self._ensure_frame_loop()

    def _poll_battery(self):
        charge = self.battery.read_charge()
        if charge is None or charge == self.charge:
            return True
        old_karma = karma_for_percent(self.charge[0], self.meter.cap)
        new_karma = karma_for_percent(charge[0], self.meter.cap)
        if charge[1] != self.charge[1]:
            self.meter.enqueue("reinforce" if charge[1] else "lose")
        if new_karma != old_karma:
            self.meter.enqueue("set", new_karma)
        self.charge = charge
        self._ensure_frame_loop()
        return True

    def _draw_waves(self, ctx, _w, h):
        cx = self.margin[0] / self.scale + CENTER_X
        cy = h - self.margin[1] / self.scale - (CANVAS_H - CENTER_Y)
        ctx.set_antialias(cairo.ANTIALIAS_NONE)
        for wave in self.meter.waves:
            wave.draw(ctx, cx, cy, self.blend)

    def _ensure_frame_loop(self):
        if self.frame_timer is None:
            self.last_frame_time = GLib.get_monotonic_time()
            self.pending_time = 0.0
            self.frame_timer = GLib.timeout_add(16, self._on_frame)

    def _on_frame(self):
        now = GLib.get_monotonic_time()
        self.pending_time += min(0.125, (now - self.last_frame_time) / 1e6)
        self.last_frame_time = now
        has_changed = False
        while self.pending_time >= TICK:
            self.pending_time -= TICK
            has_changed |= self.meter.tick()
        self.blend = self.pending_time / TICK
        if has_changed:
            self._save_state()

        if self.meter.waves:
            if not self.wave_window.get_visible():
                self.wave_window.show_all()
            self.wave_window.queue_draw()
        elif self.wave_window.get_visible():
            self.wave_window.hide()
        self.meter_window.queue_draw()

        if self.meter.is_idle:
            self.frame_timer = None
            return False
        return True

    # runs in the primary instance, including for commands sent from other processes
    def do_command_line(self, command_line):
        try:
            opts = build_arg_parser().parse_args(command_line.get_arguments()[1:])
        except SystemExit:
            return 2
        if self.meter is None:
            self._setup(opts)

        command = opts.command
        if command == "quit":
            self._save_state()
            self.quit()
        elif command == "status":
            command_line.print_literal(self._status_text() + "\n")
        elif command in ("set", "max"):
            self.meter.enqueue(command, opts.value)
        elif command:
            self.meter.enqueue(command)
        self._ensure_frame_loop()
        return 0

    def _status_text(self):
        m = self.meter
        text = f"karma {m.karma}/{m.cap}{' reinforced' if m.is_reinforced else ''}"
        if self.battery:
            percent, is_plugged_in = self.charge
            text += f" (battery {percent}%, {'plugged in' if is_plugged_in else 'on battery'})"
        return text


def build_arg_parser():
    p = argparse.ArgumentParser(description="Karma meter desktop widget")
    p.add_argument(
        "--scale", type=int, default=2, help="integer pixel scale (default 2)"
    )
    p.add_argument("--karma", type=int, help="starting karma level, 1-10")
    p.add_argument("--max", type=int, help="starting karma cap, 1-10")
    p.add_argument(
        "--monitor", type=int, help="monitor index (default: compositor's choice)"
    )
    p.add_argument("--layer", choices=("bottom", "top", "overlay"), default="top")
    p.add_argument(
        "--margin-x", type=int, default=0, help="extra px from the left edge"
    )
    p.add_argument(
        "--margin-y", type=int, default=0, help="extra px from the bottom edge"
    )
    p.add_argument(
        "--textures",
        default=os.path.join(HERE, "textures"),
        help="directory of sprite PNGs",
    )
    p.add_argument("--no-wave", action="store_true", help="disable the shockwave rings")
    p.add_argument(
        "--no-swell",
        action="store_true",
        help="skip the slow swell before the level-up ring contracts",
    )
    p.add_argument(
        "--source",
        choices=("auto", "battery", "manual"),
        default="auto",
        help="what drives karma: battery charge, or only manual commands (default: battery if present)",
    )
    p.add_argument(
        "--poll", type=int, default=5, help="battery poll interval in seconds"
    )
    p.add_argument("--always-show", action="store_true", help="never hide the meter")
    p.add_argument(
        "--hot-size",
        type=int,
        default=8,
        help="size in px of the bottom-left hot corner that reveals the meter",
    )
    p.add_argument(
        "command",
        nargs="?",
        choices=(
            "up",
            "down",
            "set",
            "max",
            "reinforce",
            "lose",
            "death",
            "status",
            "quit",
        ),
    )
    p.add_argument("value", nargs="?", type=int, help="level for 'set' / 'max'")
    return p


def main():
    opts = (
        build_arg_parser().parse_args()
    )  # parse here too so errors show up in this terminal
    if opts.command in ("set", "max") and opts.value is None:
        sys.exit(f"'{opts.command}' needs a level, e.g. `{opts.command} 5`")
    if opts.scale < 1:
        sys.exit("--scale must be >= 1")
    sys.exit(KarmaApp().run(sys.argv))


if __name__ == "__main__":
    main()
