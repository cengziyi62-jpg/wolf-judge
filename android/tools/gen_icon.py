import os, struct, zlib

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

def in_rrect(x, y, x0, y0, x1, y1, r):
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    dx, dy = x - cx, y - cy
    if (x < x0 + r or x > x1 - r) and (y < y0 + r or y > y1 - r):
        return dx * dx + dy * dy <= r * r
    return True

def ink(x, y, border=True):
    if border:
        outer = in_rrect(x, y, 0.055, 0.055, 0.945, 0.945, 0.135)
        inner = in_rrect(x, y, 0.105, 0.105, 0.895, 0.895, 0.10)
        if outer and not inner:
            return True
    if in_poly(x, y, HEAD):
        for e in EYES:
            if in_poly(x, y, e):
                return False
        if in_poly(x, y, NOSE):
            return False
        return True
    return False

def render(size, border=True, ss=4):
    rows = []
    step = 1.0 / (size * ss)
    for py in range(size):
        row = bytearray()
        row.append(0)
        for px in range(size):
            hit = 0
            for sy in range(ss):
                for sx in range(ss):
                    x = (px * ss + sx + 0.5) * step
                    y = (py * ss + sy + 0.5) * step
                    if ink(x, y, border):
                        hit += 1
            a = hit / float(ss * ss)
            v = int(round(255 * (1.0 - a)))
            row += bytes((v, v, v))
        rows.append(bytes(row))
    raw = b''.join(rows)
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    ihdr = struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))

base = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'res')
targets = [('mipmap-mdpi', 48), ('mipmap-hdpi', 72), ('mipmap-xhdpi', 96),
           ('mipmap-xxhdpi', 144), ('mipmap-xxxhdpi', 192)]
for folder, px in targets:
    d = os.path.join(base, folder)
    os.makedirs(d, exist_ok=True)
    data = render(px)
    for nm in ('ic_launcher.png', 'ic_launcher_round.png'):
        with open(os.path.join(d, nm), 'wb') as f:
            f.write(data)
    print('wrote', folder, px)
