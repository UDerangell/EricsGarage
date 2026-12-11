#!/usr/bin/env python3
"""
transcript_to_markdown.py

Convert a raw transcript into a Markdown file with logical paragraph breaks.

Two modes (auto-detected, or forced with --mode):

  punctuated    The text has normal sentence punctuation. It is split into
                sentences, then grouped into paragraphs. Breaks prefer speaker
                turns (after short back-channel replies such as "Right." or
                "Yeah.") and transition openers ("But", "So", "Now", ...).

  unpunctuated  Auto-caption style text with no punctuation or capitalization.
                There are no sentence boundaries, so breaks are placed by
                topic shift (a TextTiling-style lexical cohesion score) and
                snapped to discourse cues ("so", "okay", "thank you", names),
                while avoiding breaks after dangling words ("the", "of", "and").

The wording is never changed. The only edit is that, in unpunctuated mode, the
first word of each paragraph is capitalized.

Usage:
    python transcript_to_markdown.py INPUT [-o OUTPUT] [--title TITLE]
                                     [--mode auto|punctuated|unpunctuated]
                                     [--min-words N] [--max-words N]
                                     [--target-words N]

Examples:
    python transcript_to_markdown.py RawTranscript.txt
    python transcript_to_markdown.py panel_vtt.md -o panel.md --title "Panel"
    python transcript_to_markdown.py talk.txt --mode unpunctuated --max-words 180

No third-party dependencies (Python 3.8+).
"""

import argparse
import math
import re
import sys
from collections import Counter
from pathlib import Path

# --------------------------------------------------------------------------
# Loading and cleaning
# --------------------------------------------------------------------------

# Matches caption/VTT-style markdown lines such as:  - **[00:02]** text...
TIMESTAMP_LINE = re.compile(r"^\s*[-*]?\s*\*{0,2}\[(\d{1,2}:\d{2}(?::\d{2})?)\]\*{0,2}\s*(.*)$")


def load_text(path):
    """Read the file and return (text, first_timestamp_or_None).

    Strips a leading '# Transcript' style heading and timestamp markers.
    Timestamps are dropped from the body; only the first is reported.
    """
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    first_ts = None
    chunks = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r"^#{1,6}\s", stripped):  # existing markdown heading
            continue
        m = TIMESTAMP_LINE.match(line)
        if m:
            first_ts = first_ts or m.group(1)
            chunks.append(m.group(2))
        else:
            chunks.append(stripped)
    text = re.sub(r"\s+", " ", " ".join(chunks)).strip()
    return text, first_ts


def detect_mode(text):
    """Return 'punctuated' if the text has regular sentence punctuation."""
    words = max(len(text.split()), 1)
    enders = len(re.findall(r"[.!?](?:\s|$)", text))
    uppers = len(re.findall(r"(?:^|[.!?]\s)[A-Z]", text))
    # Punctuated prose typically has >= 3 sentence enders per 100 words.
    if enders / words * 100 >= 3 and uppers >= enders * 0.5:
        return "punctuated"
    return "unpunctuated"


# --------------------------------------------------------------------------
# Mode 1: punctuated text
# --------------------------------------------------------------------------

ABBREVIATIONS = re.compile(r"\b(Dr|Mr|Mrs|Ms|Prof|Sr|Jr|vs|St|e\.g|i\.e|U\.S|No|etc)\.$")

