"""Refresh public profile metrics. Run with Python 3 from the repo root."""
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

def fetch(path, **params):
    url = 'https://api.github.com/' + path + '?' + urlencode(params)
    headers = {'User-Agent': 'NeverENG-profile'}
    if os.getenv('GITHUB_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers=headers), timeout=25) as resp:
                result = json.load(resp)
            if isinstance(result, dict) and result.get('incomplete_results'):
                raise RuntimeError('Incomplete GitHub search')
            return result
        except (OSError, RuntimeError):
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))

def stats():
    stars = 0
    page = 1
    while True:
        repos = fetch('users/NeverENG/repos', type='owner', per_page=100, page=page)
        stars += sum(r['stargazers_count'] for r in repos if not r['fork'] and not r['private'])
        if len(repos) < 100:
            break
        page += 1
    queries = ['is:pr author:NeverENG is:merged', 'is:pr reviewed-by:NeverENG -author:NeverENG',
               'is:issue author:NeverENG']
    counts = [fetch('search/issues', q='is:public ' + q, per_page=1)['total_count'] for q in queries]
    if not all(isinstance(n, int) and n > 0 for n in [stars] + counts):
        raise ValueError('Unexpected empty results, keeping previous metrics')
    return [stars] + counts

LABELS = ['Stars earned', 'Merged PRs', 'PRs reviewed', 'Issues opened']

def render(values, dark, mobile):
    ink, muted, accent = ('#f1e5ea','#bcbace','#ff9a9d') if dark else ('#30344d','#545a72','#ba465b')
    w, h = (352, 164) if mobile else (720, 106)
    cols = 2 if mobile else 4
    title = ' · '.join(f'{v} {label}' for v,label in zip(values,LABELS))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" text-anchor="middle">',
             f'<title>{title}</title>',
             f'<defs><linearGradient id="fade"><stop stop-color="{accent}" stop-opacity="0"/><stop offset=".45" stop-color="{accent}"/><stop offset=".55" stop-color="{accent}"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></linearGradient></defs>']
    for i,(value,label) in enumerate(zip(values,LABELS)):
        x = int((i % cols + .5) * w / cols)
        y = (34 + (i // cols)*86) if mobile else 43
        parts.append(f'<text x="{x}" y="{y}" font-family="Georgia,serif" font-size="32" fill="{ink}">{value:,}</text>')
        parts.append(f'<text x="{x}" y="{y+23}" font-family="Arial,sans-serif" font-size="13" letter-spacing=".5" fill="{muted}">{label}</text>')
        if i % cols:
            parts.append(f'<path transform="translate({x-w//cols//2} {y-3})" fill="{accent}" d="M0 -6 Q0 -1 4 0 Q0 1 0 6 Q0 1 -4 0 Q0 -1 0 -6"/>')
    # Scale around the horizon, keeping the baseline and stroke weight fixed.
    parts.append("""<style>
@media (prefers-reduced-motion: no-preference) {
  .signal { animation: pulse 4.8s ease-in-out infinite; }
  @keyframes pulse {
    0%, 100% { transform: scaleY(.74); }
    28% { transform: scaleY(1.08); }
    45% { transform: scaleY(.85); }
    59% { transform: scaleY(.96); }
    85% { transform: scaleY(.74); }
  }
}
</style>""")
    parts.append(f'<g transform="translate({w//2} {78 if mobile else 90})">')
    parts.append(f'<path class="signal" vector-effect="non-scaling-stroke" '
                 f'd="M{-w//2} 0 H-28 l5 -1 4 2 4 -4 4 6 4 -10 5 15 5 -19 5 16 4 -8 4 4 4 -2 4 1 H{w//2}" '
                 'stroke="url(#fade)" stroke-width="1.25" stroke-linejoin="round" fill="none"/></g>')
    return '\n'.join(parts + ['</svg>',''])

if __name__ == '__main__':
    values = stats()
    alt = ', '.join(f'{v} {label.lower()}' for v,label in zip(values,LABELS)).replace('prs', 'PRs')
    print(alt)
    for dark in (False, True):
        for mobile in (False, True):
            name = 'activity' + ('-dark' if dark else '') + ('-mobile' if mobile else '')
            svg = render(values, dark, mobile)
            Path('assets', name+'.svg').write_text(svg)
            still = re.sub(r'<style>.*?</style>', '', svg, flags=re.S)
            Path('assets', name+'-still.svg').write_text(still)
    readme = Path('README.md')
    text, count = re.subn(r'alt="GitHub activity[^"]*"', f'alt="GitHub activity — {alt}"', readme.read_text())
    if count != 1:
        raise ValueError('Expected one activity image')
    readme.write_text(text)
