# Build an SFX library from Mixkit (Mixkit Sound Effects Free License: free for commercial use, no attribution needed).
# usage: python -I fetch_mixkit_sfx.py <out_dir>
import html, json, os, re, sys, time, urllib.request

OUT = sys.argv[1]
UA = {'User-Agent': 'Mozilla/5.0'}
CATS = ('whoosh transition swipe impact hit boom cinematic explosion punch click interface notification pop glitch '
        'high-tech sci-fi laser keyboard camera paper page ding chimes bell magic coin money correct error beep '
        'countdown rewind drop applause crowd cheer footsteps ambience nature rain forest city office cartoon funny '
        'heartbeat electricity game arcade win lose bubbles water wind fire horror scary tension drum riser').split()
CARD = re.compile(r'sfx/(\d+)/\d+-preview\.mp3".*?item-grid-card__title">\s*([^<]+?)\s*</h2>', re.S)

def get(url, binary=False):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                data = r.read(20 * 1024 * 1024)
                return data if binary else data.decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(5 * (attempt + 1))
        except Exception:
            time.sleep(5 * (attempt + 1))
    return None

credits, seen = [], set()
for cat in CATS:
    d = os.path.join(OUT, cat); n = 0
    for page in (1, 2):
        page_html = get(f'https://mixkit.co/free-sound-effects/{cat}/' + (f'?page={page}' if page > 1 else ''))
        if not page_html: break
        cards = CARD.findall(page_html)
        new = [(i, t) for i, t in cards if i not in seen]
        if not new: break
        os.makedirs(d, exist_ok=True)
        for sid, title in new:
            title = html.unescape(title)
            name = re.sub(r'[^a-z0-9]+', '_', title.lower()).strip('_')[:48] or 'sound'
            fn = f'{name}_{sid}.mp3'; p = os.path.join(d, fn)
            data = get(f'https://assets.mixkit.co/active_storage/sfx/{sid}/{sid}-preview.mp3', binary=True)
            if not data or len(data) < 2000: continue
            open(p, 'wb').write(data); seen.add(sid); n += 1
            credits.append({'file': f'{cat}/{fn}', 'title': title, 'id': sid, 'source': 'mixkit.co',
                            'license': 'Mixkit Sound Effects Free License', 'page': f'https://mixkit.co/free-sound-effects/{cat}/'})
        time.sleep(1)
    print(f'{cat}: {n}', flush=True)

assert all(c['file'].endswith('.mp3') for c in credits)
json.dump(credits, open(os.path.join(OUT, 'CREDITS.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
open(os.path.join(OUT, 'LICENSE.txt'), 'w').write(
    'Sound effects from Mixkit (mixkit.co), under the Mixkit Sound Effects Free License (mixkit.co/license):\n'
    'free to use in commercial and personal projects, no attribution required. Do not resell or redistribute the files on their own.\n'
    'Per-file title and id: CREDITS.json.\n')
print('total', len(credits))
