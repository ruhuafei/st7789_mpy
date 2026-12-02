"""ESP32 + ST7789 wiring presets.

Edit PINS to match your own board, or pass ``pins={...}`` to config().
The defaults are the common VSPI wiring for classic ESP32 dev boards.
SPI clock defaults to 20 MHz and is clamped to 26 MHz (ESP32/IDF 5.x limit).
IMPORTANT: the default panel is "240x240". For a 240x320 module call
config(panel="240x320") or the lower 80 rows will never be refreshed.
"""

from machine import Pin, SPI
import st7789

# Classic ESP32 (ESP32-WROOM-32 / 30-pin dev board), VSPI.
# sck=18, mosi=19, cs=5, dc=16, reset=23, backlight=4 is the most common
# "ESP32 + 1.3inch ST7789" combination sold on AliExpress / Taobao.
PINS = {
    "sck": 18,
    "mosi": 19,
    "miso": None,
    "cs": 5,
    "dc": 16,
    "reset": 23,
    "bl": 4,
}

# For ESP32-S3 boards (e.g. many 1.69" 240x280 modules) try:
#   PINS = dict(sck=12, mosi=11, miso=None, cs=10, dc=13, reset=9, bl=15)
#   config(spi_id=2, panel="240x280", pins=PINS)

PANELS = ("240x240", "240x320", "135x240", "240x280", "170x320", "128x160", "128x128")

# ESP32 + IDF 5.5 (MicroPython v1.29) rejects clocks >= 26666666 Hz and can
# crash on the first spi.write().  Keep a safety margin below that limit.
MAX_SPI_CLOCK = 26000000
DEFAULT_SPI_CLOCK = 20000000


def config(rotation=0, panel="240x240", baudrate=DEFAULT_SPI_CLOCK, spi_id=2,
           pins=None, invert=True, pwm_backlight=False, brightness=255,
           mirror_x=False, mirror_y=False, reverse_text=False):
    """Create and return a configured ST7789 instance.

    Args:
        rotation: 0..3.
        panel: one of PANELS (visible resolution).
        baudrate: SPI clock; silently clamped to MAX_SPI_CLOCK (26 MHz) because
            newer ESP32 firmware refuses higher values. Lower it to 10000000
            if the screen shows noise or long cables are used.
        spi_id: SPI bus number (2 is VSPI on classic ESP32).
        pins: optional dict overriding any key in PINS.
        invert: set False if colors look like a photo negative.
        pwm_backlight: use PWM on the backlight pin for dimming.
        brightness: 0..255, only meaningful with pwm_backlight=True.
        mirror_x: set True if text/graphics appear left-right mirrored.
        mirror_y: set True if the image appears upside down.
        reverse_text: set True if glyphs look correct but the whole string
            reads right-to-left (e.g. "MicroPython" shows as "nohtyPpM").
            Reverses only character order, not the glyph shapes.
    """
    if panel not in PANELS:
        raise ValueError("panel must be one of: %s" % ", ".join(PANELS))

    settings = dict(PINS)
    if pins:
        settings.update(pins)

    width, height = int(panel.split("x")[0]), int(panel.split("x")[1])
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

    return st7789.ST7789(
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
