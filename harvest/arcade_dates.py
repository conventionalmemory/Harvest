import gzip, json, os, re, sys, time, urllib.request, urllib.parse, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'ConventionalMemoryHarvest/1.0 (https://conventionalmemory.io; conventionalmemory@users.noreply.github.com)'
MONTHS = {m: i + 1 for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'])}
MONTHS.update({m[:3]: v for m, v in list(MONTHS.items())})
MONTHS['sept'] = 9
NA = {'na', 'us', 'usa', 'north america', 'nam', 'ww', 'int', 'worldwide', 'world'}
PLAT = [(r'super nes|snes|super nintendo|super famicom', 'SUPER NES'), (r'\bnes\b|nintendo entertainment system|famicom', 'NES'), (r'nintendo 64|\bn64\b', 'NINTENDO 64'),
        (r'gamecube', 'GAMECUBE'), (r'game boy advance|\bgba\b', 'GAME BOY ADVANCE'), (r'game boy color|\bgbc\b', 'GAME BOY COLOR'), (r'game boy', 'GAME BOY'),
        (r'playstation 2|\bps2\b', 'PLAYSTATION 2'), (r'playstation|\bps1\b|\bpsx\b', 'PLAYSTATION'), (r'xbox', 'XBOX'), (r'dreamcast', 'DREAMCAST'), (r'saturn', 'SATURN'),
        (r'sega cd|mega-?cd', 'SEGA CD'), (r'32x', 'SEGA 32X'), (r'genesis|mega drive', 'GENESIS'), (r'master system', 'MASTER SYSTEM'), (r'game gear', 'GAME GEAR'),
        (r'turbografx|pc engine', 'TURBOGRAFX-16'), (r'neo ?geo', 'NEO GEO'), (r'arcade', 'ARCADE'), (r'atari 2600|\b2600\b', 'ATARI 2600'), (r'atari 5200', 'ATARI 5200'),
        (r'atari 7800', 'ATARI 7800'), (r'lynx', 'ATARI LYNX'), (r'jaguar', 'ATARI JAGUAR'), (r'atari st', 'ATARI ST'), (r'atari 8-bit|atari 400|atari 800', 'ATARI 800'),
        (r'colecovision', 'COLECOVISION'), (r'intellivision', 'INTELLIVISION'), (r'commodore 64|\bc64\b', 'COMMODORE 64'), (r'amiga', 'AMIGA'), (r'apple ii', 'APPLE II'),
        (r'ms-dos|\bdos\b|windows|\bpc\b|microsoft', 'PC'), (r'mac', 'MAC'), (r'3do', '3DO'), (r'zx spectrum', 'ZX SPECTRUM'), (r'msx', 'MSX'), (r'nintendo ds', 'NINTENDO DS')]


def http(url, tries=4):
    for a in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=40) as r:
                return json.loads(r.read())
        except Exception:
            time.sleep(3 + a * 6)
    return None


def plat_of(s):
    s = re.sub(r"[\[\]']", '', s or '').lower()
    for rx, p in PLAT:
        if re.search(rx, s): return p
    return ''


def field(wt, names=('released', 'release', 'release date', 'releasedate')):
    m = re.search(r'\{\{\s*infobox video game', wt, re.I)
    if not m: return ''
    i = m.end()
    for nm in names:
        f = re.compile(r'\n\s*\|\s*' + re.escape(nm) + r'\s*=', re.I).search(wt, i)
        if not f: continue
        j, d = f.end(), 0
        k = j
        while k < len(wt):
            if wt.startswith('{{', k): d += 1; k += 2; continue
            if wt.startswith('}}', k):
                if d == 0: break
                d -= 1; k += 2; continue
            if wt.startswith('[[', k): d += 1; k += 2; continue
            if wt.startswith(']]', k): d = max(0, d - 1); k += 2; continue
            if d == 0 and wt.startswith('\n|', k): break
            if d == 0 and re.match(r'\n\s*\|', wt[k:k + 4]): break
            k += 1
        return wt[j:k]
    return ''


def ddate(s):
    s = s or ''
    m = re.search(r'\{\{\s*(?:start date|start date and age|release date|video game release date)\s*\|\s*(?:df=\w+\|\s*|mf=\w+\|\s*)?(\d{4})\s*\|\s*(\d{1,2})\s*\|\s*(\d{1,2})', s, re.I)
    if m: return '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
    m = re.search(r'\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b', s)
    if m and m.group(1).lower() in MONTHS: return '%s-%02d-%02d' % (m.group(3), MONTHS[m.group(1).lower()], int(m.group(2)))
    m = re.search(r'\b(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b', s)
    if m and m.group(2).lower() in MONTHS: return '%s-%02d-%02d' % (m.group(3), MONTHS[m.group(2).lower()], int(m.group(1)))
    m = re.search(r'\b(\d{4})-(\d\d)-(\d\d)\b', s)
    if m: return m.group(0)
    return ''


