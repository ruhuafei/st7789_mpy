"""ST7789 MicroPython driver for ESP32 (enhanced pure-Python version).

Based on russhughes/st7789py_mpy (MIT), which itself is based on
devbis/st7789py_mpy.  Original copyrights are retained below.

MIT License
Copyright (c) 2020-2023 Russ Hughes
Copyright (c) 2019 Ivan Belokobylskiy
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

Enhancements in this version:
  * CS is always released after a command-only write (upstream left it low).
  * All primitives are clipped to the panel, including glyphs.
  * line()/circle() use horizontal runs instead of per-pixel SPI writes.
  * SPI payloads are split into configurable chunks (safe for large blits).
  * Built-in public-domain 8x8 ASCII font; no extra font module needed.
  * PWM backlight brightness, sleep/wake, invert, deinit helpers.
  * Rotation tables for 240x320, 240x240, 240x280, 170x320, 135x240,
    128x160, 128x128 and 320x240 panels.
  * No viper/native decorators: runs on stock MicroPython and in CPython
    (with mocked SPI) so the logic can be unit-tested off-target.
"""

from math import sin, cos
import struct

try:
    from time import sleep_ms
except ImportError:  # CPython test host
    def sleep_ms(ms):
        pass

try:
    from micropython import const
except ImportError:  # CPython test host
    def const(x):
        return x

try:
    from ubinascii import a2b_base64 as _b64decode
except ImportError:
    from binascii import a2b_base64 as _b64decode

# Bump this when publishing an updated driver so boards can be checked with:
#   import st7789; print(st7789.VERSION)
VERSION = "1.4.0"

_NOT_READY = "Display size not set: call tft.config(panel='240x320', ...) first"

# ---------------------------------------------------------------------------
# ESP32 wiring presets and SPI limits (formerly in tft_config.py).
# Keeping them here means st7789.py alone is enough to drive a panel.
# ---------------------------------------------------------------------------
PINS = {
    "sck": 18,
    "mosi": 19,
    "miso": None,
    "cs": 5,
    "dc": 16,
    "reset": 23,
    "bl": 4,
}
PANELS = ("240x240", "240x320", "135x240", "240x280",
          "170x320", "128x160", "128x128")
MAX_SPI_CLOCK = 26000000
DEFAULT_SPI_CLOCK = 20000000


# ---------------------------------------------------------------------------
# ST7789 commands
# ---------------------------------------------------------------------------
_SWRESET = const(0x01)
_SLPIN = const(0x10)
_SLPOUT = const(0x11)
_NORON = const(0x13)
_INVOFF = const(0x20)
_INVON = const(0x21)
_DISPOFF = const(0x28)
_DISPON = const(0x29)
_CASET = const(0x2A)
_RASET = const(0x2B)
_RAMWR = const(0x2C)
_VSCRDEF = const(0x33)
_VSCSAD = const(0x37)
_COLMOD = const(0x3A)
_MADCTL = const(0x36)

_MADCTL_MY = const(0x80)
_MADCTL_MX = const(0x40)
_MADCTL_MV = const(0x20)
_MADCTL_ML = const(0x10)
_MADCTL_BGR = const(0x08)
_MADCTL_MH = const(0x04)

RGB = 0x00
BGR = 0x08

BLACK = const(0x0000)
BLUE = const(0x001F)
RED = const(0xF800)
GREEN = const(0x07E0)
CYAN = const(0x07FF)
MAGENTA = const(0xF81F)
YELLOW = const(0xFFE0)
WHITE = const(0xFFFF)
ORANGE = const(0xFC00)
PINK = const(0xF81F)
NAVY = const(0x0010)
DARKGREY = const(0x4208)
LIGHTGREY = const(0xC618)

# Rotation tuple: (madctl, width, height, xstart, ystart, needs_swap)
# NOTE: upstream documentation had this field order documented incorrectly.

_DISPLAY_240x320 = (
    (0x00, 240, 320, 0, 0, False),
    (0x60, 320, 240, 0, 0, False),
    (0xC0, 240, 320, 0, 0, False),
    (0xA0, 320, 240, 0, 0, False),
)

_DISPLAY_320x240 = (
    (0x60, 320, 240, 0, 0, False),
    (0x00, 240, 320, 0, 0, False),
    (0xA0, 320, 240, 0, 0, False),
    (0xC0, 240, 320, 0, 0, False),
)

_DISPLAY_240x240 = (
    (0x00, 240, 240, 0, 0, False),
    (0x60, 240, 240, 0, 0, False),
    (0xC0, 240, 240, 0, 80, False),
    (0xA0, 240, 240, 80, 0, False),
)

# 1.69" 240x280 panels: 20 unused rows at the top (common start_x=0,start_y=20)
_DISPLAY_240x280 = (
    (0x00, 240, 280, 0, 20, False),
    (0x60, 280, 240, 20, 0, False),
    (0xC0, 240, 280, 0, 20, False),
    (0xA0, 280, 240, 20, 0, False),
)

