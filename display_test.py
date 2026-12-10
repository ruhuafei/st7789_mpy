"""最小的屏幕测试：只在屏幕上显示一行 "MicroPython"。

用法：
  1. 把 st7789.py 和本文件都上传到开发板（不再需要 tft_config.py）；
  2. 复位开发板（若把本文件另存为 main.py，开机就会自动运行）；
     或在 REPL 里执行：
         >>> import display_test
"""

from machine import Pin, SPI
import st7789

# 先建 SPI 和引脚，再建屏幕对象，最后用 tft.config() 设置参数。
# 尺寸只写在 config() 里一次，构造时不用再写 240, 320。
spi = SPI(2, baudrate=20000000, sck=Pin(18), mosi=Pin(19), miso=None)
tft = st7789.ST7789(
    spi,
    reset=Pin(23, Pin.OUT), cs=Pin(5, Pin.OUT),
    dc=Pin(16, Pin.OUT), backlight=Pin(4, Pin.OUT),
)
# 按你的屏幕修改这几处：
#   panel 改成实际分辨率（你的屏是 240x320）；
#   mirror_x=True 修正字母本身左右镜像；
#   reverse_text=True 修正整串文字顺序反了（显示成 nohtyPpM）。
tft.config(rotation=0, panel="240x320", mirror_x=True,
           mirror_y=False, reverse_text=True)

text = "MicroPython"
scale = 2

# 居中显示
text_width = len(text) * 8 * scale
text_height = 8 * scale
x = max(0, (tft.width - text_width) // 2)
y = max(0, (tft.height - text_height) // 2)

tft.fill(st7789.BLACK)
tft.draw_text(text, x, y, st7789.WHITE, st7789.BLACK, scale=scale)

# 串口提示，方便确认板上跑的是新版驱动
print("ST7789 v%s  %dx%d  -> %s" % (st7789.VERSION, tft.width, tft.height, text))
