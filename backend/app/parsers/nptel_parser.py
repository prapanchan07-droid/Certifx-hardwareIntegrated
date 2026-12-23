"""NPTEL certificate parsing and internal-consistency checks (pure functions).

Layout (single page): "This certificate is awarded to <NAME> for successfully
completing the course <COURSE> with a consolidated score of <N>%", an
Online-Assignments x/25 and Proctored-Exam y/75 box, the session ("Jul-Oct
2025"), the institute band, and a footer with "Roll No: NPTEL25HS159S458604129"
and the verification QR.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

# NPTEL + 2-digit year + course code + "S" + digits. Tesseract often reads the
# separator S as 5, so [S5] is accepted and the result is rewritten with S.
# The course code starts with a letter, but OCR often reads C as 6 (O as 0, I as 1) there.
_ROLL_RE = re.compile(r"(?:NPTEL|NOC)\s?(\d{2})\s?([A-Z601][A-Z]{1,3}\s?\d{1,4})\s?[S5]\s?(\d{6,12})")
_CODE_LEAD_FIX = {"6": "C", "0": "O", "1": "I"}
_MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
_SESSION_RE = re.compile(
    r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\s*[-–—]\s*"
    r"(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\s*[,.]?\s*(20\d{2})\b"
)
NPTEL_DOMAINS = ["nptel.ac.in"]


def normalize_roll(raw: Optional[str]) -> Optional[str]:
    """Canonical roll number (NPTEL25HS159S458604129) or None if it isn't one.
    The portal's NOC<YY>... spelling is rewritten to NPTEL<YY>..."""
    roll, _ = extract_roll_with_raw(raw)
    return roll


