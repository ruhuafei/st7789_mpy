"""ST7789 demo for ESP32. Upload st7789.py, tft_config.py and this file."""

import time
from machine import Pin, SPI
import st7789

# 先建 SPI 和引脚，再建屏幕对象，最后用 tft.config() 设置参数。
spi = SPI(2, baudrate=20000000, sck=Pin(18), mosi=Pin(19), miso=None)
tft = st7789.ST7789(
    spi,
    reset=Pin(23, Pin.OUT), cs=Pin(5, Pin.OUT),
    dc=Pin(16, Pin.OUT), backlight=Pin(4, Pin.OUT),
)
# 240x320 面板 + 两个校正开关：
#   mirror_x=True   修正字母本身左右镜像
#   reverse_text=True 修正整串文字顺序反了（如显示成 nohtyPpM）
# 若屏幕尺寸不同或不需要校正，改 panel / 去掉对应开关即可。
tft.config(rotation=0, panel="240x320", mirror_x=True,
           mirror_y=False, reverse_text=True)


def banner(title):
    tft.fill(st7789.BLACK)
    tft.rect(0, 0, tft.width, tft.height, st7789.CYAN)
    tft.draw_text(title, 4, 4, st7789.WHITE, st7789.BLACK, scale=2)
    time.sleep_ms(600)


def color_bars():
    colors = (st7789.RED, st7789.GREEN, st7789.BLUE,
              st7789.CYAN, st7789.MAGENTA, st7789.YELLOW, st7789.WHITE)
    bar_h = max(1, tft.height // len(colors))
    for i, color in enumerate(colors):
        tft.fill_rect(0, i * bar_h, tft.width, bar_h, color)
    time.sleep_ms(700)


def primitives():
    tft.fill(st7789.BLACK)
    w, h = tft.width, tft.height
    tft.line(2, 2, w - 3, h - 3, st7789.RED)
    tft.line(w - 3, 2, 2, h - 3, st7789.GREEN)
    tft.rect(w // 4, h // 4, w // 2, h // 2, st7789.YELLOW)
    tft.circle(w // 2, h // 2, min(w, h) // 4, st7789.CYAN)
    tft.circle(w // 2, h // 2, min(w, h) // 8, st7789.MAGENTA, fill=True)
    tft.polygon([(10, h - 40), (40, h - 10), (70, h - 40)],
                0, 0, st7789.WHITE)
    time.sleep_ms(900)


def scrolling_text():
    tft.fill(st7789.NAVY)
    message = "MicroPython + ESP32 + ST7789  "
    x = tft.width
    for _ in range(0, tft.width // 8 + len(message) + 2):
        tft.fill_rect(0, tft.height // 2 - 8, tft.width, 16, st7789.NAVY)
        tft.text(st7789.FONT8X8, message, x, tft.height // 2 - 4,
                 st7789.YELLOW, st7789.NAVY)
        x -= 8
        time.sleep_ms(30)


def main():
    while True:
        banner("ST7789 OK")
        color_bars()
        primitives()
        scrolling_text()
        for rotation in range(4):
            tft.rotation(rotation)
            banner("ROT " + str(rotation))
            tft.draw_text(str(tft.width) + "x" + str(tft.height),
                          4, 20, st7789.GREEN, st7789.BLACK)
            time.sleep_ms(500)
        tft.rotation(0)
        if hasattr(tft, "set_brightness"):
            for level in (255, 128, 32, 255):
                tft.set_brightness(level)
                time.sleep_ms(200)


try:
    main()
except KeyboardInterrupt:
    tft.deinit()