def split_args(s):
    out, d, cur = [], 0, ''
    i = 0
    while i < len(s):
        if s.startswith('{{', i) or s.startswith('[[', i): d += 1; cur += s[i:i + 2]; i += 2; continue
        if s.startswith('}}', i) or s.startswith(']]', i): d -= 1; cur += s[i:i + 2]; i += 2; continue
        if s[i] == '|' and d == 0: out.append(cur); cur = ''; i += 1; continue
        cur += s[i]; i += 1
    out.append(cur)
    return out


def pairs(sec):
    res = []
    for m in re.finditer(r'\{\{\s*(?:video game release|vgrelease|vgr|vg release)\s*\|', sec, re.I):
        k, d = m.end(), 1
        while k < len(sec) and d > 0:
            if sec.startswith('{{', k): d += 1; k += 2; continue
            if sec.startswith('}}', k): d -= 1; k += 2; continue
            k += 1
        args = [a.strip() for a in split_args(sec[m.end():k - 2])]
        args = [a for a in args if not re.match(r'^\w+\s*=', a)]
        for i in range(0, len(args) - 1, 2):
            dt = ddate(args[i + 1])
            if dt: res.append((args[i].strip().lower(), dt))
    if res: return res
    for ln in re.split(r'<br\s*/?>|\n', sec):
        m = re.match(r"^\W*([A-Za-z ]{2,14}?)\s*:\s*(.+)$", ln.strip())
        dt = ddate(ln)
        if not dt: continue
        res.append(((m.group(1).strip().lower() if m else ''), dt))
    return res


def best_date(rel, plat, year, prec, month):
    if not rel: return None
    secs = []
    parts = re.split(r"('''[^']{2,60}'''|\n\s*;\s*[^\n]+)", rel)
    cur = ''
    for p in parts:
        if re.match(r"^('''[^']{2,60}'''|\n\s*;)", p): cur = plat_of(p); continue
        if p.strip(): secs.append((cur, p))
    if not secs: return None
    pick = [s for s in secs if s[0] and s[0] == plat] or [s for s in secs if not s[0]] or secs[:1]
    cands = []
    for _, sec in pick:
        for rg, dt in pairs(sec):
            cls = 0 if rg in NA else 1 if rg == '' else 2
            cands.append((cls, dt))
    if not cands: return None
    cls = min(c for c, _ in cands)
    ds = sorted(d for c, d in cands if c == cls)
    for d in ds:
        y, m = int(d[:4]), int(d[5:7])
        if not (1 <= m <= 12) or not (1 <= int(d[8:10]) <= 31): continue
        if prec >= 10 and (y != year or m != month): continue
        if prec == 9 and not (y == year or (cls == 0 and year < y <= year + 3)): continue
        if cls == 2 and y != year: continue
        return d
    return None


def enrich(games, log=print):
    need = [g for g in games if len(g) > 6 and g[6] and int(g[2] or 9) < 11]
    qs = [g[6] for g in need]
    title = {}
    for i in range(0, len(qs), 50):
        d = http('https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=sitelinks&sitefilter=enwiki&ids=' + '|'.join(qs[i:i + 50]))
        for q, e in ((d or {}).get('entities') or {}).items():
            t = (((e.get('sitelinks') or {}).get('enwiki')) or {}).get('title')
            if t: title[q] = t
        time.sleep(0.5)
    wt = {}
    tl = list(set(title.values()))
    for i in range(0, len(tl), 40):
        d = http('https://en.wikipedia.org/w/api.php?action=query&prop=revisions&rvprop=content&rvslots=main&format=json&formatversion=2&redirects=1&titles=' + urllib.parse.quote('|'.join(tl[i:i + 40])))
        q = (d or {}).get('query') or {}
        rd = {r['from']: r['to'] for r in q.get('redirects', [])}
        nm = {n['from']: n['to'] for n in q.get('normalized', [])}
        got = {}
        for p in q.get('pages', []):
            rv = p.get('revisions') or []
            if rv: got[p['title']] = rv[0].get('slots', {}).get('main', {}).get('content', '')
        for t in tl[i:i + 40]:
            t2 = nm.get(t, t); t2 = rd.get(t2, t2)
            if t2 in got: wt[t] = got[t2]
        time.sleep(0.5)
    n = moved = 0
    for g in need:
        t = title.get(g[6])
        if not t or t not in wt: continue
        rel = field(wt[t])
        plat = g[3][0] if g[3] else ''
        y, mth = int(g[1][:4]), int(g[1][5:7])
        d = best_date(rel, plat, y, int(g[2] or 9), mth)
        if not d: continue
        if int(d[:4]) != y: moved += 1
        g[1], g[2] = d, 11
        n += 1
    log('dates: need %d, wiki titles %d, pages %d, exact dates found %d, moved year %d' % (len(need), len(title), len(wt), n, moved))
    return n


def main():
    p = os.path.join(ROOT, 'catalog', 'arcade.json.gz')
    with gzip.open(p, 'rt') as f: o = json.load(f)
    n = enrich(o['games'])
    o['games'].sort(key=lambda x: x[1])
    o.setdefault('stat', {})['dates_exact_added'] = n
    with gzip.open(p, 'wt') as f: json.dump(o, f, separators=(',', ':'))


if __name__ == '__main__':
    main()
