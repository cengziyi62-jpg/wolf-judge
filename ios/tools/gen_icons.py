# -*- coding: utf-8 -*-
"""生成 iOS / PWA 图标（纯 Python 光栅化，无第三方依赖）。

用法：python ios/tools/gen_icons.py
产物：
  ios/WolfJudge/Assets.xcassets/AppIcon.appiconset/*.png  + Contents.json
  icons/icon-192.png, icons/icon-512.png, icons/apple-touch-icon.png
"""
import os, struct, zlib, json

HERE = os.path.dirname(os.path.abspath(__file__))
IOS_APP = os.path.normpath(os.path.join(HERE, '..'))
ROOT = os.path.normpath(os.path.join(IOS_APP, '..'))

# 狼头轮廓（与 Android 图标同一套控制点，去掉外框，交给系统自己切圆角）
HEAD = [(0.24,0.24),(0.44,0.42),(0.50,0.38),(0.56,0.42),(0.76,0.24),
        (0.72,0.54),(0.62,0.74),(0.50,0.80),(0.38,0.74),(0.28,0.54)]
EYES = [[(0.385,0.515),(0.475,0.515),(0.43,0.60)],
        [(0.525,0.515),(0.615,0.515),(0.57,0.60)]]
NOSE = [(0.465,0.665),(0.535,0.665),(0.50,0.715)]


def in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def ink(x, y):
    # 视觉放大约 1.22 倍，让图标在手机桌面上更饱满（iOS 会自己切圆角）
    s = 1.22
    x = (x - 0.5) / s + 0.5
    y = (y - 0.5) / s + 0.5
    if in_poly(x, y, HEAD):
        for e in EYES:
            if in_poly(x, y, e):
                return False
        if in_poly(x, y, NOSE):
            return False
        return True
    return False


def render_master(size, ss=2):
    """返回 size*size 的灰度字节（每像素 1 字节，0=白 255=黑反相后的墨量）。"""
    step = 1.0 / (size * ss)
    out = bytearray(size * size)
    inv = 1.0 / float(ss * ss)
    idx = 0
    for py in range(size):
        y0 = py * ss * step
        for px in range(size):
            hit = 0
            x0 = px * ss * step
            for sy in range(ss):
                y = y0 + (sy + 0.5) * step
                for sx in range(ss):
                    if ink(x0 + (sx + 0.5) * step, y):
                        hit += 1
            out[idx] = int(round(255 * hit * inv))
            idx += 1
    return out


def resize(master, msize, size):
    """面积平均降采样。"""
    if size == msize:
        return master
    out = bytearray(size * size)
    scale = msize / float(size)
    norm = 1.0 / (scale * scale)
    for ty in range(size):
        sy0 = ty * scale
        sy1 = sy0 + scale
        ya = int(sy0)
        yb = min(msize - 1, int(sy1 - 1e-9))
        wy = [0.0] * (yb - ya + 1)
        for y in range(ya, yb + 1):
            wy[y - ya] = min(y + 1.0, sy1) - max(float(y), sy0)
        for tx in range(size):
            sx0 = tx * scale
            sx1 = sx0 + scale
            xa = int(sx0)
            xb = min(msize - 1, int(sx1 - 1e-9))
            acc = 0.0
            for x in range(xa, xb + 1):
                wx = min(x + 1.0, sx1) - max(float(x), sx0)
                if wx <= 0:
                    continue
                col = 0.0
                base = x
                for y in range(ya, yb + 1):
                    w = wy[y - ya]
                    if w > 0:
                        col += master[y * msize + base] * w
                acc += col * wx
            out[ty * size + tx] = max(0, min(255, int(round(acc * norm))))
    return out


def to_png(gray, size):
    rows = []
    for py in range(size):
        row = bytearray([0])
        line = gray[py * size:(py + 1) * size]
        for v in line:
            c = 255 - v
            row += bytes((c, c, c))
        rows.append(bytes(row))
    raw = b''.join(rows)

    def chunk(tag, data):
        return (struct.pack('>I', len(data)) + tag + data
                + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))

    ihdr = struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


MASTER = 1024

IOS_SLOTS = [
    ('iphone', '20x20', '2x', 40), ('iphone', '20x20', '3x', 60),
    ('iphone', '29x29', '2x', 58), ('iphone', '29x29', '3x', 87),
    ('iphone', '40x40', '2x', 80), ('iphone', '40x40', '3x', 120),
    ('iphone', '60x60', '2x', 120), ('iphone', '60x60', '3x', 180),
    ('ipad', '20x20', '1x', 20), ('ipad', '20x20', '2x', 40),
    ('ipad', '29x29', '1x', 29), ('ipad', '29x29', '2x', 58),
    ('ipad', '40x40', '1x', 40), ('ipad', '40x40', '2x', 80),
    ('ipad', '76x76', '1x', 76), ('ipad', '76x76', '2x', 152),
    ('ipad', '83.5x83.5', '2x', 167),
    ('ios-marketing', '1024x1024', '1x', 1024),
]


def main():
    print('rendering master %dx%d ...' % (MASTER, MASTER))
    master = render_master(MASTER)
    cache = {}

    def png(px):
        if px not in cache:
            cache[px] = to_png(resize(master, MASTER, px), px)
        return cache[px]

    # ---- iOS ----
    aset = os.path.join(IOS_APP, 'WolfJudge', 'Assets.xcassets', 'AppIcon.appiconset')
    os.makedirs(aset, exist_ok=True)
    images = []
    for idiom, size, scale, px in IOS_SLOTS:
        name = 'icon-%d.png' % px
        with open(os.path.join(aset, name), 'wb') as f:
            f.write(png(px))
        images.append({'size': size, 'idiom': idiom, 'filename': name, 'scale': scale})
    contents = {'images': images,
                'info': {'author': 'xcode', 'version': 1}}
    with open(os.path.join(aset, 'Contents.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(contents, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print('wrote %d app icons -> %s' % (len(images), aset))

    # ---- PWA ----
    pwa = os.path.join(ROOT, 'icons')
    os.makedirs(pwa, exist_ok=True)
    for name, px in (('icon-192.png', 192), ('icon-512.png', 512), ('apple-touch-icon.png', 180)):
        with open(os.path.join(pwa, name), 'wb') as f:
            f.write(png(px))
        print('wrote icons/%s (%dx%d)' % (name, px, px))

    # 同时给 iOS 工程一份 1024 预览图，方便替换
    with open(os.path.join(IOS_APP, 'icon-preview-1024.png'), 'wb') as f:
        f.write(png(1024))


if __name__ == '__main__':
    main()
