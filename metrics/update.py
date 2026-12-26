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
            return series, today - timedelta(days=len(series))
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

TREE_BRANCHES = [
((194,139),[(39,111),(61,98),(83,104),(109,86),(131,92)]),
((210,121),[(92,67),(121,55),(146,61),(172,45)]),
((230,89),[(195,37),(222,27),(245,35),(272,22),(296,36)]),
((221,114),[(278,61),(309,56),(335,47),(360,61)]),
((236,135),[(329,81),(354,94),(382,76),(411,92),(432,81)]),
((280,133),[(390,122),(424,117),(459,111)])]

TREE_BASE = """<svg viewBox="0 0 500 204" width="500" height="204" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="180 days of GitHub contributions">
<style>.wood{color:#776171}@media(prefers-color-scheme:dark){.wood{color:#ba99a3}}</style>
<g class="wood" fill="currentColor">
<path d="M180 187Q209 186 223 176C247 154 191 144 211 113Q228 94 235 61C235 91 218 104 219 120C218 137 253 145 236 173Q234 181 273 187Q231 182 180 187"/>
<path d="M229 155Q205 133 174 137T109 126Q143 136 178 133T223 144M214 130Q198 120 184 99T127 78Q163 75 185 96T215 121M217 117Q227 102 259 96T299 72Q289 94 261 99T218 124M221 136Q244 125 291 130T360 114Q333 139 290 134T228 144M265 131Q300 120 310 93Q306 119 278 132"/>
<path opacity=".42" d="M51 188Q209 184 443 188Q225 189 51 188"/>
</g>"""

FALL = """<style>
@media (prefers-reduced-motion: no-preference) {
  .drift {animation: drift 15s linear infinite}
  .late {animation-delay: -8s}
  @keyframes drift {
    0%   {opacity:0;transform:translate(0,0) rotate(15deg)}
    6%   {opacity:.72;transform:translate(9px,9px) rotate(52deg)}
    17%  {opacity:.8;transform:translate(23px,25px) rotate(108deg)}
    29%  {opacity:.7;transform:translate(16px,46px) rotate(178deg)}
    42%  {opacity:.55;transform:translate(34px,65px) rotate(252deg)}
    52%,100% {opacity:0;transform:translate(47px,79px) rotate(300deg)}
  }
}
</style>"""


def render_tree(series, start, animated=True):
    """One twig per seven-day group, with one petal per active day."""
    if len(series) != 180:
        raise ValueError('Tree requires 180 daily samples')
    parts = [TREE_BASE]
    petals = []
    peak = math.log1p(max(series)) or 1
    i = 0
    origins = [[], []]
    for (x, y), tips in TREE_BRANCHES:
        for a, b in tips:
            parts.append(f'<path class="wood" fill="none" stroke="currentColor" stroke-width=".85" '
                         f'd="M{x} {y} C{(x+a)/2} {y-7} {a} {b+28} {a} {b}"/>')
            week = series[i:i+7]
            if any(week):
                origins[int(a > 250)].append((a, b))
            for j, n in enumerate(week):
                day = start + timedelta(days=i)
                i += 1
                if not n:
                    continue
                angle = -160 + j * 47 + (i * 17 % 25) - 12
                radius = 2 + (i * 13 % 5)
                size = .65 + .65 * math.log1p(n) / peak
                shade = sum(n >= k for k in (4, 10, 30))
                color = ('#daa2a5', '#da7d86', '#cd5666', '#ac2947')[shade]
                petals.append(f'<g class="petal" transform="translate({a} {b}) rotate({angle}) '
                              f'translate(0 -{radius}) scale({size:.2f})">'
                              f'<title>{day} · {n} contributions</title>'
                              f'<path fill="{color}" d="M0 0Q-7 -7 -1 -12L0 -10L2 -12Q6 -6 0 0"/></g>')
    parts.extend(petals)
    if animated:
        parts.append(FALL)
        for side, candidates in enumerate(origins):
            if not candidates:
                continue
            x, y = min(candidates, key=lambda pt: abs(pt[0] - (382 if side else 83)) + abs(pt[1]-97))
            cls = 'drift late' if side else 'drift'
            parts.append(f'<g transform="translate({x} {y}) scale({1 if side else -1} 1)">'
                         f'<path class="{cls}" opacity="0" fill="#df7381" '
                         'd="M0 5Q-5 0 1 -5Q5 0 0 5"/></g>')
    return '\n'.join(parts + ['</svg>', ''])


if __name__ == '__main__':
    values = stats()
    alt = ', '.join(f'{v} {label.lower()}' for v,label in zip(values,LABELS)).replace('prs', 'PRs')
    series, start = calendar()
    alt += f', {sum(series):,} contributions in the last 180 days'
    print(alt)
    for dark in (False, True):
        for mobile in (False, True):
            name = 'activity' + ('-dark' if dark else '') + ('-mobile' if mobile else '')
            svg = render(values, dark, mobile, series)
            Path('assets', name+'.svg').write_text(svg)
            still = re.sub(r'<style>.*?</style>', '', svg, flags=re.S)
            Path('assets', name+'-still.svg').write_text(still)
    for suffix in ('', '-still'):
        tree = render_tree(series, start, animated=not suffix)
        Path('assets', 'activity-tree'+suffix+'.svg').write_text(tree)
    readme = Path('README.md')
    text, count = re.subn(r'alt="GitHub activity[^"]*"', f'alt="GitHub activity — {alt}"', readme.read_text())
    if count != 1:
        raise ValueError('Expected one activity image')
    active = sum(n > 0 for n in series)
    text, count = re.subn(r'alt="Contribution tree[^"]*"',
                          f'alt="Contribution tree — {active} active days in the last 180 days, one petal per active day"', text)
    if count != 1:
        raise ValueError('Expected one contribution tree')
    readme.write_text(text)
