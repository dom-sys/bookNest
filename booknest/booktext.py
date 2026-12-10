"""Turn a raw book text, such as a Project Gutenberg .txt download, into chapters.

The admin can pick the file exactly as downloaded. This module:
  * keeps only the text between the Gutenberg START and END markers (licence removed),
  * drops the table of contents, illustration tags, dividers, and "THE END",
  * finds chapter headings in many styles ("Chapter 1", "CHAPTER IV.", "Chapter the First",
    "Letter 2", "STAVE I: MARLEY'S GHOST", "I. A SCANDAL IN BOHEMIA", or a bare "XII."),
  * joins hard-wrapped lines back into whole paragraphs.

Each chapter is {'number': n, 'title': str, 'paragraphs': [str, ...]}, numbered from 1.
"""
import math
import re

START = re.compile(r'^.*\*{3}\s*START OF (?:THE|THIS) PROJECT GUTENBERG.*$'
                   r'|^.*\*END\*\s*THE SMALL PRINT.*$', re.I | re.M)
END = re.compile(r'^.*\*{3}\s*END OF (?:THE|THIS) PROJECT GUTENBERG.*$'
                 r'|^\s*End of (?:the )?Project Gutenberg.*$', re.I | re.M)

_UNITS = ('one two three four five six seven eight nine ten eleven twelve thirteen fourteen '
          'fifteen sixteen seventeen eighteen nineteen').split()
_TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()
_ORDINALS = ('first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth '
             'thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth last').split()
_WORD = '|'.join(sorted(_UNITS + _TENS + _ORDINALS, key=len, reverse=True))
_NUMBER = rf'(?:\d+|[ivxlcdm]+|(?:the\s+)?(?:{_WORD})(?:[- ](?:{_WORD}))?)'

# "Chapter 3", "CHAPTER IV.", "Letter 1", "Stave II: Title", "Chapter the First".
CHAPTER = re.compile(rf'^(?:chapter|letter|stave|adventure|canto|scene)\s+{_NUMBER}\b\.?\s*[:.\-—]?\s*(.*)$', re.I)
# "Book One", "PART II", "Volume 3" group chapters; on their own they hold no text.
CONTAINER = re.compile(rf'^(?:book|part|volume|act)\s+{_NUMBER}\b\.?\s*[:.\-—]?\s*(.*)$', re.I)
# "I. A SCANDAL IN BOHEMIA": an upper-case Roman numeral, a period, then a title.
TITLED = re.compile(r'^([IVXLCDM]+)\.\s+([A-Z].*)$')
# "XII." or "7" alone on its line (often a sub-section inside a story).
BARE = re.compile(r'^(?:[IVXLCDM]+|\d+)\.?$')

JUNK = re.compile(r'^\[(?:illustration|picture|image)[^\]]*\]?$|^(?:[*\-_=~.]\s*)+$'
                  r'|^(?:the end|finis|end of (?:the )?(?:book|volume).*)\.?$', re.I)
MIN_WORDS = 30          # Shorter "chapters" are contents entries or part dividers.
FALLBACK_SIZE = 30      # Paragraphs per section when a book has no headings at all.


def _kind(line):
    """Return 'chapter', 'container', 'titled', 'bare', or None for a heading line."""
    if CHAPTER.match(line):
        return 'chapter'
    if CONTAINER.match(line):
        return 'container'
    if TITLED.match(line) and len(line) <= 80:
        return 'titled'
    if BARE.match(line):
        return 'bare'
    return None


def _looks_like_title(block):
    """A one-line block right after "CHAPTER I." such as "Down the Rabbit-Hole"."""
    if '\n' in block or len(block) > 70 or block[-1] in '?!"\'”’,;':
        return False
    words = [w for w in re.findall(r"[A-Za-z][\w'’-]*", block) if len(w) > 3]
    return bool(words) and (block.isupper() or all(w[0].isupper() for w in words))


def clean_text(text):
    """Strip the Gutenberg licence and normalise line endings."""
    text = text.replace('\r\n', '\n').replace('\r', '\n').lstrip('﻿')
    start = START.search(text)
    if start:
        text = text[start.end():]
    end = END.search(text)
    if end:
        text = text[:end.start()]
    return text


