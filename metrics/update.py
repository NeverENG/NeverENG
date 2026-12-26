"""Refresh public profile metrics. Run with Python 3 from the repo root."""
import json
import math
from datetime import datetime, timedelta, timezone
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

def calendar():
    """The last 180 complete UTC days. Never authenticate the public calendar request."""
    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=n)).isoformat() for n in range(180, 0, -1)]
    req = Request('https://github.com/users/NeverENG/contributions',
                  headers={'Accept-Language': 'en-US', 'User-Agent': 'NeverENG-profile'})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=25) as response:
                html = response.read().decode()
            dates = dict(re.findall(r'<td\b[^>]*data-date="([\d-]+)"[^>]*\bid="([^"]+)"', html))
            labels = re.findall(r'<tool-tip\b[^>]*\bfor="([^"]+)"[^>]*>\s*(No|[\d,]+) contributions?\b', html)
            counts = {key: int(n.replace('No','0').replace(',','')) for key,n in labels}
            series = [counts[dates[d]] for d in days]
            if not any(series):
                raise ValueError('Empty calendar')
            print(days[0], days[-1], sum(series), 'contributions')
            return series
        except (KeyError, ValueError, OSError):
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def waveform(series, width):
    # One sample per day. Alternating polarity evokes the horizon in the banner.
    # Logarithmic amplitude keeps quieter days visible alongside large spikes.
    step = (width - 16) / len(series)
    peak = math.log1p(max(series, default=0)) or 1
    path = ['M0 0 H8']
    for i, n in enumerate(series):
        x = 8 + (i + .5) * step
        y = (-1 if i % 2 else 1) * 18 * math.log1p(n) / peak
        path.append(f'C{x-step*.22:.2f} 0 {x-step*.22:.2f} {y:.2f} {x:.2f} {y:.2f} '
                    f'S{x+step*.22:.2f} 0 {x+step*.5:.2f} 0')
    return ' '.join(path) + f' H{width}'


def render(values, dark, mobile, series):
    ink, muted, accent = ('#f1e5ea','#bcbace','#ff9a9d') if dark else ('#30344d','#545a72','#ba465b')
    w, h = (352, 220) if mobile else (720, 145)
    cols = 2 if mobile else 4
    title = ' · '.join(f'{v} {label}' for v,label in zip(values,LABELS))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" text-anchor="middle">',
             f'<title>{title}</title>',
             f'<defs><linearGradient id="fade"><stop stop-color="{accent}" stop-opacity=".28"/><stop offset=".12" stop-color="{accent}"/><stop offset=".88" stop-color="{accent}"/><stop offset="1" stop-color="{accent}" stop-opacity=".28"/></linearGradient></defs>']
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
    0%, 100% { transform: scaleY(.88); }
    28% { transform: scaleY(1.02); }
    45% { transform: scaleY(.93); }
    59% { transform: scaleY(.98); }
    85% { transform: scaleY(.88); }
  }
}
</style>""")
    baseline = 176 if mobile else 100
    parts.append(f'<g transform="translate(0 {baseline})">')
    parts.append(f'<path class="signal" vector-effect="non-scaling-stroke" '
                 f'd="{waveform(series,w)}" stroke="url(#fade)" stroke-width="1.2" fill="none"/></g>')
    parts.append(f'<text x="{w//2}" y="{baseline+35}" font-family="Arial,sans-serif" '
                 f'font-size="12" letter-spacing=".5" fill="{muted}">'
                 f'{sum(series):,} contributions · last 180 days</text>')
    return '\n'.join(parts + ['</svg>',''])

if __name__ == '__main__':
    values = stats()
    alt = ', '.join(f'{v} {label.lower()}' for v,label in zip(values,LABELS)).replace('prs', 'PRs')
    series = calendar()
    alt += f', {sum(series):,} contributions in the last 180 days'
    print(alt)
    for dark in (False, True):
        for mobile in (False, True):
            name = 'activity' + ('-dark' if dark else '') + ('-mobile' if mobile else '')
            svg = render(values, dark, mobile, series)
            Path('assets', name+'.svg').write_text(svg)
            still = re.sub(r'<style>.*?</style>', '', svg, flags=re.S)
            Path('assets', name+'-still.svg').write_text(still)
    readme = Path('README.md')
    text, count = re.subn(r'alt="GitHub activity[^"]*"', f'alt="GitHub activity — {alt}"', readme.read_text())
    if count != 1:
        raise ValueError('Expected one activity image')
    readme.write_text(text)