_DISPLAY_135x240 = (
    (0x00, 135, 240, 52, 40, False),
    (0x60, 240, 135, 40, 53, False),
    (0xC0, 135, 240, 53, 40, False),
    (0xA0, 240, 135, 40, 52, False),
)

_DISPLAY_170x320 = (
    (0x00, 170, 320, 35, 0, False),
    (0x60, 320, 170, 0, 35, False),
    (0xC0, 170, 320, 35, 0, False),
    (0xA0, 320, 170, 0, 35, False),
)

_DISPLAY_128x160 = (
    (0x00, 128, 160, 0, 0, False),
    (0x60, 160, 128, 0, 0, False),
    (0xC0, 128, 160, 0, 0, False),
    (0xA0, 160, 128, 0, 0, False),
)

_DISPLAY_128x128 = (
    (0x00, 128, 128, 2, 1, False),
    (0x60, 128, 128, 1, 2, False),
    (0xC0, 128, 128, 2, 1, False),
    (0xA0, 128, 128, 1, 2, False),
)

_SUPPORTED_DISPLAYS = (
    (240, 320, _DISPLAY_240x320),
    (320, 240, _DISPLAY_320x240),
    (240, 240, _DISPLAY_240x240),
    (240, 280, _DISPLAY_240x280),
    (135, 240, _DISPLAY_135x240),
    (170, 320, _DISPLAY_170x320),
    (128, 160, _DISPLAY_128x160),
    (128, 128, _DISPLAY_128x128),
)

# (command, data, delay_ms) -- same power-on sequence as upstream.
_ST7789_INIT_CMDS = (
    (0x11, b"\x00", 120),
    (0x13, b"\x00", 0),
    (0xB6, b"\x0a\x82", 0),
    (0x3A, b"\x55", 10),
    (0xB2, b"\x0c\x0c\x00\x33\x33", 0),
    (0xB7, b"\x35", 0),
    (0xBB, b"\x28", 0),
    (0xC0, b"\x0c", 0),
    (0xC2, b"\x01\xff", 0),
    (0xC3, b"\x10", 0),
    (0xC4, b"\x20", 0),
    (0xC6, b"\x0f", 0),
    (0xD0, b"\xa4\xa1", 0),
    (0xE0, b"\xd0\x00\x02\x07\x0a\x28\x32\x44\x42\x06\x0e\x12\x14\x17", 0),
    (0xE1, b"\xd0\x00\x02\x07\x0a\x28\x31\x54\x47\x0e\x1c\x17\x1b\x1e", 0),
    (0x21, b"\x00", 0),
    (0x29, b"\x00", 120),
)


def color565(r, g=0, b=0):
    """Convert RGB components (0-255), an (r,g,b) tuple, or 0xRRGGBB to RGB565."""
    if isinstance(r, (tuple, list)):
        r, g, b = r[0], r[1], r[2]
    elif r > 255:
        r, g, b = (r >> 16) & 0xFF, (r >> 8) & 0xFF, r & 0xFF
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def _parse_panel(panel):
    """Parse a panel string such as '240x320' into (width, height)."""
    if panel not in PANELS:
        raise ValueError("panel must be one of: %s" % ", ".join(PANELS))
    parts = panel.split("x")
    return int(parts[0]), int(parts[1])


# 8x8 ASCII font (U+0020..U+007E), public domain, Daniel Hepper / IBM VGA.
_FONT8X8_BYTES = _b64decode(
    b"AAAAAAAAAAAYPDwYGAAYADY2AAAAAAAANjZ/Nn82NgAMPgMeMB8MAABjMxgMZmMAHDYcbjszbgAGBgMAAAAAABgMBgYGDBgA"
    b"BgwYGBgMBgAAZjz/PGYAAAAMDD8MDAAAAAAAAAAMDAYAAAA/AAAAAAAAAAAADAwAYDAYDAYDAQA+Y3N7b2c+AAwODAwMDD8A"
    b"HjMwHAYzPwAeMzAcMDMeADg8NjN/MHgAPwMfMDAzHgAcBgMfMzMeAD8zMBgMDAwAHjMzHjMzHgAeMzM+MBgOAAAMDAAADAwA"
    b"AAwMAAAMDAYYDAYDBgwYAAAAPwAAPwAABgwYMBgMBgAeMzAYDAAMAD5je3t7Ax4ADB4zMz8zMwA/ZmY+ZmY/ADxmAwMDZjwA"
    b"HzZmZmY2HwB/RhYeFkZ/AH9GFh4WBg8APGYDA3NmfAAzMzM/MzMzAB4MDAwMDB4AeDAwMDMzHgBnZjYeNmZnAA8GBgZGZn8A"
    b"Y3d/f2tjYwBjZ297c2NjABw2Y2NjNhwAP2ZmPgYGDwAeMzMzOx44AD9mZj42ZmcAHjMHDjgzHgA/LQwMDAweADMzMzMzMz8A"
    b"MzMzMzMeDABjY2Nrf3djAGNjNhwcNmMAMzMzHgwMHgB/YzEYTGZ/AB4GBgYGBh4AAwYMGDBgQAAeGBgYGBgeAAgcNmMAAAAA"
    b"AAAAAAAAAP8MDBgAAAAAAAAAHjA+M24ABwYGPmZmOwAAAB4zAzMeADgwMD4zM24AAAAeMz8DHgAcNgYPBgYPAAAAbjMzPjAf"
    b"BwY2bmZmZwAMAA4MDAweADAAMDAwMzMeBwZmNh42ZwAODAwMDAweAAAAM39/a2MAAAAfMzMzMwAAAB4zMzMeAAAAO2ZmPgYP"
    b"AABuMzM+MHgAADtuZgYPAAAAPgMeMB8ACAw+DAwsGAAAADMzMzNuAAAAMzMzHgwAAABja39/NgAAAGM2HDZjAAAAMzMzPjAf"
    b"AAA/GQwmPwA4DAwHDAw4ABgYGAAYGBgABwwMOAwMBwBuOwAAAAAAAA=="
)