def _blocks(text):
    """Blank-line-separated blocks, without junk, contents lists, or title pages."""
    out = []
    raws = re.split(r'\n\s*\n', text)
    for index, raw in enumerate(raws):
        lines = [line.strip() for line in raw.strip().splitlines() if line.strip()]
        if not lines:
            continue
        block = '\n'.join(lines)
        plain = ' '.join(re.sub(r'\[\s*(?:illustration|picture)\s*:?|[\[\]_*]', ' ', block, flags=re.I).split())
        if index > len(raws) / 2 and re.fullmatch(r"(?:the end|finis)[.!]?|transcriber[’']?s? notes?[.:]?", plain, re.I):
            break               # Publisher's adverts and notes often follow "THE END".
        if JUNK.match(block) or JUNK.match(lines[0]) and lines[0].startswith('['):
            continue
        if re.fullmatch(r'(?:table of )?contents\.?', lines[0], re.I):
            lines = lines[1:]   # "Contents" plus any entries in the same block
            if not lines:
                continue
        if len(lines) > 2 and sum(bool(_kind(re.sub(r'\s{2,}', ' ', line))) for line in lines) * 2 >= len(lines):
            continue            # A contents list: most lines are headings.
        out.append(block)
    return out


def _paragraph(block):
    text = ' '.join(block.splitlines())
    text = re.sub(r'(?<!\w)_(\S(?:.*?\S)?)_(?!\w)', r'\1', text)   # _italics_ markers
    return re.sub(r'\s{2,}', ' ', text).strip()


def parse_chapters(text):
    blocks = _blocks(clean_text(text))
    kinds = []
    for block in blocks:
        first = re.sub(r'\s{2,}', ' ', block.split('\n', 1)[0])
        short = block.count('\n') < 2 and len(block) <= 100
        kinds.append(_kind(first) if short else None)

    present = set(kinds)
    if present & {'chapter', 'titled'}:
        use = {'chapter', 'titled', 'container'}     # Bare "I." is then a sub-section.
    elif 'bare' in present:
        use = {'bare', 'container'}
    else:
        use = {'container'}

    chapters, current, i = [], None, 0
    while i < len(blocks):
        block, kind = blocks[i], kinds[i]
        if kind in use:
            heading = _paragraph(block).strip('[] ')
            match = CHAPTER.match(heading) or CONTAINER.match(heading)
            title = heading
            if (not match or not match.group(1)) and i + 1 < len(blocks) \
                    and kinds[i + 1] is None and _looks_like_title(blocks[i + 1]):
                joiner = ' ' if heading[-1] in '.:' else ' · '   # "CHAPTER I. Down…", "ACT I · THE NURSERY"
                title = f'{heading}{joiner}{_paragraph(blocks[i + 1])}'   # "CHAPTER I." + "Down the Rabbit-Hole"
                i += 1
            if current is not None and not current['paragraphs'] and current['container'] and kind != 'container':
                # "ACT V" followed straight by "SCENE 1": one chapter titled "ACT V · SCENE 1 …".
                title = f"{chapters.pop()['title']} · {title}"
            current = {'title': title, 'paragraphs': [], 'container': kind == 'container'}
            chapters.append(current)
        elif current is not None and kind != 'bare':   # skip leftover "I." sub-section marks
            current['paragraphs'].append(_paragraph(block))
        i += 1

    def words(chapter):
        return sum(len(p.split()) for p in chapter['paragraphs'])

    def key(chapter):   # "CHAPTER 1. Loomings." -> "CHAPTER 1"
        return ' '.join(re.findall(r'\w+', chapter['title'].upper())[:2])

    # A contents list made of separate heading lines shows up as a run of empty chapters
    # that starts over: "CHAPTER 1 … CHAPTER 135" then the real "CHAPTER 1". Keep the real run.
    for j in range(1, len(chapters)):
        if key(chapters[j]) == key(chapters[0]):
            if sum(words(c) < MIN_WORDS for c in chapters[:j]) * 2 > j:
                chapters = chapters[j:]
            break

    chapters = [c for c in chapters if sum(len(p.split()) for p in c['paragraphs']) >= MIN_WORDS]
    if not chapters:
        # No headings: split into even sections so the Spoiler Shield still has steps.
        paragraphs = [_paragraph(b) for b in blocks if not _kind(b)]
        paragraphs = [p for p in paragraphs if p]
        if not paragraphs:
            raise ValueError('No readable text was found in that file.')
        size = max(FALLBACK_SIZE, math.ceil(len(paragraphs) / 50))
        chapters = [{'title': f'Section {n + 1}', 'paragraphs': paragraphs[start:start + size]}
                    for n, start in enumerate(range(0, len(paragraphs), size))]
    return [{'number': n, 'title': c['title'], 'paragraphs': c['paragraphs']}
            for n, c in enumerate(chapters, 1)]


def outline(chapters):
    """What the store keeps per chapter; the paragraphs stay in the book's text file."""
    return [{'number': c['number'], 'title': c['title'], 'paragraph_count': len(c['paragraphs'])}
            for c in chapters]


def read_book_text(path):
    """Read a text file as UTF-8, falling back to Windows-1252 for older downloads."""
    from pathlib import Path
    data = Path(path).read_bytes()
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp1252', errors='replace')
