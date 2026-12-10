# ESP32 + ST7789 MicroPython 驱动（改进版）

一个纯 Python 的 ST7789 屏幕驱动，可直接运行在**官方 MicroPython ESP32 固件**上，**无需重新编译固件**（当前版本 `1.4.0`）。基于 [russhughes/st7789py_mpy](https://github.com/russhughes/st7789py_mpy)（MIT）改进，保留原作者版权声明。

**从 1.4.0 起，接线预设、屏幕尺寸和所有配置都内建在 `st7789.py` 里**：构造屏幕对象时不必再写 `240, 320`，尺寸只在 `tft.config(panel=...)` 中写一次（见下方快速开始）。

## 特性

- **免编译固件**：单个 `st7789.py` 上传即可用，兼容官方 MicroPython。
- **更稳健**：CS 时序修复、所有图元边界裁剪、SPI 分块写入。
- **更快**：`line()` / `circle()` 用连续像素段代替逐像素 SPI 事务。
- **开箱即用的文字**：内置公共领域 8x8 ASCII 字体，`draw_text()` 直接显示，也兼容上游字体模块。
- **屏幕校正**：镜像开关（`mirror_x` / `mirror_y`）、文字顺序反转（`reverse_text`）、多尺寸预设与自定义偏移。
- **单文件配置**：接线常量与工厂方法内建，尺寸只在 `tft.config(panel=...)` 写一次（构造时可省略），也保留 `tft_config.py` 兼容层。
- **背光与电源**：PWM 调光、睡眠/唤醒、反色、软件复位。
- **可离线测试**：去掉 viper 装饰器，CPython + 假 SPI 即可跑 39 项单元测试。

## 选型对比

| 方案 | 形式 | 优点 | 局限 |
|---|---|---|---|
| [st7789_mpy](https://github.com/russhughes/st7789_mpy) | C 模块 | 最快、功能最全 | 需给固件打补丁并重编译 |
| **[st7789py_mpy](https://github.com/russhughes/st7789py_mpy)** | 纯 Python | 官方固件即用、MIT、支持屏幕多 | 原版有若干工程细节问题 |
| [devbis 版](https://github.com/devbis/st7789py_mpy) | 纯 Python | 原始实现 | 尺寸少、功能少 |

本仓库以第二项为底座并做针对性改进，适合绝大多数 ESP32 用户。

## 目录结构

| 文件 | 用途 |
|---|---|
| `st7789.py` | 驱动本体 + 接线预设 + 配置工厂，单文件上传即可 |
| `tft_config.py` | 兼容层（从 `st7789` 重导出），旧代码用 `import tft_config` 仍可工作 |
| `main.py` | **推荐入门**：分步教学主文件，每步带中文注释与串口提示，末尾附 API 速查表 |
| `display_test.py` | 极简测试：屏幕中央显示一行 `MicroPython` |
| `example.py` | 完整演示：颜色条、图元、滚屏、四方向旋转 |
| `tests/` | 电脑端模拟测试（`test_st7789.py`、`test_tft_config.py`），无需开发板 |

## 快速开始

### 1. 接线（默认配置）

经典 ESP32（WROOM-32，30 针）常见接法，即 `st7789.PINS` 默认值：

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

> ST7789 是 **3.3V** 器件，不要接 5V；背光电流较大时建议用三极管/MOS 驱动，而非直接灌入 GPIO。没有 CS/RST 引脚时把对应参数设为 `None`。ESP32-S3 常用另一组引脚：`sck=12, mosi=11, cs=10, dc=13, reset=9, bl=15`，用 `config(spi_id=2, pins={...})` 覆盖。

### 2. 上传

用 Thonny：把 `st7789.py`、`main.py` 复制到设备根目录，复位即可（`tft_config.py` 只在旧代码需要时上传）。建议先跑 `main.py` 按步骤学习，再换 `example.py` 看完整演示。

命令行（需要 `mpremote`，把 `COM3` 换成实际串口）：

```bash
mpremote connect COM3 fs cp st7789.py :st7789.py
mpremote connect COM3 fs cp main.py :main.py
mpremote connect COM3 repl
```

上传后确认版本，避免「旧文件导致 unexpected keyword argument / Display size not set」：

```python
>>> import st7789
>>> print(st7789.VERSION)
1.4.0
```

若报 `AttributeError: VERSION` 或版本低于 `1.4.0`，说明板上的 `st7789.py` 没更新，重新执行 `fs cp`。

### 3. 最小示例

```python
from machine import Pin, SPI
import st7789

spi = SPI(2, baudrate=20000000, sck=Pin(18), mosi=Pin(19), miso=None)
tft = st7789.ST7789(spi,
                    reset=Pin(23, Pin.OUT), cs=Pin(5, Pin.OUT),
                    dc=Pin(16, Pin.OUT), backlight=Pin(4, Pin.OUT))
tft.config(rotation=0, panel="240x320",
           mirror_x=True, mirror_y=False, reverse_text=True)

tft.fill(st7789.BLACK)
tft.draw_text("HELLO", 10, 10, st7789.WHITE, st7789.BLACK, scale=2)
tft.line(0, 0, 239, 319, st7789.RED)
tft.circle(120, 160, 60, st7789.CYAN)   # 空心圆；末位传 True 为实心
```

## 配置说明

创建屏幕对象后，用 `tft.config(...)` 一处改完所有参数——**只传你想改的，未传的保持原值**：

```python
tft.config(
    rotation=0,            # 0..3 旋转
    panel="240x320",       # 必须与实际分辨率一致
    mirror_x=True,         # 字母左右镜像时设 True
    mirror_y=False,        # 画面上下颠倒时设 True
    reverse_text=True,     # 字母方向对但整串顺序反时设 True
    invert=False,          # 颜色像底片时设 False（不传则不变）
    brightness=255,        # 背光亮度 0..255（不传则不变）
)
```

`config()` 会立即重发 MADCTL/尺寸设置，无需重新构造对象。构造时不写尺寸也能建对象（此时不访问硬件），第一次 `config(panel=...)` 才执行上电初始化；若一直没给尺寸就绘制，会报 `Display size not set`。旧写法 `ST7789(spi, 240, 320, ...)` 仍然兼容。

可选面板见 `st7789.PANELS`：`240x240`、`240x320`、`135x240`、`240x280`、`170x320`、`128x160`、`128x128`。

如果不想自己建 SPI 和引脚，也可以一行创建（接线用 `PINS`，时钟自动钳制）：

```python
tft = st7789.config(rotation=0, panel="240x320",
                    mirror_x=True, reverse_text=True)
```

旧代码里的 `tft_config.config(...)` 依然可用——`tft_config.py` 只是从 `st7789` 重导出的兼容层。

> **SPI 时钟上限**：ESP32 + IDF 5.5 / MicroPython v1.29 要求 SPI 时钟 < 26,666,666 Hz。写 40 MHz 会出现 `spi_hal: The clock_speed_hz should less than 26666666`，随后 `spi.write()` 触发 `LoadProhibited` 崩溃重启。`st7789.config()` 默认 20 MHz 并自动钳制；自己写 `SPI(...)` 时请用 `20000000`（或更保守的 `10000000`）。

## 常用 API

| 方法 | 说明 |
|---|---|
| `config(rotation,panel,mirror_x,...)` | 就地重配屏幕，只改传入的参数；模块级 `st7789.config(...)` 可一行创建并配置 |
| `fill(color)` / `fill_rect(x,y,w,h,color)` | 清屏 / 实心矩形（自动裁剪） |
| `pixel(x,y,color)` / `hline` / `vline` / `line` | 基础图元 |
| `rect(x,y,w,h,color)` / `circle(x,y,r,color,fill=False)` | 空心矩形 / 圆；`circle` 第 5 参数是布尔 `fill`，`False`/`0` 为空心、`True` 为实心 |
| `draw_text(s,x,y,fg,bg,scale=1)` | 内置 8x8 字体，无需外部字体 |
| `text(font,s,x,y,fg,bg)` / `write(font,s,x,y,fg,bg)` | 上游 bitmap / `font_to_py.py` 字体模块 |
| `blit_buffer(buf,x,y,w,h,src_x=0,src_y=0,src_stride=0)` | 写入 RGB565 大端像素数据 |
| `blit_framebuf(fb,x,y,transparent=-1)` | 显示 `framebuf.FrameBuffer` |
| `rotation(n)` | 0/1/2/3 旋转，自动交换宽高与偏移 |
| `set_brightness(0..255)` / `sleep()` / `wake()` / `deinit()` | 背光与电源 |
| `vscrdef(tfa,vsa,bfa)` / `vscsad(vssa)` | 硬件垂直滚动 |

颜色可用命名常量（`WHITE`、`RED`…），或 `color565(r,g,b)`、`color565((r,g,b))`、`color565(0xRRGGBB)`。

## 故障排查

| 现象 | 处理 |
|---|---|
| 报 `Display size not set` | 构造时没写尺寸就忘了调 `tft.config(panel=...)`；或 `st7789.py` 仍是 1.3.0 旧版 |
| `unexpected keyword argument 'panel'` | 板上的 `st7789.py` 是旧版，重新上传并确认 `VERSION` 为 1.4.0 |
| 完全不亮 / 开机崩溃 | 先确认 SPI 时钟 ≤ 26 MHz；再查 3.3V/GND、CS/DC/RST；试 `invert=False` |
| 颜色像照片底片 | `invert=False`；红蓝互换用 `color_order=st7789.RGB`（默认 `BGR`） |
| 字符左右镜像 | `mirror_x=True`；上下颠倒用 `mirror_y=True`；用 `tft.madctl` 查看当前值 |
| 字母方向对但整串顺序反（如 `nohtyPpM`） | `reverse_text=True`，只反转字符顺序、不镜像字形，可与 `mirror_x` 叠加 |
| 下半屏不刷新、保留旧颜色 | `panel` 必须与实际分辨率一致；240x320 用 `config(panel="240x320")` |
| 画面整体偏移几行/几列 | 旋转 0 下试 `xstart/ystart`（如 240x280 常用 `(0,20)`）；多方向用 `custom_rotations` |
| 文字不显示 | 不传字体时用 `draw_text()`，或把 `st7789.FONT8X8` 作为 `font` 传入 |
| SPI 报错 / 花屏 | 缩短杜邦线、降低 `baudrate`、`chunk_size` 改 1024、确认 MISO 未占用 |
| 内存不足 | 不要为整屏分配 FrameBuffer，用 `blit_buffer()` 按行刷新 |
| 旋转后坐标不对 | `rotation(1/3)` 后以 `tft.width` / `tft.height` 为准 |

## 测试

在电脑上（无需开发板）运行：

```bash
cd st7789_esp32
python -m unittest discover -s tests -v
```

测试用假 SPI/Pin 记录命令与像素，覆盖 CS 释放、裁剪、色序、画线、旋转偏移、内置字体、分块写入、PWM 背光、SPI 时钟钳制、镜像位、240x320 整屏刷新、文字顺序反转不改字形、圆填充参数、实例 `config()` 重配、延后初始化只上电一次、未给尺寸时报错等 **39 项**，全部通过。

> 这些是**离线逻辑测试**，尚未在真实屏幕上验证；首次上板请按文档接线并逐步调试。

## 许可

驱动主体继承 russhughes/st7789py_mpy 与 devbis/st7789py_mpy 的 MIT 许可；内置 8x8 字模为公共领域（Daniel Hepper / IBM VGA）。详见 `st7789.py` 文件头。
