"""Generate the Away logo, README banner and demo GIF as SVG, then render with rsvg-convert + ffmpeg."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

INK = '#0b1020'
INDIGO = '#4f46e5'
VIOLET = '#7c3aed'
AMBER = '#fbbf24'
GREEN = '#22c55e'
RED = '#ef4444'
PAPER = '#f8fafc'
MUTED = '#94a3b8'
UI = "Fira Sans, DejaVu Sans, sans-serif"
MONO = "DejaVu Sans Mono, monospace"


# ---------------------------------------------------------------------------- logo
def mark(size=512):
    """The square app mark: chat bubble with a prompt, a moon for 'away', a check for 'approved'."""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1e1b4b"/><stop offset="1" stop-color="{INK}"/>
    </linearGradient>
    <linearGradient id="bubble" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{INDIGO}"/><stop offset="1" stop-color="{VIOLET}"/>
    </linearGradient>
    <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="14" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>
  <rect width="512" height="512" rx="112" fill="url(#bg)"/>
  <circle cx="150" cy="120" r="2.5" fill="{PAPER}" opacity=".7"/>
  <circle cx="96" cy="210" r="2" fill="{PAPER}" opacity=".5"/>
  <circle cx="420" cy="300" r="2" fill="{PAPER}" opacity=".45"/>
  <circle cx="250" cy="70" r="1.8" fill="{PAPER}" opacity=".5"/>
  <!-- moon: the person is away -->
  <g filter="url(#glow)">
    <path d="M396 72a74 74 0 1 0 64 112a60 60 0 1 1 -64 -112z" fill="{AMBER}"/>
  </g>
  <!-- chat bubble with a terminal prompt -->
  <path d="M112 168h236a52 52 0 0 1 52 52v112a52 52 0 0 1 -52 52h-150l-62 48v-48h-24a52 52 0 0 1 -52 -52v-112a52 52 0 0 1 52 -52z"
        fill="url(#bubble)"/>
  <path d="M150 238l46 38l-46 38" fill="none" stroke="{PAPER}" stroke-width="26" stroke-linecap="round" stroke-linejoin="round"/>
  <rect x="222" y="300" width="88" height="26" rx="13" fill="{PAPER}"/>
  <!-- approved -->
  <circle cx="384" cy="372" r="56" fill="{GREEN}" stroke="{INK}" stroke-width="14"/>
  <path d="M358 373l18 18l34 -36" fill="none" stroke="{INK}" stroke-width="15" stroke-linecap="round" stroke-linejoin="round"/>
</svg>'''


def banner():
    inner = mark().split('\n', 1)[1].rsplit('</svg>', 1)[0]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="400" viewBox="0 0 1280 400">
  <defs>
    <linearGradient id="page" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#111433"/><stop offset="1" stop-color="{INK}"/>
    </linearGradient>
  </defs>
  <rect width="1280" height="400" rx="28" fill="url(#page)"/>
  <g transform="translate(96 72) scale(0.5)">{inner}</g>
  <text x="400" y="200" font-family="{UI}" font-size="120" font-weight="700" fill="{PAPER}" letter-spacing="-3">Away</text>
  <text x="404" y="262" font-family="{UI}" font-size="31" fill="{MUTED}">Your agent keeps working. You approve from your phone.</text>
  <g font-family="{MONO}" font-size="22" fill="#c7d2fe">
    <rect x="404" y="296" width="196" height="40" rx="10" fill="#1e1b4b"/><text x="420" y="323">away claude</text>
    <rect x="612" y="296" width="184" height="40" rx="10" fill="#1e1b4b"/><text x="628" y="323">away codex</text>
    <rect x="808" y="296" width="222" height="40" rx="10" fill="#1e1b4b"/><text x="824" y="323">away opencode</text>
  </g>
</svg>'''


# ---------------------------------------------------------------------------- demo scene
W, H = 960, 540
PHONE_X, PHONE_Y, PHONE_W, PHONE_H = 560, 24, 340, 492
CHAT_TOP, CHAT_BOTTOM = PHONE_Y + 86, PHONE_Y + PHONE_H - 24


def icon(kind, x, y):
    if kind == 'ok':
        return (f'<circle cx="{x}" cy="{y}" r="8" fill="{GREEN}"/>'
                f'<path d="M{x-4} {y}l3 3l5 -6" fill="none" stroke="{INK}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')
    if kind == 'fail':
        return (f'<circle cx="{x}" cy="{y}" r="8" fill="{RED}"/>'
                f'<path d="M{x-3.5} {y-3.5}l7 7m0 -7l-7 7" stroke="{PAPER}" stroke-width="2.2" stroke-linecap="round"/>')
    if kind == 'run':
        return (f'<circle cx="{x}" cy="{y}" r="7" fill="none" stroke="{AMBER}" stroke-width="2.4" stroke-dasharray="30 14"/>')
    return ''


def bubble(lines, y, opacity=1.0, shift=0, edited=False, accent=None):
    """lines: list of (text, style, icon). Returns (svg, height)."""
    pad, lh = 12, 21
    h = pad * 2 + lh * len(lines) + (14 if edited else 0)
    x, w = PHONE_X + 22, PHONE_W - 44
    out = [f'<g opacity="{opacity}" transform="translate(0 {shift})">',
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="#25235c"/>']
    if accent:
        out.append(f'<rect x="{x}" y="{y}" width="4" height="{h}" rx="2" fill="{accent}"/>')
    ty = y + pad + 15
    for text, style, ic in lines:
        tx = x + 14
        if ic:
            out.append(icon(ic, tx + 7, ty - 5))
            tx += 22
        weight = '700' if style == 'bold' else '400'
        color = MUTED if style == 'muted' else PAPER
        family = MONO if style == 'mono' else UI
        size = 13 if style == 'mono' else 15
        out.append(f'<text x="{tx}" y="{ty}" font-family="{family}" font-size="{size}" font-weight="{weight}" fill="{color}">{escape(text)}</text>')
        ty += lh
    if edited:
        out.append(f'<text x="{x + w - 12}" y="{y + h - 9}" text-anchor="end" font-family="{UI}" font-size="11" fill="{MUTED}">edited</text>')
    out.append('</g>')
    return '\n'.join(out), h


def poll(y, chosen=None, opacity=1.0, shift=0, tap=0.0):
    x, w = PHONE_X + 22, PHONE_W - 44
    options = ['Approve', 'Deny', 'Always allow this']
    h = 50 + 33 * len(options)
    out = [f'<g opacity="{opacity}" transform="translate(0 {shift})">',
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="#25235c"/>',
           f'<text x="{x+14}" y="{y+28}" font-family="{UI}" font-size="15" font-weight="700" fill="{PAPER}">Your decision</text>',
           f'<text x="{x+w-14}" y="{y+28}" text-anchor="end" font-family="{UI}" font-size="12" fill="{MUTED}">Select one</text>']
    for i, name in enumerate(options):
        oy = y + 52 + 33 * i
        picked = chosen == i
        out.append(f'<circle cx="{x+24}" cy="{oy}" r="9" fill="{GREEN if picked else "none"}" stroke="{GREEN if picked else MUTED}" stroke-width="2"/>')
        if picked:
            out.append(f'<path d="M{x+19.5} {oy}l3 3l5 -6" fill="none" stroke="{INK}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>')
        out.append(f'<text x="{x+44}" y="{oy+5}" font-family="{UI}" font-size="15" fill="{PAPER}">{name}</text>')
        bar = w - 60
        out.append(f'<rect x="{x+44}" y="{oy+12}" width="{bar}" height="4" rx="2" fill="#3b3a7a"/>')
        if picked:
            out.append(f'<rect x="{x+44}" y="{oy+12}" width="{bar}" height="4" rx="2" fill="{GREEN}"/>')
        if picked and tap:
            out.append(f'<circle cx="{x+24}" cy="{oy}" r="{9 + 22*tap}" fill="none" stroke="{GREEN}" stroke-width="3" opacity="{1-tap}"/>')
    out.append('</g>')
    return '\n'.join(out), h


def terminal(lines):
    x, y, w, h = 44, 70, 476, 400
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="#0f1430" stroke="#26306b"/>',
           f'<rect x="{x}" y="{y}" width="{w}" height="38" rx="16" fill="#171d45"/>',
           f'<rect x="{x}" y="{y+22}" width="{w}" height="16" fill="#171d45"/>']
    for i, c in enumerate((RED, AMBER, GREEN)):
        out.append(f'<circle cx="{x+22+i*20}" cy="{y+19}" r="6" fill="{c}"/>')
    out.append(f'<text x="{x+w/2}" y="{y+24}" text-anchor="middle" font-family="{UI}" font-size="13" fill="{MUTED}">~/my-app</text>')
    ty = y + 70
    for text, color in lines:
        out.append(f'<text x="{x+20}" y="{ty}" font-family="{MONO}" font-size="14" fill="{color}">{escape(text)}</text>')
        ty += 26
    return '\n'.join(out)


def phone(content):
    x, y, w, h = PHONE_X, PHONE_Y, PHONE_W, PHONE_H
    return f'''<rect x="{x-8}" y="{y-8}" width="{w+16}" height="{h+16}" rx="44" fill="#05070f" stroke="#26306b" stroke-width="2"/>
<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="36" fill="#141238"/>
<clipPath id="screen"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="36"/></clipPath>
<g clip-path="url(#screen)">
  <rect x="{x}" y="{y}" width="{w}" height="72" fill="#1d1b4f"/>
  <g transform="translate({x+20} {y+20}) scale(0.0625)">{mark().split(chr(10),1)[1].rsplit('</svg>',1)[0]}</g>
  <text x="{x+64}" y="{y+40}" font-family="{UI}" font-size="16" font-weight="700" fill="{PAPER}">Away</text>
  <text x="{x+64}" y="{y+58}" font-family="{UI}" font-size="12" fill="{MUTED}">claude · my-app</text>
  <g clip-path="url(#chat)">{content}</g>
</g>
<clipPath id="chat"><rect x="{x}" y="{CHAT_TOP}" width="{w}" height="{CHAT_BOTTOM-CHAT_TOP}"/></clipPath>
<rect x="{x+w/2-50}" y="{y+8}" width="100" height="6" rx="3" fill="#05070f"/>'''


def caption(text):
    return (f'<text x="282" y="510" text-anchor="middle" font-family="{UI}" font-size="17" fill="{MUTED}">{escape(text)}</text>')


# Story: each state is (seconds, caption, terminal lines, messages, newly arrived ids)
T = lambda s, c=PAPER: (s, c)
PROMPT = ('prompt', [('/prompt fix the failing test', 'bold', None)])
READY = ('ready', [('Ready. Tap a button or send /prompt.', 'muted', None)])


def progress(head, steps, edited, files=None, accent=AMBER):
    lines = [(head, 'bold', None)] + [(t, 'plain', i) for i, t in steps]
    if files:
        lines.append((files, 'muted', None))
    return ('progress', lines, edited, accent)


CARD = ('card', [('Approval required', 'bold', None), ('Edit a file · Edit', 'plain', None),
                 ('File: src/app.py', 'mono', None), ('Expires at 23:58', 'muted', None)], False, VIOLET)
ANSWER = ('answer', [('All 24 tests pass. Fixed the', 'plain', None), ('off-by-one in src/app.py.', 'plain', None)], False, None)

term0 = [T('$ away claude'), T('Scan the QR in WhatsApp…', MUTED)]
term1 = term0 + [T('Ready. WhatsApp connected', GREEN)]
term2 = term1 + [T('Task started: fix the failing test', PAPER), T('> Run `npm test`', AMBER)]
term3 = term2 + [T('Approval required • kqmtzrwahcpe', VIOLET)]
term4 = term3 + [T('Approval sent kqmtzrwahcpe', GREEN), T('> Edit src/app.py', AMBER)]
term5 = term4 + [T('Done in 42s · 4 steps · 1 failed', GREEN)]

STATES = [
    (1.2, 'Start any coding agent from your terminal', term0, [], []),
    (1.0, 'Away connects to your WhatsApp', term1, [READY], ['ready']),
    (1.0, 'Send a task from anywhere', term1, [READY, PROMPT], ['prompt']),
    (1.4, 'One live message follows the work', term2, [READY, PROMPT,
        progress('Working… 3s', [('run', 'Run `npm test`')], False)], ['progress']),
    (1.0, 'One live message follows the work', term2, [READY, PROMPT,
        progress('Working… 9s', [('fail', 'Run `npm test`'), ('run', 'Waiting for approval')], True)], []),
    (2.2, 'Risky steps wait for you', term3, [READY, PROMPT,
        progress('Working… 9s', [('fail', 'Run `npm test`'), ('run', 'Waiting for approval')], True), CARD, ('poll', None)], ['card', 'poll']),
    (1.1, 'Tap to approve', term4, [READY, PROMPT,
        progress('Working… 9s', [('fail', 'Run `npm test`'), ('run', 'Waiting for approval')], True), CARD, ('poll', 0)], ['tap']),
    (1.4, 'The same message keeps updating', term4, [READY, PROMPT,
        progress('Working… 31s', [('fail', 'Run `npm test`'), ('ok', 'Approved: Edit a file'),
                                  ('ok', 'Edit src/app.py'), ('run', 'Run `npm test`')], True), CARD, ('poll', 0)], []),
    (3.2, 'Then a summary and the answer', term5, [READY, PROMPT,
        progress('Done in 42s · 4 steps · 1 failed', [('fail', 'Run `npm test`'), ('ok', 'Approved: Edit a file'),
                                  ('ok', 'Edit src/app.py'), ('ok', 'Run `npm test`')], True, 'Files changed: src/app.py', GREEN),
        CARD, ('poll', 0), ANSWER], ['answer']),
]
FINAL = STATES[-1]
STATES += [
    (2.6, 'The live message ends as a summary', FINAL[2], FINAL[3], [], 'progress'),
    (2.0, 'Approve anything, from anywhere', FINAL[2], FINAL[3], []),
]


def scene(state, tween=1.0, tap=0.0, offset=None, measure=False):
    _, cap, term, msgs, new = state[:5]
    focus = state[5] if len(state) > 5 else None
    parts, y = [], CHAT_TOP + 12
    blocks = []
    for m in msgs:
        mid = m[0]
        fresh = mid in new
        op, sh = (tween, (1 - tween) * 14) if fresh else (1.0, 0)
        if mid == 'poll':
            svg, h = poll(y, m[1], op, sh, tap if 'tap' in new else 0.0)
        elif mid in ('ready', 'prompt'):
            svg, h = bubble(m[1], y, op, sh)
        else:
            svg, h = bubble(m[1], y, op, sh, edited=m[2], accent=m[3])
        blocks.append((svg, y, h))
        y += h + 10
    # scroll so the newest message is visible, or so a focused message sits at the top
    overflow = max(0, y - CHAT_BOTTOM)
    if offset is None:
        offset = overflow
        if focus:
            top = next(b[1] for b, m in zip(blocks, msgs) if m[0] == focus)
            offset = min(overflow, max(0, top - (CHAT_TOP + 12)))
    if measure:
        return offset
    overflow = offset
    content = f'<g transform="translate(0 {-overflow})">' + '\n'.join(b[0] for b in blocks) + '</g>'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<defs><linearGradient id="page" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#111433"/><stop offset="1" stop-color="{INK}"/></linearGradient></defs>
<rect width="{W}" height="{H}" fill="url(#page)"/>
<text x="44" y="48" font-family="{UI}" font-size="22" font-weight="700" fill="{PAPER}">Away</text>
<text x="112" y="48" font-family="{UI}" font-size="16" fill="{MUTED}">approve your coding agent from your phone</text>
{terminal(term)}
{caption(cap)}
{phone(content)}
</svg>'''


def render(svg_text, png, width):
    src = png.with_suffix('.svg')
    src.write_text(svg_text)
    subprocess.run(['rsvg-convert', '-w', str(width), '-o', str(png), str(src)], check=True)


# logo files
(OUT / 'logo.svg').write_text(mark())
render(mark(), OUT / 'logo.png', 512)
(OUT / 'logo.png').with_suffix('.svg').write_text(mark())
(OUT / 'banner.svg').write_text(banner())
render(banner(), OUT / 'banner.png', 1280)
(OUT / 'banner.png').with_suffix('.svg').write_text(banner())

# demo GIF: tween frames for arrivals and the tap, then hold
FPS = 12
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    frames = []
    last = None
    for state in STATES:
        hold, new = state[0], state[4]
        target = scene(state, measure=True)
        if last is not None and not new and abs(target - last) > 1:
            for t in range(1, 9):   # eased scroll between two views of the chat
                k = t / 8
                ease = k * k * (3 - 2 * k)
                frames.append((scene(state, offset=last + (target - last) * ease), 1 / FPS))
        last = target
        steps = []
        if 'tap' in new:
            steps = [(1.0, t / 6) for t in range(1, 7)]
        elif new:
            steps = [(t / 5, 0.0) for t in range(1, 6)]
        for tween, tap in steps:
            frames.append((scene(state, tween, tap), 1 / FPS))
        frames.append((scene(state, 1.0, 0.0 if 'tap' not in new else 1.0), hold))
    listing = []
    for i, (svg_text, seconds) in enumerate(frames):
        png = tmp / f'f{i:03d}.png'
        render(svg_text, png, W)
        listing.append(f"file '{png}'\nduration {seconds:.3f}")
    listing.append(f"file '{tmp / f'f{len(frames)-1:03d}.png'}'")
    (tmp / 'list.txt').write_text('\n'.join(listing) + '\n')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(tmp / 'list.txt'),
                    '-vf', f'fps={FPS},scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];'
                           '[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle',
                    '-loop', '0', str(OUT / 'demo.gif')], check=True)
    shutil.copy(tmp / f'f{len(frames)-1:03d}.png', OUT / 'demo-still.png')
print('frames:', len(frames))
for f in sorted(OUT.iterdir()):
    print(f.name, f.stat().st_size)
