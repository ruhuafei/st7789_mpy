"""最小的屏幕测试：只在屏幕上显示一行 "MicroPython"。

用法：
  1. 把 st7789.py、tft_config.py 和本文件都上传到开发板；
  2. 复位开发板（若把本文件另存为 main.py，开机就会自动运行）；
     或在 REPL 里执行：
         >>> import display_test
"""

import st7789
import tft_config

# 按你的屏幕修改这几处：
#   panel 改成实际分辨率（你的屏是 240x320）；
#   mirror_x=True 修正字母本身左右镜像；
#   reverse_text=True 修正整串文字顺序反了（显示成 nohtyPpM）。
tft = tft_config.config(rotation=0, panel="240x320", mirror_x=True, mirror_y=False, reverse_text=True)
# tft_config.config参数：显示方向、屏幕分辨率、左右镜像、上下镜像、文字反序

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
