#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 icons/source-icon.jpg 生成三端图标（Android / iOS / PWA）。

用法：python tools/make_icons.py
产物：
  icons/icon-192.png, icons/icon-512.png, icons/apple-touch-icon.png
  android/res/mipmap-*/ic_launcher.png, ic_launcher_round.png
  android/res/drawable-xxxhdpi/ic_fg.png     （自适应图标前景，108dp 画布）
  ios/WolfJudge/Assets.xcassets/AppIcon.appiconset/*.png
"""
import json
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..'))
SRC = os.path.join(ROOT, 'icons', 'source-icon.jpg')


def fit(im, size):
    return im.resize((size, size), Image.LANCZOS)


def rounded_mask(size, radius, ss=4):
    m = Image.new('L', (size * ss, size * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle(
        (0, 0, size * ss - 1, size * ss - 1), radius=radius * ss, fill=255)
    return m.resize((size, size), Image.LANCZOS)


def circle_mask(size, ss=4):
    m = Image.new('L', (size * ss, size * ss), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size * ss - 1, size * ss - 1), fill=255)
    return m.resize((size, size), Image.LANCZOS)


def square(im, size, radius=0):
    """方形图标。iOS 不允许 alpha，所以这里统一出 RGB。"""
    out = fit(im, size)
    if not radius:
        return out
    bg = Image.new('RGB', (size, size), im.getpixel((2, 2)))
    bg.paste(out, (0, 0), rounded_mask(size, radius))
    return bg


def rounded_rgba(im, size, radius):
    out = fit(im, size).convert('RGBA')
    res = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    res.paste(out, (0, 0), rounded_mask(size, radius))
    return res


def circle_rgba(im, size):
    out = fit(im, size).convert('RGBA')
    res = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    res.paste(out, (0, 0), circle_mask(size))
    return res


def main():
    im = Image.open(SRC).convert('RGB')

    # ---- PWA / 网页 ----
    for s in (192, 512):
        square(im, s).save(os.path.join(ROOT, 'icons', 'icon-%d.png' % s),
                           'PNG', optimize=True)
    square(im, 180).save(os.path.join(ROOT, 'icons', 'apple-touch-icon.png'),
                         'PNG', optimize=True)

    # ---- Android 传统图标（mipmap） ----
    dens = {'mdpi': 48, 'hdpi': 72, 'xhdpi': 96, 'xxhdpi': 144, 'xxxhdpi': 192}
    for d, s in dens.items():
        p = os.path.join(ROOT, 'android', 'res', 'mipmap-' + d)
        os.makedirs(p, exist_ok=True)
        square(im, s, radius=int(round(s * 0.22))).save(
            os.path.join(p, 'ic_launcher.png'), 'PNG', optimize=True)
        circle_rgba(im, s).save(
            os.path.join(p, 'ic_launcher_round.png'), 'PNG', optimize=True)

    # ---- Android 自适应图标前景：108dp 画布（xxxhdpi = 432px），内容占 66% 居中 ----
    canvas = 432
    inner = int(round(canvas * 0.66))
    logo = rounded_rgba(im, inner, int(round(inner * 0.2)))
    fg = Image.new('RGBA', (canvas, canvas), (0, 0, 0, 0))
    fg.paste(logo, ((canvas - inner) // 2, (canvas - inner) // 2), logo)
    dpath = os.path.join(ROOT, 'android', 'res', 'drawable-xxxhdpi')
    os.makedirs(dpath, exist_ok=True)
    fg.save(os.path.join(dpath, 'ic_fg.png'), 'PNG', optimize=True)

    # ---- iOS AppIcon：按 Contents.json 里的尺寸逐张出 ----
    base = os.path.join(ROOT, 'ios', 'WolfJudge', 'Assets.xcassets', 'AppIcon.appiconset')
    with open(os.path.join(base, 'Contents.json'), 'r', encoding='utf-8') as f:
        data = json.load(f)
    made = 0
    for it in data.get('images', []):
        fn = it.get('filename')
        if not fn:
            continue
        scale = float(str(it.get('scale', '1x')).rstrip('x'))
        px = int(round(float(it['size'].split('x')[0]) * scale))
        square(im, px).save(os.path.join(base, fn), 'PNG', optimize=True)
        made += 1

    print('iOS 图标 %d 张；Android/PWA 图标已更新' % made)


if __name__ == '__main__':
    main()