def extract_roll_with_raw(raw: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Return (canonical_roll, raw_matched_string) or (None, None)."""
    if not raw:
        return None, None
    cleaned = re.sub(r"[^A-Z0-9 ]", "", raw.upper())
    m = _ROLL_RE.search(cleaned)
    if not m:
        return None, None
    year, code, serial = m.group(1), m.group(2).replace(" ", ""), m.group(3)
    code = _CODE_LEAD_FIX.get(code[0], code[0]) + code[1:]
    raw_match = re.sub(r"\s+", " ", m.group(0)).strip()
    return "NPTEL%s%sS%s" % (year, code, serial), raw_match


_ROLL_PARTS_RE = re.compile(r"^NPTEL(\d{2})([A-Z0-9]{1,6})S(\d{6,12})$")
_CODE_CONFUSABLES = str.maketrans({"G": "C", "6": "C", "0": "O", "1": "I", "L": "I", "5": "S"})


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        for j, cb in enumerate(b, 1):
            curr.append(min(
                prev[j] + 1,
                curr[j - 1] + 1,
                prev[j - 1] + (ca != cb),
            ))
        prev = curr
    return prev[-1]


def compare_rolls(
    uploaded: Optional[str],
    portal: Optional[str],
    qr_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Compare uploaded vs portal NPTEL roll numbers with OCR-noise awareness.

    Forgives confusable-character misreads (G/C/6, etc.) and single-char OCR
    insertions/deletions (e.g., CGS95 vs CS95) *only inside the course-code
    segment* when year and serial digits match exactly and the QR URL does not
    embed a conflicting roll number.
    """
    ru, rp = normalize_roll(uploaded), normalize_roll(portal)
    if not (ru and rp):
        return {
            "status": "UNREADABLE",
            "match": None,
            "noise": False,
            "reason": "MISSING",
            "flags": [],
        }

    # Check QR-embedded roll prefix conflict against portal roll first.
    qr_prefix = parse_qr_url(qr_url).get("roll_prefix") if qr_url else None
    if qr_prefix and not (qr_prefix.startswith(rp) or rp.startswith(qr_prefix)):
        return {
            "status": "MISMATCH",
            "match": False,
            "noise": False,
            "reason": "QR_CONFLICT",
            "flags": [],
        }

    if ru == rp or rp.startswith(ru) or ru.startswith(rp):
        return {
            "status": "MATCH",
            "match": True,
            "noise": False,
            "reason": "EXACT",
            "flags": [],
        }

    mu, mp = _ROLL_PARTS_RE.match(ru), _ROLL_PARTS_RE.match(rp)
    if mu and mp:
        yu, cu, su = mu.groups()
        yp, cp, sp = mp.groups()
        serial_ok = (su == sp or sp.startswith(su) or su.startswith(sp))
        if yu == yp and serial_ok:
            if cu.translate(_CODE_CONFUSABLES) == cp.translate(_CODE_CONFUSABLES):
                return {
                    "status": "NEAR_MATCH",
                    "match": True,
                    "noise": True,
                    "reason": "OCR_CONFUSABLE",
                    "flags": ["roll_no_ocr_noise"],
                }
            if _levenshtein(cu, cp) == 1:
                return {
                    "status": "NEAR_MATCH",
                    "match": True,
                    "noise": True,
                    "reason": "OCR_SINGLE_CHAR",
                    "flags": ["roll_no_ocr_noise"],
                }

    return {
        "status": "MISMATCH",
        "match": False,
        "noise": False,
        "reason": "DIFFERS",
        "flags": [],
    }


def roll_year(roll: Optional[str]) -> Optional[int]:
    m = re.match(r"NPTEL(\d{2})", roll or "")
    return 2000 + int(m.group(1)) if m else None


_VALID_SESSION_STARTS = ("JAN", "FEB", "JUL", "AUG")
_MAX_SESSION_SPAN = 5


def parse_session(text: str, valid_starts: Tuple[str, ...] = _VALID_SESSION_STARTS) -> Optional[Dict[str, Any]]:
    m = _SESSION_RE.search(text.upper())
    if not m:
        return None
    start, end, year = _MONTHS.index(m.group(1)), _MONTHS.index(m.group(2)), int(m.group(3))
    span = end - start
    # Real sessions are Jan-Apr and Jul-Oct/Dec style: within one half-year.
    valid = 0 < span <= _MAX_SESSION_SPAN and m.group(1) in valid_starts
    return {"label": "%s-%s %d" % (m.group(1).title(), m.group(2).title(), year),
            "year": year, "valid": valid}


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,:&()'/-]", " ", line)).strip()


def _lines(text: str) -> List[str]:
    return [l for l in (_clean_line(x) for x in text.splitlines()) if l]


def _between(lines: List[str], start_re: str, end_re: str, max_lines: int = 3) -> List[str]:
    out: List[str] = []
    on = False
    for line in lines:
        if on:
            if re.search(end_re, line, re.I):
                break
            out.append(line)
            if len(out) >= max_lines:
                break
        elif re.search(start_re, line, re.I):
            on = True
    return out


_NAME_STOPWORDS = {"OF", "AND", "FOR", "THE", "IN", "TO", "WITH", "USING", "ON", "BY"}
_AWARDED_RE = re.compile(r"awarded\s+to|certify\s+that", re.I)
_COMPLETING_RE = re.compile(r"comp\s*leting\s+the\s+course|successfully\s+comp", re.I)
_SCORE_MARKER_RE = re.compile(r"consolidated|score\s*of|online\s+assignments|total\s+number", re.I)
# Header/footer phrases that are never part of a course title.
_BOILERPLATE_RE = re.compile(
    r"NPTEL\s+ONLINE|ONLINE\s+CERTIFICATION|Funded\s+by|Govt\.?\s+of\s+India|Skill\s+India|"
    r"certificate\s+is\s+awarded|successfully|awarded\s+to|consolidated|score\s*of|"
    r"total\s+number|candidates|online\s+assignments|proctored|week\s+course|credits|roll\s+no|"
    r"to\s+verify|swayam|coordinator|prof\.?\s", re.I)
_MAX_TITLE_CHARS = 120


_NAME_BADGE_NOISE_TOKENS = {
    "CN", "CM", "CW", "EL", "ELITE", "NPTEL", "NOC", "SWAYAM", "CERTIFIED",
    "SILVER", "GOLD", "TOPPER", "TM",
}


def trim_name_edge_noise(raw: Optional[str]) -> Tuple[Optional[str], List[str]]:
    """Trim certificate-badge / ribbon OCR bleed tokens from name edges.

    Preserves dotted initials (R. K. SHARMA) and trailing single-letter
    initials (VIDUSHA L S, RITHIKA S). Returns (cleaned_name, warning_flags).
    """
    if not raw:
        return None, []
    tokens = [t for t in re.findall(r"[A-Za-z.]+", str(raw)) if t.isupper()]
    flags: List[str] = []

    while len(tokens) > 1:
        head = tokens[0]
        bare = head.strip(".")
        if len(head) == 1:
            tokens.pop(0)
            if "name_ocr_prefix_trimmed" not in flags:
                flags.append("name_ocr_prefix_trimmed")
            continue
        if bare in _NAME_BADGE_NOISE_TOKENS:
            tokens.pop(0)
            if "name_ocr_prefix_trimmed" not in flags:
                flags.append("name_ocr_prefix_trimmed")
            continue
        break

    while len(tokens) > 1:
        tail = tokens[-1]
        bare = tail.strip(".")
        if bare in _NAME_BADGE_NOISE_TOKENS:
            tokens.pop()
            if "name_ocr_suffix_trimmed" not in flags:
                flags.append("name_ocr_suffix_trimmed")
            continue
        break

    name = " ".join(tokens).strip()
    return (name or None), flags


def clean_name(raw: str) -> Optional[str]:
    """Drop OCR debris around the printed (upper-case) name: symbols, lower-case
    fragments, badge/ribbon bleed tokens and a stray leading single letter.
    Initials with spaces or dots (VIDUSHA L S, R. K. SHARMA) are kept."""
    name, _ = trim_name_edge_noise(raw)
    return name


def _plausible_name(raw: str) -> Optional[str]:
    """clean_name() plus sanity limits, so photo debris ("FR", "la") and an
    upper-case course title are not accepted as a person's name."""
    if _BOILERPLATE_RE.search(raw):
        return None
    name = clean_name(raw)
    if not name:
        return None
    tokens = name.split()
    letters = re.sub(r"[^A-Z]", "", name)
    if (len(tokens) > 6 or len(letters) < 4 or max(len(re.sub(r"[^A-Z]", "", t)) for t in tokens) < 3
            or any(t.strip(".") in _NAME_STOPWORDS for t in tokens)):
        return None
    return name


def _title_lines(lines: List[str], start: int, end: int) -> List[str]:
    parts: List[str] = []
    for line in lines[start:end]:
        letters = re.sub(r"[^A-Za-z]", "", line)
        if len(letters) < 4 or _BOILERPLATE_RE.search(line) or _AWARDED_RE.search(line):
            continue
        parts.append(line)
        if len(parts) >= 3:
            break
    return parts


_EDGE_OCR_NOISE_WORDS = {"WOK", "ED", "EY", "EE", "AE", "OE", "SWAYAM", "SWAYAIM", "SWAYALIN"}
_KEEP_TRAILING_DIGIT_AFTER = {"PART", "PHASE", "MODULE", "LEVEL", "VOL", "VOLUME", "UNIT", "STAGE", "VERSION", "TIER", "TRACK"}


def _trim_course_title(title: Optional[str]) -> Optional[str]:
    """Trim stray OCR edge debris (e.g. 'Wok', lone '2', leading/trailing
    boilerplate phrases) without mangling valid numbered titles."""
    if not title:
        return None
    cleaned = re.sub(r"\s+", " ", title).strip(" .,-:|~")
    cleaned = re.sub(
        r"^(?:for\s+successfully\s+completing\s+the\s+course|completing\s+the\s+course)\s+",
        "",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(
        r"\s+(?:with\s+a\s+consolidated\s+score.*)$",
        "",
        cleaned,
        flags=re.I,
    )
    tokens = cleaned.split()
    while tokens:
        last = tokens[-1].strip(".,:;~|")
        upper_last = last.upper()
        if not last:
            tokens.pop()
            continue
        if upper_last in _EDGE_OCR_NOISE_WORDS:
            tokens.pop()
            continue
        if len(tokens) >= 2 and re.fullmatch(r"\d", last):
            prev = tokens[-2].strip(".,:;").upper()
            if prev not in _KEEP_TRAILING_DIGIT_AFTER:
                tokens.pop()
                continue
        if len(tokens) >= 2 and len(last) == 1 and not last.isalnum():
            tokens.pop()
            continue
        break
    out = " ".join(tokens).strip(" .,-:|~")
    return out or None


def extract_awardee_and_course_with_raw(
    lines: List[str],
) -> Tuple[Optional[str], Optional[str], Optional[str], List[str]]:
    """Name (normalized + raw), course title, and trim flags from the labelled body."""
    awarded = next((i for i, l in enumerate(lines) if _AWARDED_RE.search(l)), None)
    complete = next((i for i, l in enumerate(lines)
                     if _COMPLETING_RE.search(l) and (awarded is None or i >= awarded)), None)
    begin = complete if complete is not None else (awarded if awarded is not None else 0)
    score = next((i for i in range(begin + 1 if complete is not None or awarded is not None else 0, len(lines))
                  if _SCORE_MARKER_RE.search(lines[i])), None)

    name, name_raw, name_flags, name_idx = None, None, [], None
    if awarded is not None:
        limit = complete if (complete is not None and complete > awarded) else (
            score if score is not None else awarded + 4)
        tail = _AWARDED_RE.split(lines[awarded], maxsplit=1)[-1]
        for k, candidate in enumerate([tail] + lines[awarded + 1:limit][:3]):
            parsed_name = _plausible_name(candidate)
            if parsed_name:
                name = parsed_name
                name_raw = _clean_line(candidate)
                _, name_flags = trim_name_edge_noise(candidate)
                name_idx = awarded + k
                break

    start = complete if complete is not None else (name_idx if name_idx is not None else awarded)
    if start is None:
        return name, None, name_raw, name_flags
    end = score if (score is not None and score > start) else start + 4
    parts: List[str] = []
    if complete is not None:  # the title can follow "the course" on the same line
        rest = re.split(r"the\s+course", lines[complete], maxsplit=1, flags=re.I)[-1]
        if len(re.sub(r"[^A-Za-z]", "", rest)) >= 6 and not _BOILERPLATE_RE.search(rest) \
                and _COMPLETING_RE.split(lines[complete])[-1] is not lines[complete]:
            parts.append(rest.strip())
    parts += _title_lines(lines, start + 1, end)
    title = _trim_course_title(" ".join(parts))
    if not title or len(title) > _MAX_TITLE_CHARS or _BOILERPLATE_RE.search(title) \
            or len(re.findall(r"[A-Za-z]", title)) < 0.6 * len(title.replace(" ", "")):
        title = None
    return name, title, name_raw, name_flags


def extract_awardee_and_course(lines: List[str]) -> Tuple[Optional[str], Optional[str]]:
    """Name and course title from the labelled body, bounded by its markers."""
    name, title, _, _ = extract_awardee_and_course_with_raw(lines)
    return name, title


_HEADER_WORDS = re.compile(
    r"CERTIF|NPTEL|ONLINE|COURSE|WEEK|FUNDED|ELITE|SILVER|GOLD|TOPPER|AWARDED|"
    r"INSTITUTE|UNIVERSITY|SWAYAM|SKILL|COORDINATOR|PROF|CREDITS|ROLL|VERIFY", re.I)
_WEEK_RE = re.compile(r"\(\s*\d+\s*week\s*course\s*\)", re.I)
_SCORES_RE = re.compile(r"\d{1,2}(?:\.\d{1,2})?\s*/\s*25\b")


def _bare_line_fallback(lines: List[str], out: Dict[str, Any]) -> None:
    """Two official unlabelled PDF text-layer layouts exist:

    1. Classic archive layout (`(N week course)` precedes scores):
        ... (12 week course) / <wrapped course title> / <NAME> /
        <a>/25 <b>/75 / <consolidated score> / <candidates> / <roll no>

    2. Newer `/verify/NOC-.../certificate.pdf` layout (`<score>%` precedes scores):
        <NAME> / <wrapped course title> / <score>% / <a>/25 <b>/75 /
        <candidates> / <SESSION> / (<N> week course) / ... <roll no>

    Anchored on the "<a>/25 <b>/75" line; only fills fields still missing."""
    anchor = next((i for i, l in enumerate(lines) if _SCORES_RE.search(l) and "/75" in l.replace(" ", "")), None)
    if anchor is None:
        return

    # Course block: check for classic "(N week course)" / credits line before anchor.
    start = max((i for i in range(anchor) if _WEEK_RE.search(lines[i])
                 or re.search(r"credits\s+recommended", lines[i], re.I)), default=-1)
    if start >= 0:
        if out.get("total_marks") is None and anchor + 1 < len(lines):
            m = re.fullmatch(r"(\d{1,3})\s*%?", lines[anchor + 1])
            if m and int(m.group(1)) <= 100:
                out["total_marks"] = int(m.group(1))
                if out.get("candidates_in_course") is None and anchor + 2 < len(lines):
                    n = re.fullmatch(r"\d{1,7}", lines[anchor + 2])
                    if n:
                        out["candidates_in_course"] = int(n.group(0))

        block = [l for l in lines[start + 1:anchor]
                 if not parse_session(l) and not _WEEK_RE.search(l) and not _BOILERPLATE_RE.search(l)]
        name_line = None
        if block:
            candidate = clean_name(block[-1])
            looks_like_name = (candidate and candidate == _clean_line(block[-1]).strip()
                               and not _HEADER_WORDS.search(block[-1]))
            if looks_like_name and (len(block) > 1 or out.get("course_title")):
                name_line = candidate
                block = block[:-1]
            elif looks_like_name and len(block) == 1 and not out.get("candidate_name") \
                    and len(block[0].split()) <= 5:
                name_line, block = candidate, []
        if not out.get("candidate_name") and name_line:
            out["candidate_name"] = name_line
        if not out.get("course_title") and block:
            out["course_title"] = _trim_course_title(" ".join(block))
        return

    # Newer /verify/NOC-.../certificate.pdf layout: <score>% is right above anchor,
    # <NAME> followed by <COURSE TITLE> are above <score>%, and (N week course) follows anchor.
    has_trailing_week = any(_WEEK_RE.search(l) for l in lines[anchor + 1:])
    if not has_trailing_week or anchor < 2:
        return
    score_m = re.fullmatch(r"(\d{1,3})\s*%?", lines[anchor - 1])
    if not score_m or int(score_m.group(1)) > 100:
        return
    if out.get("total_marks") is None:
        out["total_marks"] = int(score_m.group(1))
    if out.get("candidates_in_course") is None and anchor + 1 < len(lines):
        cand_m = re.fullmatch(r"\d{1,7}", lines[anchor + 1])
        if cand_m:
            out["candidates_in_course"] = int(cand_m.group(0))

    header_block = [
        l for l in lines[:anchor - 1]
        if not parse_session(l) and not _WEEK_RE.search(l) and not _BOILERPLATE_RE.search(l)
    ]
    if not header_block:
        return
    first_clean = clean_name(header_block[0])
    if (first_clean and first_clean == _clean_line(header_block[0]).strip()
            and not _HEADER_WORDS.search(header_block[0]) and len(header_block[0].split()) <= 6):
        if not out.get("candidate_name"):
            out["candidate_name"] = first_clean
        title_lines = header_block[1:]
    else:
        title_lines = header_block
    if not out.get("course_title") and title_lines:
        out["course_title"] = _trim_course_title(" ".join(title_lines))


def parse(text: str, footer_text: str = "") -> Dict[str, Any]:
    """Fields from the page OCR; `footer_text` is a separate OCR of the
    white-on-red footer band, where the roll number lives."""
    lines = _lines(text)
    flat = " ".join(lines)

    name, course, name_raw, name_flags = extract_awardee_and_course_with_raw(lines)

    score = None
    m = re.search(r"score\s*of\s*(\d{1,3})(?:\.\d+)?\s*%?", flat, re.I)
    if m:
        score = int(m.group(1))

    assignments = exam = None
    m = re.search(r"(\d{1,2}(?:\.\d{1,2})?)\s*/\s*25\b", flat)
    if m:
        assignments = float(m.group(1))
    m = re.search(r"(\d{1,2}(?:\.\d{1,2})?)\s*/\s*75\b", flat)
    if m:
        exam = float(m.group(1))

    credits = None
    m = re.search(r"credits\s+recommended\s*:?\s*(\d(?:\s*or\s*\d)?)",
                  flat + " " + " ".join(_lines(footer_text)), re.I)
    if m:
        credits = re.sub(r"\s+", " ", m.group(1))

    institution = None
    m = re.search(r"(Indian\s+Institute\s+of\s+(?:Technology|Science|Information\s+Technology)"
                  r"(?:\s+[A-Z][a-z]+)?|[A-Z][a-z]+\s+University)", flat)
    if m:
        institution = re.sub(r"\s+", " ", m.group(1)).strip()

    candidates = None
    m = re.search(r"candidates\s+(?:certified|registered)\s+in\s+this\s+course\s*:?\s*(\d+)", flat, re.I)
    if m:
        candidates = int(m.group(1))

    roll, roll_raw = extract_roll_with_raw(footer_text)
    if not roll:
        roll, roll_raw = extract_roll_with_raw(text)
    session = parse_session(text)
    result = {
        "candidate_name": name,
        "candidate_name_raw": name_raw or name,
        "name_warnings": name_flags,
        "course_title": course,
        "roll_no": roll,
        "roll_no_raw": roll_raw or roll,
        "session": session["label"] if session else None,
        "session_year": session["year"] if session else None,
        "session_valid": session["valid"] if session else None,
        "total_marks": score,  # consolidated score, %
        "assignment_score": assignments,
        "exam_score": exam,
        "credits": credits,
        "institution": institution,
        "candidates_in_course": candidates,
        "reg_no": None,
    }
    labelled = bool(_AWARDED_RE.search(flat) or _COMPLETING_RE.search(flat))
    if not labelled and not (result["candidate_name"] and result["course_title"]
                             and result["total_marks"] is not None
                             and result["candidates_in_course"] is not None):
        _bare_line_fallback(lines, result)
    return result


# -- QR / URL ------------------------------------------------------------

def parse_qr_url(url: Optional[str]) -> Dict[str, Optional[str]]:
    """Known verification URL shapes on nptel.ac.in:
       /noc/E_Certificate/<ROLL><digits>   roll number embedded, spelled
                                           NPTEL25HS159S... or NOC26CS89S...
       /verify/NOC-XXXX-XXXX-XXXXX         opaque code
    `roll_prefix` is always normalised to the NPTEL spelling and still has the
    portal's extra trailing digits, so compare it with startswith()."""
    out = {"kind": None, "roll_prefix": None, "code": None}
    try:
        path = urlparse(url or "").path
    except ValueError:
        return out
    m = re.search(r"/E_Certificate/((?:NPTEL|NOC)(\d{2})([A-Z]{2,4}\d{1,4})S(\d{6,}))", path, re.I)
    if m:
        out.update(kind="e_certificate",
                   roll_prefix="NPTEL%s%sS%s" % (m.group(2), m.group(3).upper(), m.group(4)))
        return out
    m = re.search(r"/verify/(NOC-[A-Z0-9-]{8,30})", path, re.I)
    if m:
        out.update(kind="verify_code", code=m.group(1).upper())
    return out


# -- consistency checks --------------------------------------------------

def check_fields(fields: Dict[str, Any], qr_url: Optional[str] = None) -> Dict[str, Optional[bool]]:
    """True = consistent, False = contradiction, None = could not be checked."""
    checks: Dict[str, Optional[bool]] = {}
    roll = fields.get("roll_no")
    checks["roll_format"] = bool(roll) if roll or fields.get("_roll_seen") else None

    ry, sy = roll_year(roll), fields.get("session_year")
    checks["roll_matches_session_year"] = (ry == sy) if ry and sy else None
    checks["session_is_valid"] = fields.get("session_valid")

    a, e, s = fields.get("assignment_score"), fields.get("exam_score"), fields.get("total_marks")
    ranges_ok = None
    if a is not None and e is not None:
        ranges_ok = 0 <= a <= 25 and 0 <= e <= 75
    checks["score_ranges"] = ranges_ok
    if a is not None and e is not None and s is not None:
        checks["score_adds_up"] = abs((a + e) - s) <= 2.0
    else:
        checks["score_adds_up"] = None

    qr = parse_qr_url(qr_url)
    if qr["roll_prefix"] and roll:
        # the URL appends extra digits after the roll number
        checks["qr_matches_roll"] = qr["roll_prefix"].startswith(roll)
    else:
        checks["qr_matches_roll"] = None
    return checks


# -- comparison with the portal's own copy --------------------------------

def _norm(text: Optional[str]) -> str:
    return re.sub(r"[^A-Z0-9 ]", "", (text or "").upper()).strip()


def _ratio(a: str, b: str) -> float:
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a, b).ratio()


def _similar(a: Optional[str], b: Optional[str], threshold: float) -> Optional[bool]:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return None
    return na == nb or _ratio(na, nb) >= threshold


# OCR confuses l/I/1 and O/0; folded on both sides for title comparison only.
_FOLD = {ord("L"): "I", ord("1"): "I", ord("0"): "O"}
_TITLE_BOILER_VOCAB = {
    "CERTIFICATE", "AWARDED", "SUCCESSFULLY", "COMPLETING", "COURSE", "CONSOLIDATED", "SCORE", "TOTAL",
    "NUMBER", "CANDIDATES", "NPTEL", "ONLINE", "CERTIFICATION", "ELITE", "SILVER", "GOLD", "WEEK",
    "ASSIGNMENTS", "PROCTORED", "EXAM", "FUNDED", "INDIA", "SKILL", "MOE", "GOVT", "FOR", "THE", "OF",
    "WITH", "THIS", "TO", "IS", "CERTIFIED", "REGISTERED", "IN", "THIS",
}
_TITLE_BOILER_VOCAB = {w.translate(_FOLD) for w in _TITLE_BOILER_VOCAB}  # tokens are compared folded


def _title_tokens(text: Optional[str]) -> List[str]:
    t = (text or "").upper().replace("&", " AND ")
    return re.sub(r"[^A-Z0-9 ]", " ", t).translate(_FOLD).split()


def looks_noisy_title(title: Optional[str]) -> bool:
    """A captured 'title' that is really a chunk of the certificate body."""
    if not title:
        return False
    letters = len(re.findall(r"[A-Za-z]", title))
    return (len(title) > _MAX_TITLE_CHARS or bool(_BOILERPLATE_RE.search(title))
            or letters < 0.6 * len(title.replace(" ", "")) or title.count(".") > 2)


def title_match(uploaded: Optional[str], portal: Optional[str]) -> Optional[bool]:
    """None = not comparable (missing, or the OCR capture is noise).
    True when the token sets agree after folding punctuation, colons, wrapping
    and OCR character drift; also when the OCR box was a little WIDER than the
    title (extra tokens that are boilerplate, digits or <=3 characters) or a
    little narrower (<=20% of the title's tokens missing). A different course
    ("Data Structures" vs "Data Structures and Algorithms") stays False."""
    if not uploaded or not portal:
        return None
    ta, tb = _title_tokens(uploaded), _title_tokens(portal)
    if not ta or not tb:
        return None
    sa, sb = set(ta), set(tb)
    if sa == sb:
        return True
    noisy = looks_noisy_title(uploaded)

    def present(tok, bag):
        return tok in bag or any(len(tok) >= 4 and len(u) >= 4 and _ratio(tok, u) >= 0.85 for u in bag)

    missing = [t for t in sb if not present(t, sa)]
    extras = [t for t in sa if not present(t, sb)]
    tolerable = all(len(t) <= 3 or t.isdigit() or t in _TITLE_BOILER_VOCAB for t in extras)
    if tolerable and len(extras) <= 8 and len(missing) <= int(0.2 * len(sb)):
        return True
    if noisy:  # a chunk of the certificate body: say "not comparable", never "differs"
        return None
    return _ratio(" ".join(ta), " ".join(tb)) >= 0.9


def normalize_name_tokens(name: Optional[str]) -> List[str]:
    """Uppercase alpha tokens with periods/punctuation normalized away."""
    if not name:
        return []
    cleaned = re.sub(r"[.,\-]", " ", str(name).upper())
    cleaned = re.sub(r"[^A-Z\s]", " ", cleaned)
    return [t for t in cleaned.split() if t]


def compare_names(uploaded: Optional[str], portal: Optional[str]) -> Dict[str, Any]:
    """Token-aware name comparison supporting Indian initial formatting,
    token-order variants, and 1-2 short OCR/badge noise tokens at the edges."""
    if not uploaded or not portal:
        return {
            "status": "UNREADABLE",
            "match": None,
            "noise": False,
            "reason": "MISSING",
            "flags": [],
        }

    raw_tokens_u = normalize_name_tokens(uploaded)
    raw_tokens_p = normalize_name_tokens(portal)
    ju = "".join(raw_tokens_u)
    jp = "".join(raw_tokens_p)
    if not ju or not jp:
        return {
            "status": "UNREADABLE",
            "match": None,
            "noise": False,
            "reason": "MISSING",
            "flags": [],
        }

    # Exact match ignoring spacing/dots (VIDUSHA L S == VIDUSHA LS)
    if ju == jp:
        return {
            "status": "MATCH",
            "match": True,
            "noise": False,
            "reason": "EXACT",
            "flags": [],
        }

    # Token-order variant match (e.g. "S RITHIKA" == "RITHIKA S")
    if sorted(raw_tokens_u) == sorted(raw_tokens_p):
        return {
            "status": "MATCH",
            "match": True,
            "noise": False,
            "reason": "TOKEN_ORDER",
            "flags": [],
        }

    # Strip known ribbon/badge/OCR bleed tokens from uploaded edges
    trimmed_u, trim_flags = trim_name_edge_noise(uploaded)
    tu = normalize_name_tokens(trimmed_u)
    jtu = "".join(tu)
    if jtu and (jtu == jp or sorted(tu) == sorted(raw_tokens_p)):
        reason = "OCR_PREFIX" if "name_ocr_prefix_trimmed" in trim_flags else "OCR_SUFFIX"
        return {
            "status": "NEAR_MATCH",
            "match": True,
            "noise": True,
            "reason": reason,
            "flags": trim_flags or ["candidate_name_ocr_noise"],
        }

    # Portal tokens subset of uploaded tokens with only 1-2 extra short noise tokens
    # (rejects real extra names like "SHARMA VIDUSHA L S ANAND")
    if tu and raw_tokens_p and len(tu) > len(raw_tokens_p):
        remaining = list(tu)
        matched_all = True
        for p_tok in raw_tokens_p:
            if p_tok in remaining:
                remaining.remove(p_tok)
            else:
                matched_all = False
                break
        if matched_all and 1 <= len(remaining) <= 2 and (
            all(tok in _NAME_BADGE_NOISE_TOKENS for tok in remaining)
            or (all(len(tok) <= 2 for tok in remaining) and sum(len(tok) for tok in remaining) <= 2)
        ):
            is_prefix = tu[0] in remaining
            flags = ["name_ocr_prefix_trimmed"] if is_prefix else ["candidate_name_ocr_noise"]
            return {
                "status": "NEAR_MATCH",
                "match": True,
                "noise": True,
                "reason": "OCR_PREFIX" if is_prefix else "TOKEN_SUBSET",
                "flags": flags,
            }

    # <=2 extra/missing characters at either end (e.g. "VIDUSHA L S LF" vs "VIDUSHA L S")
    short, long_ = sorted((ju, jp), key=len)
    if len(long_) - len(short) <= 2 and (long_.startswith(short) or long_.endswith(short)):
        reason = "OCR_PREFIX" if long_.endswith(short) else "OCR_SUFFIX"
        flags = ["name_ocr_prefix_trimmed"] if reason == "OCR_PREFIX" else ["candidate_name_ocr_noise"]
        return {
            "status": "NEAR_MATCH",
            "match": True,
            "noise": True,
            "reason": reason,
            "flags": flags,
        }

    # Very high same-length similarity
    if len(ju) == len(jp) and _ratio(ju, jp) >= 0.92:
        return {
            "status": "MATCH",
            "match": True,
            "noise": False,
            "reason": "FUZZY",
            "flags": [],
        }

    return {
        "status": "MISMATCH",
        "match": False,
        "noise": False,
        "reason": "DIFFERS",
        "flags": [],
    }


def name_match(uploaded: Optional[str], portal: Optional[str]) -> Tuple[Optional[bool], bool]:
    """(match, ocr_noise). Delegates to token-aware compare_names()."""
    res = compare_names(uploaded, portal)
    return res["match"], res["noise"]


CORE_CHECKS = ("roll_no_match", "candidate_name_match", "total_marks_match")


def compare_with_portal(
    uploaded: Dict[str, Any],
    portal: Dict[str, Any],
    qr_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Per-field comparison of the uploaded certificate (OCR) against the copy
    served from the QR link. None = a side was unreadable (or the OCR capture
    was noise), so not compared. `notes` lists reviewable OCR-quality issues."""
    checks: Dict[str, Optional[bool]] = {}
    notes: List[str] = []

    roll_cmp = compare_rolls(uploaded.get("roll_no"), portal.get("roll_no"), qr_url=qr_url)
    mu, mp = uploaded.get("total_marks"), portal.get("total_marks")
    checks["total_marks_match"] = None if mu is None or mp is None else int(mu) == int(mp)

    course = title_match(uploaded.get("course_title"), portal.get("course_title"))
    if course is None and looks_noisy_title(uploaded.get("course_title")):
        notes.append("course_title_ocr_noisy")
    checks["course_title_match"] = course

    name_cmp = compare_names(uploaded.get("candidate_name"), portal.get("candidate_name"))
    name_ok, name_noise = name_cmp["match"], name_cmp["noise"]

    # Roll near-match (confusable or 1-char course-code OCR slip) is accepted
    # only when marks and course/name corroborate it and QR does not conflict.
    roll_ok = roll_cmp["match"]
    if roll_cmp["noise"]:
        corroborated = (
            checks["total_marks_match"] is True
            and course is not False
            and (course is True or name_ok is True)
        )
        if corroborated:
            for flag in roll_cmp["flags"]:
                if flag not in notes:
                    notes.append(flag)
        else:
            roll_ok = False
    checks["roll_no_match"] = roll_ok

    if name_noise:
        if checks["roll_no_match"] is True and checks["total_marks_match"] is True:
            notes.append("candidate_name_ocr_noise")
            for flag in name_cmp["flags"]:
                if flag not in notes:
                    notes.append(flag)
        else:
            name_ok = False  # prefix/tail noise is only forgiven when roll number and score agree
    checks["candidate_name_match"] = name_ok

    inst = _similar(uploaded.get("institution"), portal.get("institution"), 0.8)
    if inst:
        # "Indian Institute of Technology <place>" differs only in the last word
        last = lambda t: (_norm(t).split() or [""])[-1]  # noqa: E731
        inst = last(uploaded.get("institution")) == last(portal.get("institution")) or \
            _similar(last(uploaded.get("institution")), last(portal.get("institution")), 0.85)
    checks["institution_match"] = inst

    ordered = {k: checks[k] for k in ("roll_no_match", "candidate_name_match", "course_title_match",
                                       "total_marks_match", "institution_match")}
    compared = [v for v in ordered.values() if v is not None]
    score = round(100 * sum(compared) / len(compared)) if compared else 0
    return {
        "score": score,
        "checks": ordered,
        "notes": notes,
        "name_status": name_cmp["status"],
        "name_reason": name_cmp["reason"],
        "roll_status": roll_cmp["status"],
        "roll_reason": roll_cmp["reason"],
        "core_match": all(ordered[k] is True for k in CORE_CHECKS),
        "core_mismatch": [k for k in CORE_CHECKS if ordered[k] is False],
        "any_mismatch": any(v is False for v in ordered.values()),
    }
