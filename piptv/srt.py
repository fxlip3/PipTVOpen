"""Subtitle text: reading files in any encoding, cleaning them and making SRT the Roku accepts.

The Roku rejects a whole SRT file ("subtitle not supported", or the option shows up and nothing is displayed)
when it has <font face/size> tags (left over from ASS -> SRT conversion) or overlapping cues (credits or a
sign on screen together with a line of dialogue). `for_tv` removes both problems.
"""
import re

_RE_TAGS = re.compile(r'</?(font|b|u|s)\b[^>]*>', re.I)       # keeps <i>


def decode(raw: bytes) -> str:
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return raw.decode('utf-16')
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return raw.decode('cp1252', errors='replace')      # old Brazilian/European SRT files are often ANSI


def read_text(path: str) -> str:
    with open(path, 'rb') as f:
        return decode(f.read())


def ass_dialogue_only(text: str) -> str:
    """Drop from an .ass what becomes garbage in SRT: syllable/letter karaoke, drawings and effect lines."""
    out = []
    for line in text.splitlines():
        if line.startswith('Dialogue:'):
            parts = line.split(',', 9)
            if len(parts) == 10:
                effect, body = parts[8].strip(), parts[9]
                plain = re.sub(r'\{[^}]*\}', '', body).replace('\\N', ' ').replace('\\h', ' ').strip()
                if (effect or re.search(r'\\[kK][fo]?\d', body) or re.search(r'\\p[1-9]', body)
                        or len(plain) <= 2):
                    continue
        out.append(line)
    return '\n'.join(out) + '\n'


def guess_language(path: str) -> str:
    """Guess the language of a subtitle file from its most common words (Portuguese, English, Spanish)."""
    try:
        text = read_text(path)
    except OSError:
        return 'und'
    if path.lower().endswith(('.ass', '.ssa')):     # only the dialogue text (opening karaoke misleads the count)
        text = '\n'.join(line.split(',', 9)[-1] for line in ass_dialogue_only(text).splitlines()
                         if line.startswith('Dialogue:'))
    text = re.sub(r'\{[^}]*\}', ' ', text).replace('\\N', ' ').lower()

    def count(words):
        return sum(len(re.findall(r'(?<![a-zà-ú])' + w + r'(?![a-zà-ú])', text)) for w in words)

    pt = count(['não', 'você', 'está', 'isso', 'então', 'também', 'muito', 'aqui', 'é', 'eu'])
    en = count(['the', 'you', 'and', 'what', 'this', 'that', 'is', 'are'])
    es = count(['qué', 'está', 'pero', 'eres', 'también', 'aquí', 'usted', 'yo'])
    best = max((pt, 'por'), (en, 'eng'), (es, 'spa'))
    return best[1] if best[0] >= 20 else 'und'


def clean_markup(text: str, all_braces: bool = False) -> str:
    """Remove <font>, <b>, <u>, <s> and ASS tags. With all_braces, also the fansub notes written in {braces}."""
    text = _RE_TAGS.sub('', text)
    return re.sub(r'\{[^}]*\}' if all_braces else r'\{\\[^}]*\}', '', text)


def clean_file(path: str) -> None:
    """Clean an .srt in place (what is left from ASS -> SRT conversion). Keeps italics."""
    try:
        with open(path, encoding='utf-8-sig') as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return
    new = clean_markup(text)
    if new != text:
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(new)


def _ms(stamp: str) -> int:
    h, m, s = stamp.strip().replace('.', ',').split(':')
    s, frac = (s.split(',') + ['0'])[:2]
    return (int(h) * 3600 + int(m) * 60 + int(s)) * 1000 + int(frac.ljust(3, '0')[:3])


def _stamp(ms: int) -> str:
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'


def flatten(text: str) -> str:
    """No overlapping cues: where two cross, they become a single cue with both texts (nothing is lost)."""
    cues = []
    for block in re.split(r'\n\s*\n', text.strip()):
        m = re.search(r'(\d+:\d+:\d+[,.]\d+)\s*-->\s*(\d+:\d+:\d+[,.]\d+)', block)
        if not m:
            continue
        body = block[m.end():].strip('\n')
        body = '\n'.join(line for line in body.split('\n') if line.strip())
        start, end = _ms(m.group(1)), _ms(m.group(2))
        if body and end > start:
            cues.append((start, end, len(cues), body))
    if not cues:
        return text
    marks = sorted({t for c in cues for t in (c[0], c[1])})
    out = []
    for t0, t1 in zip(marks, marks[1:], strict=False):
        active = sorted((c for c in cues if c[0] <= t0 < c[1]), key=lambda c: (c[0], c[2]))
        if not active:
            continue
        body = '\n'.join(c[3] for c in active)
        if out and out[-1][2] == body and out[-1][1] == t0:
            out[-1][1] = t1                         # same text going on: stretch it
        else:
            out.append([t0, t1, body])
    return '\n\n'.join(f'{i}\n{_stamp(a)} --> {_stamp(z)}\n{c}' for i, (a, z, c) in enumerate(out, 1)) + '\n'


def for_tv(raw: bytes) -> str:
    """The SRT exactly as the TV gets it: UTF-8 text, no markup but italics, no overlapping cues."""
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp1252', errors='replace')
    return flatten(clean_markup(text, all_braces=True).replace('\r\n', '\n'))
