# -*- coding: utf-8 -*-
"""功能测试：模拟点击保存/复制，验证输出文件可被解码。"""
import importlib.util
import os
import sys

from PIL import Image
from pyzbar.pyzbar import decode as zbar_decode

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
APP = os.path.join(ROOT, "ErWeiMaYuanGongJu.pyw")
OUT = os.path.join(os.environ.get("TEMP", HERE), "qr_functest")
os.makedirs(OUT, exist_ok=True)


def load_app_module():
    spec = importlib.util.spec_from_file_location("qr_app", APP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decode_file(path, text):
    img = Image.open(path)
    if img.mode == "RGBA":
        backdrop = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(backdrop, img)
    res = zbar_decode(img.convert("L"))
    got = res[0].data.decode("utf-8", "replace") if res else None
    return got == text, got, img.size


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

    # 屏蔽弹窗，记录调用
    dialogs = []
    mod.messagebox.showinfo = lambda *a, **k: dialogs.append(("info", a))
    mod.messagebox.showwarning = lambda *a, **k: dialogs.append(("warn", a))
    mod.messagebox.showerror = lambda *a, **k: dialogs.append(("error", a))

    text = "功能测试 https://example.com/测试"
    app.text_input.delete("1.0", "end")
    app.text_input.insert("1.0", text)
    app.refresh_preview()
    root.update()

    results = []

    def run_save(name, **overrides):
        for key, value in overrides.items():
            if key == "style":
                app.style_var.set(value)
            elif key == "transparent":
                app.transparent_var.set(value)
            elif key == "size":
                app.size_var.set(str(value))
        app.refresh_preview()
        root.update()
        path = os.path.join(OUT, name)
        mod.filedialog.asksaveasfilename = lambda **kwargs: path
        app.save_image()
        if not os.path.exists(path):
            return False, "未生成文件", None
        ok, got, size = decode_file(path, text)
        return ok, got, size

    cases = [
        ("默认样式 512.png", dict(size=512)),
        ("圆点样式 600.png", dict(style="圆点", size=600)),
        ("菱形 800.png", dict(style="菱形", size=800)),
        ("六边形 400.png", dict(style="六边形", size=400)),
        ("透明背景 512.png", dict(transparent=True, size=512, style="标准方块")),
    ]
    for filename, kwargs in cases:
        ok, got, size = run_save(filename, **kwargs)
        results.append((filename, ok, size, got))
        print(f"{filename:<22} {'OK' if ok else 'FAIL'}  尺寸={size}")

    # JPEG 保存
    app.transparent_var.set(False)
    app.style_var.set("标准方块")
    app.refresh_preview()
    root.update()
    jpg_path = os.path.join(OUT, "测试.jpg")
    mod.filedialog.asksaveasfilename = lambda **kwargs: jpg_path
    app.save_image()
    ok, got, size = decode_file(jpg_path, text)
    print(f"{'JPEG':<22} {'OK' if ok else 'FAIL'}  尺寸={size}")
    results.append(("JPEG", ok, size, got))

    # Logo
    logo = Image.new("RGB", (200, 200), (220, 38, 38))
    app.logo_image = logo
    app.logo_ratio_var.set(0.2)
    app.ec_box.set("Q · 较高（约 25%）")
    app.refresh_preview()
    root.update()
    logo_path = os.path.join(OUT, "logo.png")
    mod.filedialog.asksaveasfilename = lambda **kwargs: logo_path
    app.save_image()
    ok, got, size = decode_file(logo_path, text)
    print(f"{'带 Logo (Q 级)':<22} {'OK' if ok else 'FAIL'}  尺寸={size}")
    results.append(("带 Logo", ok, size, got))
    app.logo_image = None

    # 超长内容
    app.text_input.delete("1.0", "end")
    app.text_input.insert("1.0", "超" * 4000)
    app.refresh_preview()
    root.update()
    too_long_ok = app.preview_image is None and "容量" in app.preview_hint.cget("text")
    print(f"{'超长内容提示':<22} {'OK' if too_long_ok else 'FAIL'}  {app.preview_hint.cget('text')[:30]}")
    results.append(("超长内容", too_long_ok, None, None))

    # 空内容
    app.text_input.delete("1.0", "end")
    app.refresh_preview()
    root.update()
    empty_ok = app.preview_image is None
    print(f"{'空内容':<22} {'OK' if empty_ok else 'FAIL'}")
    results.append(("空内容", empty_ok, None, None))

    # 复制内容
    app.text_input.delete("1.0", "end")
    app.text_input.insert("1.0", "复制测试")
    app.copy_content()
    clip = root.clipboard_get()
    print(f"{'复制内容':<22} {'OK' if clip == '复制测试' else 'FAIL'}")
    results.append(("复制内容", clip == "复制测试", None, None))

    # 复制图片
    app.refresh_preview()
    root.update()
    try:
        app.copy_image()
        image_ok = not [d for d in dialogs if d[0] == "warn"]
    except Exception as exc:  # noqa: BLE001
        image_ok = False
        print("copy_image 异常:", exc)
    print(f"{'复制图片':<22} {'OK' if image_ok else 'FAIL'}")
    results.append(("复制图片", image_ok, None, None))

    # 剪贴板里的图片应该能被读回来
    try:
        grabbed = mod.ImageGrab.grabclipboard()
    except Exception:  # noqa: BLE001
        grabbed = None
    if isinstance(grabbed, Image.Image):
        found = mod._decode_image(grabbed.convert("RGB"))
        got = found[0][1].decode("utf-8", "replace") if found else None
        print(f"{'剪贴板图片还原':<22} {'OK' if got == '复制测试' else 'FAIL'}  {str(got)[:20]}")
        results.append(("剪贴板还原", got == "复制测试", None, None))

    errors = [d for d in dialogs if d[0] == "error"]
    if errors:
        print("出现错误弹窗:", errors)

    root.destroy()

    failed = [r for r in results if not r[1]]
    print("\n结果:", f"{len(results)-len(failed)}/{len(results)} 通过")
    for name, ok, size, got in failed:
        print("  失败:", name, got)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