TRANSITION_STARTS = (
    "But ", "So ", "Now ", "Okay", "Which ", "And so", "Let", "Here", "Think ",
    "Imagine", "Picture", "Consider", "Because ", "Well,", "Which brings",
    "Speaking", "Take ", "Look,", "Next", "Then ", "First", "Second", "Third",
    "Finally", "If you", "When ",
)


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])(?:[\"\u201d')\]]*)\s+(?=[\"\u201c'(]?[A-Z0-9])", text)
    merged = []
    for p in parts:
        if merged and ABBREVIATIONS.search(merged[-1]):
            merged[-1] += " " + p  # re-join splits after abbreviations
        else:
            merged.append(p)
    return merged


def paragraphs_punctuated(text, min_chars=450, soft_chars=650, hard_chars=1000):
    sents = split_sentences(text)

    def is_short(s):  # back-channel such as "Right." / "Yeah, exactly."
        return len(s.split()) <= 3

    paras, cur, size = [], [], 0
    for i, s in enumerate(sents):
        cur.append(s)
        size += len(s) + 1
        nxt = sents[i + 1] if i + 1 < len(sents) else ""
        brk = False
        if size >= min_chars:
            if is_short(s) and not is_short(nxt):
                brk = True  # likely speaker turn
            elif nxt.startswith(TRANSITION_STARTS) and size >= soft_chars:
                brk = True  # topic transition
            elif size >= hard_chars and s.endswith((".", "?", "!")) and not is_short(nxt):
                brk = True  # length cap
        if brk:
            paras.append(" ".join(cur))
            cur, size = [], 0
    if cur:
        paras.append(" ".join(cur))
    return paras


# --------------------------------------------------------------------------
# Mode 2: unpunctuated text (auto-captions)
# --------------------------------------------------------------------------

STOPWORDS = set(
    "the a an and or but of to in on for with is are was were be been it that "
    "this i you we they he she so um uh yeah like just not as at by from have "
    "has had do does did what which who how there their our your my me us them "
    "its if then than about can will would could should really very kind sort "
    "think know lot also one more some any all get got going go yes right okay "
    "well".split()
)

# Words that should not be the last word before a break (mid-clause).
DANGLING = set(
    "the a an of to in on for with and or but that is are was like as at by "
    "from if because so my our your their its this these those be i we you "
    "they it not sort kind just also um uh how what which who then than can "
    "will would could should have has do".split()
)

OPENERS = {"so", "okay", "alright", "now", "thank", "thanks", "great",
           "awesome", "cool", "yeah", "yes"}
CLOSERS = {"thanks", "you", "yeah", "yes", "right", "exactly", "great",
           "awesome", "cool", "okay", "absolutely"}
WEAK_STARTS = {"and", "of", "to", "that", "which", "is", "are", "but"}


def _vec(norm, a, b):
    return Counter(w for w in norm[a:b] if w and w not in STOPWORDS and len(w) > 2)


def _cos(u, v):
    dot = sum(u[k] * v[k] for k in u if k in v)
    nu = math.sqrt(sum(x * x for x in u.values()))
    nv = math.sqrt(sum(x * x for x in v.values()))
    return dot / (nu * nv) if nu and nv else 0.0


def paragraphs_unpunctuated(text, min_words=70, max_words=230, target_words=130,
                            window=60, speaker_names=None):
    words = text.split()
    n = len(words)
    norm = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in words]
    names = {s.lower() for s in (speaker_names or [])}

    # Cohesion score at each position: low = vocabulary changes = topic shift.
    cohesion = [1.0] * n
    for i in range(window, n - window):
        cohesion[i] = _cos(_vec(norm, i - window, i), _vec(norm, i, i + window))

    def cue_bonus(i):
        prev = norm[i - 1] if i else ""
        cur = norm[i]
        b = 0.0
        if cur in OPENERS:
            b += 0.12
        if prev in CLOSERS and cur != "you":
            b += 0.08
        if prev in CLOSERS and cur not in DANGLING:
            b += 0.10
        if cur in names:
            b += 0.10
        if prev in DANGLING:
            b -= 0.35
        if cur in WEAK_STARTS:
            b -= 0.20
        return b

    breaks, last = [0], 0
    while last < n - min_words:
        lo = last + min_words
        hi = min(last + max_words, n - 1)
        if hi >= n - min_words:  # remainder is short enough: finish
            break
        best, best_score = None, float("inf")
        for i in range(lo, hi + 1):
            score = cohesion[i] - cue_bonus(i) + 0.0008 * abs((i - last) - target_words)
            if score < best_score:
                best, best_score = i, score
        breaks.append(best)
        last = best
    breaks.append(n)

    paras = []
    for a, b in zip(breaks, breaks[1:]):
        p = " ".join(words[a:b])
        paras.append(p[0].upper() + p[1:])
    return paras


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def default_title(path):
    stem = Path(path).stem
    stem = re.sub(r"[_]+", " ", stem)
    return stem.strip() or "Transcript"


def build_markdown(paras, title, note=None):
    out = [f"# {title}", ""]
    if note:
        out += [f"*{note}*", ""]
    out.append("\n\n".join(paras))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Convert a raw transcript to Markdown with paragraph breaks.")
    ap.add_argument("input", help="Path to the raw transcript (.txt or .md)")
    ap.add_argument("-o", "--output", help="Output .md path (default: INPUT stem + .md)")
    ap.add_argument("--title", help="Document title (default: derived from filename)")
    ap.add_argument("--mode", choices=["auto", "punctuated", "unpunctuated"], default="auto")
    ap.add_argument("--min-words", type=int, default=70, help="Unpunctuated mode: minimum paragraph words")
    ap.add_argument("--max-words", type=int, default=230, help="Unpunctuated mode: maximum paragraph words")
    ap.add_argument("--target-words", type=int, default=130, help="Unpunctuated mode: preferred paragraph words")
    ap.add_argument("--min-chars", type=int, default=450, help="Punctuated mode: minimum paragraph characters")
    ap.add_argument("--speakers", help="Comma-separated speaker names to treat as likely paragraph starts")
    args = ap.parse_args(argv)

    text, first_ts = load_text(args.input)
    if not text:
        sys.exit("Input file is empty.")

    mode = detect_mode(text) if args.mode == "auto" else args.mode
    note = None
    if mode == "punctuated":
        paras = paragraphs_punctuated(text, min_chars=args.min_chars)
    else:
        speakers = [s.strip() for s in args.speakers.split(",")] if args.speakers else None
        paras = paragraphs_unpunctuated(
            text, args.min_words, args.max_words, args.target_words, speaker_names=speakers
        )
        note = "Auto-caption transcript, paragraph breaks placed automatically"
        if first_ts:
            note += f"; starts at [{first_ts}]"

    out_path = Path(args.output) if args.output else Path(args.input).with_suffix(".paragraphs.md")
    out_path.write_text(
        build_markdown(paras, args.title or default_title(args.input), note), encoding="utf-8"
    )

    lengths = [len(p.split()) for p in paras]
    print(f"Mode: {mode}")
    print(f"Wrote {out_path} ({len(paras)} paragraphs, "
          f"{min(lengths)}-{max(lengths)} words each, avg {sum(lengths)/len(lengths):.0f})")


if __name__ == "__main__":
    main()