class _Font8x8:
    FIRST = 32
    LAST = 127
    WIDTH = 8
    HEIGHT = 8
    FONT = _FONT8X8_BYTES


FONT8X8 = _Font8x8()

# Cache of 256-entry bit -> 2-byte color lookup tables, keyed by (fg, bg).
# Rebuilt only when the color pair changes.
_GLYPH_CACHE = {}


def _glyph_table(fg, bg):
    key = (fg, bg)
    table = _GLYPH_CACHE.get(key)
    if table is None:
        if len(_GLYPH_CACHE) >= 8:
            _GLYPH_CACHE.clear()
        table = []
        for value in range(256):
            row = bytearray(16)
            for bit in range(8):
                row[bit * 2:bit * 2 + 2] = fg if value & (0x80 >> bit) else bg
            table.append(bytes(row))
        _GLYPH_CACHE[key] = table
    return table


class ST7789:
    """Driver for ST7789 SPI displays.

    Args:
        spi: machine.SPI instance (MOSI only; MISO may be None). On ESP32
            with IDF 5.x, clock it below 26.67 MHz (20 MHz recommended).
        width, height: visible panel size in portrait order. Optional: when
            omitted, hardware init is deferred until config(panel=...) is
            called, so the size only needs to be written once. ``panel=``
            may be used instead of width/height.
        reset, dc, cs, backlight: machine.Pin (or PWM for backlight).
        rotation: 0..3, see ``rotation()``.
        color_order: RGB or BGR (default BGR, matches most ESP32 modules).
        custom_init: ((command, data, delay_ms), ...) overrides power-on init.
        custom_rotations: ((madctl, w, h, xstart, ystart, needs_swap), ...).
        xstart, ystart: override the offsets of the selected rotation table.
        invert: send INVON on init (default True, matches upstream).
        chunk_size: max bytes per SPI write (default 4096).
        brightness: 0..255, used when backlight is a PWM object.
        lock: optional thread lock with acquire()/release().
        mirror_x: flip horizontally (fixes mirrored text on some modules).
        mirror_y: flip vertically (fixes upside-down modules).
    """

    def __init__(self, spi, width=None, height=None, reset=None, dc=None,
                 cs=None, backlight=None, rotation=0, color_order=BGR,
                 custom_init=None, custom_rotations=None,
                 xstart=None, ystart=None, invert=True,
                 chunk_size=4096, brightness=255, lock=None,
                 mirror_x=False, mirror_y=False, reverse_text=False,
                 panel=None):
        if dc is None:
            raise ValueError("dc pin is required")

        # Size may be given as width/height or as a panel string.  When it is
        # omitted entirely, no hardware is touched here: config(panel=...)
        # performs the one-time power-on sequence once the size is known.
        if panel is not None and (width is None or height is None):
            width, height = _parse_panel(panel)

        self.custom_init = custom_init
        self.custom_rotations = custom_rotations
        self.xstart_override = xstart
        self.ystart_override = ystart
        self._rotation = rotation
        self._invert = bool(invert)
        # Remember the requested level so a deferred config() can apply it.
        self._brightness = brightness

        self.spi = spi
        self.reset = reset
        self.dc = dc
        self.cs = cs
        self.backlight = backlight
        self.color_order = color_order
        self.mirror_x = bool(mirror_x)
        self.mirror_y = bool(mirror_y)
        # Some modules mirror the writing order but not the glyph shapes.
        # Reverse only the character order, leaving each glyph untouched.
        self.reverse_text = bool(reverse_text)
        self.chunk_size = max(2, (int(chunk_size) // 2) * 2)
        self.lock = lock
        self._pixel_cache = {}
        self.xstart = 0
        self.ystart = 0
        self.needs_swap = False
        self.madctl = 0

        if width is None or height is None:
            self._deferred = True
            self.rotations = ()
            self.physical_width = 0
            self.physical_height = 0
            self.width = 0
            self.height = 0
            self.init_cmds = ()
            return

        self._deferred = False
        self._build_rotations(width, height)
        self._start_display(rotation, self._invert, brightness)

    def _build_rotations(self, width, height):
        """Build the rotation table and record the physical panel size."""
        table = self.custom_rotations or self._find_rotations(width, height)
        if not table:
            names = ", ".join("%dx%d" % (w, h) for w, h, _ in _SUPPORTED_DISPLAYS)
            raise ValueError("Unsupported %dx%d display. Known: %s. "
                             "Use custom_rotations for other panels." %
                             (width, height, names))
        xs, ys = self.xstart_override, self.ystart_override
        if xs is not None or ys is not None:
            xs = 0 if xs is None else xs
            ys = 0 if ys is None else ys
            table = tuple(
                (madctl, w, h, xs, ys, swap)
                for (madctl, w, h, _x, _y, swap) in table
            )
        self.rotations = table
        self.physical_width = width
        self.physical_height = height

    def _start_display(self, rotation, invert, brightness):
        """Run the one-time power-on sequence once the size is known."""
        commands = self.custom_init or _ST7789_INIT_CMDS
        if not invert:
            commands = tuple(
                (0x20, b"\x00", 0) if cmd == 0x21 else (cmd, data, delay)
                for (cmd, data, delay) in commands
            )
        self.init_cmds = commands
        self.hard_reset()
        self.init(commands)
        # Upstream does this twice: some modules ignore the first sequence.
        self.init(commands)
        self.rotation(rotation)
        self.fill(BLACK)
        self.set_brightness(brightness)
        if self.backlight is not None and not self._is_pwm(self.backlight):
            self.backlight.value(1 if brightness else 0)

    def _require_size(self):
        if self._deferred:
            raise RuntimeError(_NOT_READY)

    @staticmethod
    def _find_rotations(width, height):
        for panel_w, panel_h, table in _SUPPORTED_DISPLAYS:
            if panel_w == width and panel_h == height:
                return table
        return None

    @staticmethod
    def _is_pwm(obj):
        return hasattr(obj, "duty_u16") or hasattr(obj, "duty")

    # -----------------------------------------------------------------------
    # Low level
    # -----------------------------------------------------------------------
    def init(self, commands):
        """Send a sequence of (command, data, delay_ms) tuples."""
        for command, data, delay in commands:
            self._write(command, data if data else None)
            if delay:
                sleep_ms(delay)

    def _write(self, command=None, data=None):
        """Write command and/or data; CS is always released at the end."""
        if self.lock:
            self.lock.acquire()
        try:
            if self.cs:
                self.cs.off()
            try:
                if command is not None:
                    self.dc.off()
                    if isinstance(command, int):
                        self.spi.write(bytes((command,)))
                    else:
                        self.spi.write(command)
                if data is not None:
                    self.dc.on()
                    view = memoryview(data)
                    if len(view) <= self.chunk_size:
                        self.spi.write(view)
                    else:
                        step = self.chunk_size
                        for offset in range(0, len(view), step):
                            self.spi.write(view[offset:offset + step])
            finally:
                if self.cs:
                    self.cs.on()
        finally:
            if self.lock:
                self.lock.release()

    def hard_reset(self):
        if self.cs:
            self.cs.off()
        if self.reset:
            self.reset.on()
            sleep_ms(10)
            self.reset.off()
            sleep_ms(10)
            self.reset.on()
        sleep_ms(120)
        if self.cs:
            self.cs.on()

    def soft_reset(self):
        self._write(_SWRESET)
        sleep_ms(150)

    def reset_display(self):
        """Full software reset followed by the original init sequence."""
        self.soft_reset()
        self.init(self.init_cmds)
        self.rotation(self._rotation)

    def _packed(self, color):
        key = (color & 0xFFFF, self.needs_swap)
        packed = self._pixel_cache.get(key)
        if packed is None:
            packed = struct.pack("<H" if self.needs_swap else ">H", color & 0xFFFF)
            if len(self._pixel_cache) > 32:
                self._pixel_cache.clear()
            self._pixel_cache[key] = packed
        return packed

    def _clip(self, x, y, w, h):
        self._require_size()
        if w <= 0 or h <= 0:
            return None
        x0 = x if x > 0 else 0
        y0 = y if y > 0 else 0
        x1 = x + w if x + w < self.width else self.width
        y1 = y + h if y + h < self.height else self.height
        if x0 >= x1 or y0 >= y1:
            return None
        return x0, y0, x1 - x0, y1 - y0

    def set_window(self, x0, y0, x1, y1):
        """Select a rectangular RAM window; returns False if out of bounds."""
        self._require_size()
        if not (0 <= x0 <= x1 < self.width and 0 <= y0 <= y1 < self.height):
            return False
        self._write(_CASET, struct.pack(">HH", x0 + self.xstart, x1 + self.xstart))
        self._write(_RASET, struct.pack(">HH", y0 + self.ystart, y1 + self.ystart))
        self._write(_RAMWR)
        return True

    def _set_window(self, x0, y0, x1, y1):
        return self.set_window(x0, y0, x1, y1)

    # -----------------------------------------------------------------------
    # Power / display control
    # -----------------------------------------------------------------------
    def config(self, rotation=None, panel=None, mirror_x=None, mirror_y=None,
               reverse_text=None, invert=None, color_order=None,
               brightness=None, width=None, height=None):
        """Configure the panel in place, without rebuilding the object.

        If the instance was created without a size, supply it here with
        ``panel`` (or ``width``/``height``); this runs the one-time power-on
        sequence.  On an already-initialised display only the arguments you
        actually pass are changed, so the rest keep their current values.

        Example:
            tft = st7789.ST7789(spi, dc=dc, cs=cs, reset=reset, ...)
            tft.config(panel="240x320", rotation=0,
                       mirror_x=True, reverse_text=True)
        """
        if panel is not None:
            w, h = _parse_panel(panel)
        elif width is not None or height is not None:
            w = self.physical_width if width is None else width
            h = self.physical_height if height is None else height
        else:
            w = h = None

        starting = False
        if w is not None and h is not None:
            if self._deferred:
                self._build_rotations(w, h)
                self._deferred = False
                starting = True
            elif (w, h) != (self.physical_width, self.physical_height):
                table = self._find_rotations(w, h)
                if not table:
                    raise ValueError("Unsupported %dx%d display" % (w, h))
                xs, ys = self.xstart, self.ystart
                self.rotations = tuple(
                    (m, pw, ph, xs, ys, swap)
                    for (m, pw, ph, _x, _y, swap) in table
                )
                self.physical_width = w
                self.physical_height = h

        if mirror_x is not None:
            self.mirror_x = bool(mirror_x)
        if mirror_y is not None:
            self.mirror_y = bool(mirror_y)
        if reverse_text is not None:
            self.reverse_text = bool(reverse_text)
        if color_order is not None:
            self.color_order = color_order
        if invert is not None:
            self._invert = bool(invert)

        target = self._rotation if rotation is None else rotation

        if starting:
            level = self._brightness if brightness is None else brightness
            self._start_display(target, self._invert, level)
            return self

        self._require_size()
        self.rotation(target)
        if invert is not None:
            self.inversion_mode(bool(invert))
        if brightness is not None:
            self.set_brightness(brightness)
        return self

    def rotation(self, rotation):
        """Set rotation: 0 portrait, 1 landscape, 2 flipped portrait, 3 flipped landscape."""
        self._require_size()
        rotation %= len(self.rotations)
        self._rotation = rotation
        madctl, w, h, xs, ys, swap = self.rotations[rotation]
        if self.color_order == BGR:
            madctl |= _MADCTL_BGR
        else:
            madctl &= ~_MADCTL_BGR
        if self.mirror_x:
            madctl |= _MADCTL_MX
        if self.mirror_y:
            madctl |= _MADCTL_MY
        self.madctl = madctl & 0xFF  # handy for debugging module orientation
        self.width = w
        self.height = h
        self.xstart = xs
        self.ystart = ys
        self.needs_swap = swap
        self._pixel_cache.clear()
        self._write(_MADCTL, bytes((madctl & 0xFF,)))

    def sleep_mode(self, value):
        self._write(_SLPIN if value else _SLPOUT)

    def sleep(self):
        """Enter deep sleep (call wake() to resume)."""
        self.sleep_mode(True)

    def wake(self):
        """Leave sleep mode."""
        self.sleep_mode(False)
        sleep_ms(120)

    def inversion_mode(self, value):
        self._write(_INVON if value else _INVOFF)

    def invert_display(self, value):
        self.inversion_mode(value)

    def set_brightness(self, level):
        """0..255; works with a PWM object or a plain backlight Pin."""
        level = 0 if level < 0 else (255 if level > 255 else int(level))
        self._brightness = level
        if self.backlight is None:
            return
        if hasattr(self.backlight, "duty_u16"):
            self.backlight.duty_u16(level * 257)
        elif hasattr(self.backlight, "duty"):
            self.backlight.duty(level * 1023 // 255)
        else:
            self.backlight.value(1 if level else 0)

    def brightness(self):
        return self._brightness

    def deinit(self):
        self.fill(BLACK)
        self._write(_DISPOFF)
        self.sleep_mode(True)
        self.set_brightness(0)

    def vscrdef(self, tfa, vsa, bfa):
        """Set vertical scroll area (top fixed, scroll, bottom fixed lines)."""
        self._write(_VSCRDEF, struct.pack(">HHH", tfa, vsa, bfa))

    def vscsad(self, vssa):
        """Set vertical scroll start address."""
        self._write(_VSCSAD, struct.pack(">H", vssa))

    # -----------------------------------------------------------------------
    # Drawing primitives
    # -----------------------------------------------------------------------
    def pixel(self, x, y, color):
        if self._clip(x, y, 1, 1) is None:
            return
        self.set_window(x, y, x, y)
        self._write(None, self._packed(color))

    def fill_rect(self, x, y, width, height, color):
        area = self._clip(x, y, width, height)
        if area is None:
            return
        x0, y0, w, h = area
        if not self.set_window(x0, y0, x0 + w - 1, y0 + h - 1):
            return
        count = w * h
        pixel = self._packed(color)
        per_write = self.chunk_size // 2
        if count <= per_write:
            self._write(None, pixel * count)
        else:
            block = pixel * per_write
            full, rest = divmod(count, per_write)
            for _ in range(full):
                self._write(None, block)
            if rest:
                self._write(None, pixel * rest)

    def fill(self, color):
        self.fill_rect(0, 0, self.width, self.height, color)

    def rect(self, x, y, w, h, color):
        if w <= 0 or h <= 0:
            return
        self.fill_rect(x, y, w, 1, color)
        self.fill_rect(x, y + h - 1, w, 1, color)
        self.fill_rect(x, y + 1, 1, h - 2, color)
        self.fill_rect(x + w - 1, y + 1, 1, h - 2, color)

    def hline(self, x, y, length, color):
        self.fill_rect(x, y, length, 1, color)

    def vline(self, x, y, length, color):
        self.fill_rect(x, y, 1, length, color)

    def line(self, x0, y0, x1, y1, color):
        """Bresenham line drawn as horizontal/vertical runs (few SPI writes)."""
        steep = abs(y1 - y0) > abs(x1 - x0)
        if steep:
            x0, y0 = y0, x0
            x1, y1 = y1, x1
        if x0 > x1:
            x0, x1 = x1, x0
            y0, y1 = y1, y0
        dx = x1 - x0
        dy = abs(y1 - y0)
        err = dx // 2
        ystep = 1 if y0 < y1 else -1
        while x0 <= x1:
            y = y0
            run = x0
            while x0 <= x1:
                err -= dy
                if err < 0:
                    break
                x0 += 1
            # x0 is one past the run when the line ends, otherwise it is the
            # first pixel of the next run.
            end = x0 if x0 <= x1 else x0 - 1
            length = end - run + 1
            if steep:
                self.fill_rect(y, run, 1, length, color)
            else:
                self.fill_rect(run, y, length, 1, color)
            if x0 > x1:
                break
            y0 += ystep
            err += dx
            x0 += 1

    def circle(self, xc, yc, radius, color, fill=False):
        """Midpoint circle; set fill=True for a filled disc."""
        if radius < 0:
            return
        x = 0
        y = radius
        d = 3 - 2 * radius
        while x <= y:
            if fill:
                self.fill_rect(xc - x, yc + y, 2 * x + 1, 1, color)
                self.fill_rect(xc - x, yc - y, 2 * x + 1, 1, color)
                self.fill_rect(xc - y, yc + x, 2 * y + 1, 1, color)
                self.fill_rect(xc - y, yc - x, 2 * y + 1, 1, color)
            else:
                for px, py in ((x, y), (y, x), (-x, y), (-y, x),
                               (x, -y), (y, -x), (-x, -y), (-y, -x)):
                    self.pixel(xc + px, yc + py, color)
            if d < 0:
                d += 4 * x + 6
            else:
                d += 4 * (x - y) + 10
                y -= 1
            x += 1

    def blit_buffer(self, buffer, x, y, width, height,
                    src_x=0, src_y=0, src_stride=0):
        """Copy RGB565 big-endian pixel data to the panel.

        src_x/src_y/src_stride allow drawing a cropped region of a larger
        buffer (used internally for clipped glyphs).
        """
        if width <= 0 or height <= 0:
            return
        stride = src_stride if src_stride else width * 2
        view = memoryview(buffer)
        needed = (src_y + height - 1) * stride + (src_x + width) * 2
        if len(view) < needed:
            raise ValueError("buffer too small: need %d bytes" % needed)

        x0 = x if x > 0 else 0
        y0 = y if y > 0 else 0
        x1 = x + width if x + width < self.width else self.width
        y1 = y + height if y + height < self.height else self.height
        if x0 >= x1 or y0 >= y1:
            return
        ox = x0 - x
        oy = y0 - y
        if not self.set_window(x0, y0, x1 - 1, y1 - 1):
            return

        if stride == width * 2 and x1 - x0 == width:
            start = (src_y + oy) * stride
            end = start + (y1 - y0) * stride
            self._write(None, view[start:end])
            return

        row_len = (x1 - x0) * 2
        src_col = (src_x + ox) * 2
        for row in range(y0, y1):
            start = (src_y + row - y) * stride + src_col
            self._write(None, view[start:start + row_len])

    def blit_framebuf(self, fb, x=0, y=0, transparent=-1):
        """Draw a framebuf.FrameBuffer (RGB565/native color values).

        ``transparent`` is a native framebuf color value; those pixels are
        skipped (slower path, one SPI write per pixel).
        """
        w = fb.width
        h = fb.height
        area = self._clip(x, y, w, h)
        if area is None:
            return
        dx, dy, cw, ch = area
        sx = dx - x
        sy = dy - y
        if transparent >= 0:
            for row in range(ch):
                for col in range(cw):
                    value = fb.pixel(sx + col, sy + row)
                    if value != transparent:
                        self.pixel(dx + col, dy + row, value)
            return
        if not self.set_window(dx, dy, dx + cw - 1, dy + ch - 1):
            return
        row = bytearray(cw * 2)
        for line in range(ch):
            for col in range(cw):
                row[col * 2:col * 2 + 2] = self._packed(fb.pixel(sx + col, sy + line))
            self._write(None, row)

    # -----------------------------------------------------------------------
    # Text and images
    # -----------------------------------------------------------------------
    def _text_order(self, string):
        """Reverse character order only (never the glyph pixels themselves)."""
        if not self.reverse_text:
            return string
        result = ""
        for ch in string:
            result = ch + result
        return result

    def _render_glyph(self, font, code, table):
        width_bytes = font.WIDTH // 8
        size = width_bytes * font.HEIGHT
        index = (code - font.FIRST) * size
        row_bytes = font.WIDTH * 2
        buf = bytearray(row_bytes * font.HEIGHT)
        data = font.FONT
        for row in range(font.HEIGHT):
            base = row * row_bytes
            for col in range(width_bytes):
                segment = table[data[index + row * width_bytes + col]]
                offset = base + col * 16
                buf[offset:offset + 16] = segment
        return buf

    def _blit_glyph(self, buf, width, height, x, y):
        x0 = x if x > 0 else 0
        y0 = y if y > 0 else 0
        x1 = x + width if x + width < self.width else self.width
        y1 = y + height if y + height < self.height else self.height
        if x0 >= x1 or y0 >= y1:
            return
        self.blit_buffer(buf, x0, y0, x1 - x0, y1 - y0,
                         src_x=x0 - x, src_y=y0 - y)

    def text(self, font, string, x0, y0, color=WHITE, background=BLACK):
        """Draw text with a bitmap font module (8 or 16 pixel wide glyphs).

        For quick text without a font module use ``draw_text()`` or pass
        ``st7789.FONT8X8`` as ``font``.
        """
        table = _glyph_table(self._packed(color), self._packed(background))
        width = font.WIDTH
        height = font.HEIGHT
        string = self._text_order(string)
        for ch in string:
            code = ord(ch)
            if font.FIRST <= code < font.LAST:
                glyph = self._render_glyph(font, code, table)
                self._blit_glyph(glyph, width, height, x0, y0)
            x0 += width

    def draw_text(self, string, x, y, color=WHITE, bg=BLACK, scale=1):
        """Draw text with the built-in 8x8 ASCII font, optionally scaled."""
        if scale <= 1:
            self.text(FONT8X8, string, x, y, color, bg)
            return
        table = _glyph_table(self._packed(color), self._packed(bg))
        sw = 8 * scale
        sh = 8 * scale
        string = self._text_order(string)
        for ch in string:
            code = ord(ch)
            if FONT8X8.FIRST <= code < FONT8X8.LAST:
                glyph = self._render_glyph(FONT8X8, code, table)
                scaled = bytearray(sw * sh * 2)
                # MicroPython does not support bytearray * int, so fill each
                # scaled pixel explicitly instead of multiplying slices.
                for row in range(8):
                    for col in range(8):
                        hi = glyph[row * 16 + col * 2]
                        lo = glyph[row * 16 + col * 2 + 1]
                        for dy in range(scale):
                            base = ((row * scale + dy) * sw + col * scale) * 2
                            for dx in range(scale):
                                scaled[base + dx * 2] = hi
                                scaled[base + dx * 2 + 1] = lo
                self._blit_glyph(scaled, sw, sh, x, y)
            x += sw

    def text_width(self, string, font=None, scale=1):
        """Width in pixels of ``string`` in a bitmap font (default: built-in)."""
        if font is None:
            font = FONT8X8
        width = 0
        for ch in string:
            code = ord(ch)
            if font.FIRST <= code < font.LAST:
                width += font.WIDTH
        return width * scale

    def write(self, font, string, x, y, fg=WHITE, bg=BLACK):
        """Draw text generated by font_to_py.py (variable-width TrueType fonts)."""
        table = _glyph_table(self._packed(fg), self._packed(bg))
        for ch in string:
            try:
                index = font.MAP.index(ch)
            except ValueError:
                continue
            offset = index * font.OFFSET_WIDTH
            bit = font.OFFSETS[offset]
            for i in range(1, font.OFFSET_WIDTH):
                bit = (bit << 8) + font.OFFSETS[offset + i]
            char_width = font.WIDTHS[index]
            buf = bytearray(char_width * font.HEIGHT * 2)
            bits = font.BITMAPS
            for i in range(char_width * font.HEIGHT):
                if bits[bit >> 3] & (0x80 >> (bit & 7)):
                    buf[i * 2:i * 2 + 2] = table[1]
                else:
                    buf[i * 2:i * 2 + 2] = table[0]
                bit += 1
            self._blit_glyph(buf, char_width, font.HEIGHT, x, y)
            x += char_width

    def write_width(self, font, string):
        width = 0
        for ch in string:
            try:
                width += font.WIDTHS[font.MAP.index(ch)]
            except ValueError:
                pass
        return width

    def bitmap(self, bitmap, x, y, index=0):
        """Draw an image produced by bitmap_to_py.py."""
        width = bitmap.WIDTH
        height = bitmap.HEIGHT
        bpp = bitmap.BPP
        bit = bpp * width * height * index
        palette = bitmap.PALETTE
        buf = bytearray(width * height * 2)
        source = bitmap.BITMAP
        for i in range(width * height):
            value = 0
            for _ in range(bpp):
                value = (value << 1) | ((source[bit >> 3] >> (7 - (bit & 7))) & 1)
                bit += 1
            buf[i * 2:i * 2 + 2] = self._packed(palette[value])
        self._blit_glyph(buf, width, height, x, y)

    def pbitmap(self, bitmap, x, y, index=0):
        """Draw a converted bitmap row by row (low RAM usage)."""
        width = bitmap.WIDTH
        height = bitmap.HEIGHT
        bpp = bitmap.BPP
        bit = bpp * width * height * index
        palette = bitmap.PALETTE
        source = bitmap.BITMAP
        row = bytearray(width * 2)
        for iy in range(height):
            for ix in range(width):
                value = 0
                for _ in range(bpp):
                    value = (value << 1) | ((source[bit >> 3] >> (7 - (bit & 7))) & 1)
                    bit += 1
                row[ix * 2:ix * 2 + 2] = self._packed(palette[value])
            self._blit_glyph(row, width, 1, x, y + iy)

    def polygon(self, points, x, y, color, angle=0, center_x=0, center_y=0):
        """Draw the outline of a polygon, optionally rotated (radians)."""
        if len(points) < 3:
            raise ValueError("polygon needs at least 3 points")
        if angle:
            cos_a = cos(angle)
            sin_a = sin(angle)
            rotated = []
            for point in points:
                px = point[0] - center_x
                py = point[1] - center_y
                rotated.append((
                    x + center_x + int(px * cos_a - py * sin_a),
                    y + center_y + int(px * sin_a + py * cos_a),
                ))
        else:
            rotated = [(x + int(p[0]), y + int(p[1])) for p in points]
        for i in range(1, len(rotated)):
            self.line(rotated[i - 1][0], rotated[i - 1][1],
                      rotated[i][0], rotated[i][1], color)
        self.line(rotated[-1][0], rotated[-1][1],
                  rotated[0][0], rotated[0][1], color)


# ---------------------------------------------------------------------------
# Module-level factory (formerly tft_config.py).  machine is imported lazily
# so that st7789.py still imports cleanly on a CPython test host.
# ---------------------------------------------------------------------------
def config(rotation=0, panel="240x240", baudrate=DEFAULT_SPI_CLOCK, spi_id=2,
           pins=None, invert=True, pwm_backlight=False, brightness=255,
           mirror_x=False, mirror_y=False, reverse_text=False):
    """Create SPI/Pins and return a ready-to-use ST7789 instance.

    This replaces tft_config.config().  Alternatively, build the ST7789
    yourself and call its ``config()`` method, e.g.::

        tft = st7789.ST7789(spi, dc=dc, cs=cs, ...)
        tft.config(panel="240x320", mirror_x=True, reverse_text=True)

    Args:
        rotation: 0..3.
        panel: one of PANELS; must match the physical screen.
        baudrate: SPI clock, clamped to MAX_SPI_CLOCK (26 MHz) because newer
            ESP32 firmware refuses higher values.
        spi_id: SPI bus number (2 is VSPI on classic ESP32).
        pins: dict overriding any key in PINS.
        invert: False if colours look like a photo negative.
        pwm_backlight: use PWM on the backlight pin for dimming.
        brightness: 0..255.
        mirror_x / mirror_y: correct a mirrored/upside-down image.
        reverse_text: correct a right-to-left string with correct glyphs.
    """
    from machine import Pin, SPI

    width, height = _parse_panel(panel)
    settings = dict(PINS)
    if pins:
        settings.update(pins)
    miso = None if settings["miso"] is None else Pin(settings["miso"])
    clock = min(int(baudrate), MAX_SPI_CLOCK)

    spi = SPI(
        spi_id,
        baudrate=clock,
        sck=Pin(settings["sck"]),
        mosi=Pin(settings["mosi"]),
        miso=miso,
    )

    if settings["bl"] is None:
        backlight = None
    elif pwm_backlight:
        from machine import PWM
        backlight = PWM(Pin(settings["bl"]), freq=1000)
    else:
        backlight = Pin(settings["bl"], Pin.OUT)

    return ST7789(
        spi,
        width,
        height,
        reset=None if settings["reset"] is None else Pin(settings["reset"], Pin.OUT),
        cs=None if settings["cs"] is None else Pin(settings["cs"], Pin.OUT),
        dc=Pin(settings["dc"], Pin.OUT),
        backlight=backlight,
        rotation=rotation,
        invert=invert,
        brightness=brightness,
        mirror_x=mirror_x,
        mirror_y=mirror_y,
        reverse_text=reverse_text,
    )
