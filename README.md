<div align="center">

<img src="docs/screenshot-style.png" width="760" alt="美观二维码工具箱界面">

# 美观二维码工具箱

**离线生成与识别二维码的 Windows 桌面小工具**

10 种模块形状 · 4 种定位点样式 · 渐变 / Logo / 透明背景 · 精确像素输出

[![license](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![platform](https://img.shields.io/badge/platform-Windows-0078D6.svg)](#环境要求)

</div>

---

## 这是什么

一个双击就能用的小工具：把文字变成**好看的**二维码，也能把图片里的二维码**读出来**。

它解决两个常见的别扭事：

- 在线生成器要么加水印、要么样式死板，还离不开网络；
- 桌面识别工具经常读不出圆点、菱形这类"美化过"的二维码。

所以这里两头都做了：**二维码编码核心是自己实现的**（不依赖 `qrcode`、`segno`，只用标准库），
渲染按形状逐模块绘制；生成时还会拿本地解码器自检，万一某种掩码生成的符号扫不出来，
自动换下一个掩码重画。

## 界面预览

| 生成：标准方块 | 生成：圆点 + 径向渐变 |
| --- | --- |
| ![生成界面](docs/screenshot-main.png) | ![样式界面](docs/screenshot-style.png) |

十种模块形状一览：

![样式总览](docs/styles-overview.png)

## 功能

### 生成

| 分类 | 可选 |
| --- | --- |
| 模块形状 | 标准方块、圆角方块、圆点、菱形、六边形、星形、十字、竖条、横条、叶形 |
| 定位点样式 | 方形、圆角、圆形、花瓣（三个角同步） |
| 颜色 | 前景 / 背景 / 渐变色 2，支持线性渐变与径向渐变 |
| 特殊 | 透明背景、中心 Logo（10%–30%，自动加圆角白衬底） |
| 内容模板 | 纯文本、网址、电话、短信、邮件、WiFi、名片（vCard）、地理位置 |
| 输出 | 64–4096 像素，**尺寸精确到像素**，支持 PNG / JPG / WEBP、复制图片到剪贴板 |

其它参数：纠错级别 L/M/Q/H、填充比例 0.55–1.0、静区边距 0–8 格、自动提升纠错、写入 UTF-8 标记（ECI 26）。

### 识别

- **读取图片文件**：png / jpg / bmp / webp / gif / tif，自动修正 EXIF 方向
- **屏幕框选识别**：全屏截图后拖框选择，Esc 取消
- **读取剪贴板图片**：截图后直接粘贴
- 多重预处理（灰度、放大、Otsu 二值化、自适应二值化 + 形态学膨胀），圆点二维码也能读

## 快速开始

环境要求：**Windows** + **Python 3.10 及以上**（双击 `.pyw` 依赖 Python 的文件关联）。

```bat
git clone https://github.com/Yh3Gt6Cg5Da2/beautiful-qrcode-toolbox.git
cd beautiful-qrcode-toolbox
pip install -r requirements.txt
```

然后双击 `ErWeiMaYuanGongJu.pyw`（或运行 `pythonw ErWeiMaYuanGongJu.pyw`）。

依赖说明：

| 库 | 用途 | 是否必需 |
| --- | --- | --- |
| Pillow | 图片渲染、界面预览 | 必需 |
| pyzbar | 二维码识别（自带 zbar 动态库） | 识别功能必需 |
| opencv-python | 预处理增强识别 | 可选，装了更准 |

> 二维码的编码与渲染**不需要任何第三方库**。即使上面的库都没装，`qrcodelib/qr_core.py` 依然能生成二维码。

## 项目结构

根目录只放可执行入口，其余代码按职责分目录：

```
beautiful-qrcode-toolbox/
├── ErWeiMaYuanGongJu.pyw     ← 唯一入口，双击运行
├── qrcodelib/                 ← 库代码
│   ├── __init__.py
│   ├── qr_core.py             ← 编码核心
│   ├── qr_render.py           ← 渲染
│   └── qr_parse.py            ← 反向解析（自检用）
├── tests/                     ← 自检脚本
│   ├── test_core.py
│   ├── test_styles.py
│   ├── test_gui.py
│   └── test_func.py
├── docs/                      ← 截图、说明
├── requirements.txt
├── LICENSE
└── .github/workflows/tests.yml
```

| 路径 | 作用 |
| --- | --- |
| `ErWeiMaYuanGongJu.pyw` | 主程序：界面、生成流程、识别流程 |
| `qrcodelib/qr_core.py` | 编码核心：版本 1–40、L/M/Q/H 纠错、Reed-Solomon、掩码择优、ECI |
| `qrcodelib/qr_render.py` | 把模块矩阵渲染成形状 / 配色 / 渐变 / Logo 图片 |
| `qrcodelib/qr_parse.py` | 反向解析器（矩阵 → 文本），用于逐字节校验 |
| `tests/test_core.py` | 核心自检：容量表、几何、160 种版本×纠错组合 |
| `tests/test_styles.py` | 样式自检：每种形状是否仍能被解码器读出 |
| `tests/test_gui.py` | 界面冒烟测试（真实开窗并截图） |
| `tests/test_func.py` | 功能测试：保存 PNG/JPG、透明背景、Logo、剪贴板 |
| `docs/` | 截图与样式总览 |

## 技术说明

**编码。** 严格按 ISO/IEC 18004 实现：数字 / 字母数字 / 字节三种分段模式、
按内容长度自动选版本、Reed-Solomon 纠错分块与交织、8 种掩码按惩罚分数择优、
格式信息与版本信息的 BCH 校验位。

**中文不乱码。** 含非 ASCII 字符时默认写入 **ECI 26** 显式声明 UTF-8。
实测未标注 UTF-8 的中英混排二维码，会被部分解码器猜成别的字符集而显示乱码，标注后恢复正常。

**扫得出的保证。** 部分合法符号受解码器（zbar）定位算法限制读不出来，
所以生成时会先用本地解码器试读，读不出就按惩罚分数换下一个掩码。

**渲染。** 2–4 倍超采样后降采样，边缘平滑；模块始终对齐到整数像素，
不足目标尺寸的部分并入静区补齐，因此**输出尺寸精确且不模糊**。

## 自检

```bat
python tests/test_core.py
python tests/test_styles.py
```

`test_core.py` 会核对你这份代码的容量表是否与官方码字表一致，并逐字节还原
40 个版本 × 4 个纠错级别共 160 种组合；`test_styles.py` 会把每种形状渲染出来再解码回去。
没装 pyzbar 时，涉及解码器的部分会跳过并提示。

## 制作信息

| 角色 | 名字 |
| --- | --- |
| 作者 | **DeepSeek大肥鱼Flash** |
| 平台 | **DeepSeekHarness** |
| 背锅的人类 | **XTY** |

> 代码由 DeepSeek Harness 上的智能体编写与验证，人类负责提需求、拍板和背锅。

## 已知限制

- 透明背景的二维码需要放在浅色底上才认得出。
- 静区小于 2 格、填充比例低于 0.7、前景背景对比太弱时，容易扫不出。
- 识别依赖 zbar 的字符集推断：别人生成的、未标注 UTF-8 的中英混排二维码有概率显示乱码。
- 只面向 Windows 桌面（界面用了 Windows 字体与剪贴板 DIB 格式）。

## 许可证

[MIT](LICENSE) © 2026 XTY
