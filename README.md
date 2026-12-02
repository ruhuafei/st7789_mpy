# ESP32 + ST7789 屏幕的 MicroPython 驱动（改进版）

## 结论先说

我对比了三类主流方案：

| 方案 | 形式 | 优点 | 缺点 | 适合谁 |
|---|---|---|---|---|
| [russhughes/st7789_mpy](https://github.com/russhughes/st7789_mpy) | C 模块 | 最快，功能最全 | 要给 MicroPython 固件打补丁并重新编译 | 愿意编译固件、追求极致帧率 |
| [russhughes/st7789py_mpy](https://github.com/russhughes/st7789py_mpy) | 纯 Python | 刷官方固件即可用，MIT，文档全，屏幕型号多 | 原版有几个工程细节问题（见下） | **绝大多数 ESP32 用户** |
| [devbis/st7789py_mpy](https://github.com/devbis/st7789py_mpy) | 纯 Python | 原始实现 | 只支持少数尺寸，功能少 | 仅作参考 |

本目录采用第二条作为底座，保留了原作者的 MIT 版权声明，并做了针对性改进。它可以直接运行在**官方 MicroPython ESP32 固件**上，不需要编译固件。

## 相对上游改了什么

1. **修复 CS 时序**：上游只发命令（没有数据）时不会拉高 CS，例如 `soft_reset()`、`sleep_mode()`、设置滚动地址之后 CS 一直处于选中状态；共享 SPI 总线时可能干扰其他设备。本版每次 `_write()` 结束都会释放 CS。
2. **所有图元都做边界裁剪**：上游画到屏幕边缘会越界写 RAM，文字靠近右/下边缘会整字符消失。本版 `fill_rect`/`line`/`circle`/`blit_buffer`/`text` 都支持裁剪。
3. **画线/圆改用连续像素段**：上游 `line()` 逐像素调用 `pixel()`，每个像素 4 次 SPI 事务；本版用 Bresenham + 水平/垂直段，一条 100 像素的线只需 1 次填充窗口写入。
4. **SPI 分块**：`blit_buffer` 和 `fill` 的数据按 `chunk_size`（默认 4096 字节）切分，避免某些固件单次 SPI 写入过大缓冲区时报错。
5. **内置 8x8 ASCII 字体**：公共领域的 IBM VGA 字模，直接 `draw_text()` 就能显示英文，不必额外上传字体模块；仍兼容上游的 bitmap / TrueType 字体模块。
6. **背光与电源控制**：`set_brightness()` 支持普通 Pin 和 PWM；新增 `sleep()`、`wake()`、`invert_display()`、`deinit()`、`reset_display()`。
7. **更多屏幕预设**：新增 240x280、170x320、128x160、320x240 的旋转/偏移表；其他尺寸可用 `custom_rotations` 或 `xstart/ystart`。
8. **可在电脑上测试**：去掉 viper/native 装饰器，逻辑可在 CPython + 假 SPI 下跑单元测试（`tests/`）。

> 说明：本目录的验证是**离线模拟 SPI 的逻辑测试**（31 项全部通过），并没有在真实屏幕上跑过。首次上板请按文档接线并逐步调试。

## 文件

- `st7789.py` — 驱动本体，单文件，上传到开发板根目录即可。
- `tft_config.py` — ESP32 接线与屏幕预设，按需修改引脚。
- `example.py` — 颜色条、图元、滚屏文字、四方向旋转演示。
- `tests/test_st7789.py`、`tests/test_tft_config.py` — 电脑端模拟测试（不需要开发板）。
- `README.md` — 本文档。

## 接线（默认配置）

经典 ESP32 开发板（WROOM-32，30 针）常见接法，`tft_config.py` 默认值：

| 屏幕引脚 | ESP32 GPIO |
|---|---|
| SCK / CLK | 18 |
| MOSI / SDA | 19 |
| CS | 5 |
| DC | 16 |
| RES / RST | 23 |
| BLK / LED | 4 |
| VCC | 3.3V |
| GND | GND |

注意：

- ST7789 模块是 **3.3V** 器件，不要接 5V；背光电流较大时建议用三极管/MOS 驱动而不是直接灌入 GPIO。
- 有些模块没有 CS 或 RST 引脚；在 `ST7789(...)` 里把对应参数设为 `None` 即可。
- ESP32-S3 常见另一组引脚：`sck=12, mosi=11, cs=10, dc=13, reset=9, bl=15`，用 `config(spi_id=2, pins={...})` 覆盖。
- 屏幕尺寸选择：`config(panel="240x240")`，可选值见 `tft_config.PANELS`。

### ⚠️ SPI 时钟上限（重要）

在 **ESP32 + IDF 5.5 / MicroPython v1.29** 上，SPI 时钟必须 **小于 26,666,666 Hz**。写成 40 MHz 时会出现
`E (...) spi_hal: The clock_speed_hz should less than 26666666`，随后第一次 `spi.write()` 触发 `LoadProhibited` 崩溃并重启。

`tft_config.py` 已把默认值改为 **20 MHz**，并会把传入的 `baudrate` 静默钳制到 26 MHz 以下。
如果你自己写 `SPI(...)`，请直接用 `20000000`；更保守可用 `10000000`。旧版 MicroPython 允许 40 MHz，但新固件不允许。

## 上传与运行

用 Thonny 最简单：把三个 `.py` 文件复制到设备根目录，然后把 `example.py` 另存为 `main.py` 并复位。

命令行（需要 `mpremote`，把 COM3 换成实际串口）：

```bash
mpremote connect COM3 fs cp st7789.py :st7789.py
mpremote connect COM3 fs cp tft_config.py :tft_config.py
mpremote connect COM3 fs cp example.py :main.py
mpremote connect COM3 repl
```

上传后在 REPL 里确认驱动版本，避免出现「旧文件导致 unexpected keyword argument」：

```python
>>> import st7789
>>> print(st7789.VERSION)
1.2.0
```

如果报 `AttributeError: VERSION` 或版本低于 `1.2.0`，说明开发板上的 `st7789.py` 没更新，重新执行上面的 `fs cp` 命令。

最小示例：

```python
from machine import Pin, SPI
import st7789

spi = SPI(2, baudrate=20000000, sck=Pin(18), mosi=Pin(19), miso=None)
tft = st7789.ST7789(spi, 240, 240,
                    reset=Pin(23, Pin.OUT), cs=Pin(5, Pin.OUT),
                    dc=Pin(16, Pin.OUT), backlight=Pin(4, Pin.OUT))

tft.fill(st7789.BLACK)
tft.draw_text("HELLO", 10, 10, st7789.WHITE, st7789.BLACK, scale=2)
tft.line(0, 0, 239, 239, st7789.RED)
tft.circle(120, 120, 60, st7789.CYAN)
tft.rotation(1)
```

## 常用 API

| 方法 | 说明 |
|---|---|
| `fill(color)` / `fill_rect(x,y,w,h,color)` | 清屏 / 实心矩形（自动裁剪） |
| `pixel(x,y,color)` / `hline` / `vline` / `line` | 基础图元 |
| `rect(x,y,w,h,color)` / `circle(x,y,r,color,fill=False)` | 空心矩形 / 圆 |
| `draw_text(s,x,y,fg,bg,scale=1)` | 内置 8x8 字体，无需外部字体 |
| `text(font,s,x,y,fg,bg)` | 上游格式的 bitmap 字体模块 |
| `write(font,s,x,y,fg,bg)` | `font_to_py.py` 生成的 TrueType 字体 |
| `blit_buffer(buf,x,y,w,h,src_x=0,src_y=0,src_stride=0)` | 写入 RGB565 大端像素数据 |
| `blit_framebuf(fb,x,y,transparent=-1)` | 显示 `framebuf.FrameBuffer` |
| `rotation(n)` | 0/1/2/3 旋转，自动交换宽高和偏移 |
| `set_brightness(0..255)` / `sleep()` / `wake()` / `deinit()` | 背光与电源 |
| `vscrdef(tfa,vsa,bfa)` / `vscsad(vssa)` | 硬件垂直滚动 |

颜色可以用命名常量（`WHITE`、`RED`…），或 `color565(r,g,b)`、`color565((r,g,b))`、`color565(0xRRGGBB)`。

## 常见问题

- **完全不亮 / 开机崩溃**：先确认 SPI 时钟不超过 26 MHz（见上节）；再检查 3.3V/GND、CS/DC/RST 引脚；尝试 `invert=False`。
- **颜色像照片底片**：设置 `invert=False`；如果红蓝互换，用 `color_order=st7789.RGB`（默认 `BGR`）。
- **字符左右镜像**：`config(..., mirror_x=True)`；如果上下颠倒用 `mirror_y=True`。这两个开关会设置 MADCTL 的 MX/MY 位，可用 `tft.madctl` 查看当前值。
- **每个字母方向正确，但整串顺序反了**（如 `MicroPython` 显示成 `nohtyPpM`）：`config(..., reverse_text=True)`。它只反转字符排列顺序，不镜像字母形状，与 `mirror_x` 不冲突。极简示例 `display_test.py` 已启用。
- **屏幕下半部分不刷新、保留旧颜色**：`panel` 参数必须与实际分辨率一致。240x320 屏要用 `config(panel="240x320")`；默认的 240x240 只写上面 240 行，下面 80 行会保持之前的内容。
- **画面整体偏移几行/几列**：说明面板的 RAM 起始行列与预设不同。旋转 0 下试 `xstart/ystart`，例如 240x280 常用 `(0, 20)`；四个方向都要配时用 `custom_rotations`，格式是 `((madctl, w, h, xstart, ystart, needs_swap), ...)`。
- **文字不显示**：上游 `text()` 需要专门转换过的字体模块；不传字体时用 `draw_text()`，或把 `st7789.FONT8X8` 作为 `font` 传入。
- **SPI 报错 / 花屏**：缩短杜邦线；降低 `baudrate`；把 `chunk_size` 改为 1024；确认 MISO 未占用。
- **内存不足**：不要为整屏分配 FrameBuffer；用 `blit_buffer()` 按行刷新。
- **旋转后坐标不对**：`rotation(1/3)` 之后 `tft.width`、`tft.height` 会互换，以这两个属性为准。

## 在电脑上跑测试

```bash
cd st7789_esp32
python -m unittest discover -s tests -v
```

测试用假的 SPI/Pin 记录命令与像素，覆盖 CS 释放、裁剪、色序、画线、旋转偏移、内置字体、分块写入、PWM 背光，以及 SPI 时钟上限钳制、镜像位、240x320 整屏刷新、只反转文字顺序而不改字形等 31 项。

## 许可

驱动主体继承 russhughes/st7789py_mpy 与 devbis/st7789py_mpy 的 MIT 许可；内置 8x8 字模为公共领域（Daniel Hepper / IBM VGA）。详见 `st7789.py` 文件头。
