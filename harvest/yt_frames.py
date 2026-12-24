import gzip, io, json, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'catalog', 'arcade.json.gz')
OUT = os.path.join(ROOT, 'catalog', 'yt_frames.json.gz')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
LAYOUTS = {'full': (0, 0, 1, 1), 'letter': (0, .125, 1, .875), 'window': (.125, .125, .875, .875), 'pillar': (.125, 0, .875, 1)}


def get(url):
    for a in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=20) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(2 + a * 3)
        except Exception:
            time.sleep(2 + a * 3)
    return None


def box(b):
    im = Image.open(io.BytesIO(b)).convert('L')
    w, h = im.size
    px = im.load()
    rmax = [max(px[x, y] for x in range(w)) for y in range(h)]
    cmax = [max(px[x, y] for y in range(h)) for x in range(w)]
    lit = sum(1 for y in range(h) for x in range(0, w, 2) if px[x, y] > 40)
    if lit < w * h * .03: return None
    def span(v, n):
        a = 0
        while a < n and v[a] < 34: a += 1
        z = n - 1
        while z > a and v[z] < 34: z -= 1
        return a / n, (z + 1) / n
    x0, x1 = span(cmax, w)
    y0, y1 = span(rmax, h)
    return (x0, y0, x1, y1)


def classify(boxes):
    boxes = [b for b in boxes if b]
    if len(boxes) < 2: return None
    u = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    best, bd = None, 9
    for k, L in LAYOUTS.items():
        d = max(abs(u[i] - L[i]) for i in range(4))
        if d < bd: best, bd = k, d
    return best if bd <= .045 else None


def one(vid):
    bs = []
    for n in (1, 2, 3):
        b = get('https://i.ytimg.com/vi/%s/%d.jpg' % (vid, n))
        if b:
            try: bs.append(box(b))
            except Exception: pass
    return vid, classify(bs) or ''


def main():
    with gzip.open(SRC, 'rt') as f: o = json.load(f)
    ids = []
    for g in o.get('games', []):
        for c in g[5]: ids.append(c[0])
    ids += [c[0] for c in o.get('comps', [])] + [c[0] for c in o.get('sp', [])]
    have = {}
    if os.path.exists(OUT):
        with gzip.open(OUT, 'rt') as f: have = json.load(f)
    todo = sorted(set(i for i in ids if i not in have))
    print('ids', len(set(ids)), 'todo', len(todo), flush=True)
    t0 = time.time()
    with ThreadPoolExecutor(16) as ex:
        for k, (vid, lay) in enumerate(ex.map(one, todo)):
            have[vid] = lay
            if k % 500 == 0: print(k, round(time.time() - t0), flush=True)
    c = {}
    for v in have.values(): c[v or 'unknown'] = c.get(v or 'unknown', 0) + 1
    print('layouts', c)
    with gzip.open(OUT, 'wt') as f: json.dump(have, f, separators=(',', ':'))


if __name__ == '__main__':
    main()
