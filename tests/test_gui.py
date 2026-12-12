# -*- coding: utf-8 -*-
"""界面冒烟测试：真实创建窗口，生成二维码并截图，便于人工检查布局。"""
import importlib.util
import os
import sys

from PIL import ImageGrab

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
APP = os.path.join(ROOT, "ErWeiMaYuanGongJu.pyw")
OUT = os.path.join(os.environ.get("TEMP", HERE), "qr_guitest")
os.makedirs(OUT, exist_ok=True)


def load_app_module():
    spec = importlib.util.spec_from_file_location("qr_app", APP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def capture(root, name):
    root.attributes("-topmost", True)
    root.lift()
    root.update_idletasks()
    root.update()
    x, y = root.winfo_rootx(), root.winfo_rooty()
    w, h = root.winfo_width(), root.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
    path = os.path.join(OUT, name)
    img.save(path)
    root.attributes("-topmost", False)
    print("saved", path, img.size)
    return img


def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass

    mod = load_app_module()
    root = mod.tk.Tk()
    app = mod.QRCodeStudio(root)
    root.update()
    app.refresh_preview()
    root.update()

    print("preview image:", app.preview_image.size if app.preview_image else None)
    print("info:", app.info_var.get())
    print("counter:", app.counter_var.get())

    if app.preview_image:
        app.preview_image.save(os.path.join(OUT, "gui_preview.png"))
    capture(root, "gui_main.png")

    # 切换样式：圆点 + 圆形定位点 + 渐变
    app.style_var.set("圆点")
    app.eye_var.set("圆形")
    app.gradient_var.set("线性渐变")
    app._on_gradient_change()
    app.fg_var.set("#0F766E")
    app.fg2_var.set("#F59E0B")
    app.refresh_preview()
    root.update()
    if app.preview_image:
        app.preview_image.save(os.path.join(OUT, "gui_dot.png"))
        print("dot style size:", app.preview_image.size)
    capture(root, "gui_main2.png")

    # 识别标签页
    app.notebook.select(app.read_tab)
    root.update()
    app.reader_image = mod.Image.open(os.path.join(OUT, "gui_dot.png")).convert("RGB")
    app._draw_reader_preview()
    app._decode_reader_image(app.reader_image)
    root.update()
    print("reader result:", app.result_text.get("1.0", "end").strip()[:120])
    capture(root, "gui_read.png")

    root.destroy()
    print("GUI smoke test OK")


if __name__ == "__main__":
    sys.exit(main())
