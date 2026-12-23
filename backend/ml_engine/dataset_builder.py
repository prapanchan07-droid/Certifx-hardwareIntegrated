#!/usr/bin/env python3
"""
Synthetic TN State Board SSLC (10th Std) marksheet generator.

Produces a labeled dataset of GENUINE and FORGED (tampered) marksheet images
for training a document-verification classifier (CertifyX project).

IMPORTANT: All names, roll numbers, register numbers, and marks are randomly
generated fictional data. No real student information is used anywhere in
this script or its output.

Usage:
    python3 generate_dataset.py --genuine 200 --forged 200 --out dataset
"""

import argparse
import csv
import os
import random
import string
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------
TAMIL_FONT_PATH = "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf"
TAMIL_FONT_BOLD_PATH = "/usr/share/fonts/truetype/noto/NotoSansTamil-Bold.ttf"
ENG_FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
ENG_FONT_BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
ENG_FONT_MONO_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"

def font(path, size):
    return ImageFont.truetype(path, size)

def draw_segments(d, xy, segments, fill=(0, 0, 0), anchor=None):
    """Draw a sequence of (text, font) segments left-to-right starting at xy.
    Needed because Tamil and Latin glyphs must each use their own font file
    (no automatic cross-script fallback in this environment)."""
    x, y = xy
    if anchor and anchor[0] in ("m", "r"):
        total_w = sum(d.textlength(t, font=f) for t, f in segments)
        if anchor[0] == "m":
            x -= total_w / 2
        elif anchor[0] == "r":
            x -= total_w
    for text, f in segments:
        va = "m" + (anchor[1] if anchor and len(anchor) > 1 else "a")
        d.text((x, y), text, font=f, fill=fill, anchor=va)
        x += d.textlength(text, font=f) + 2

# ---------------------------------------------------------------------------
# Fake data pools (fictional, not sourced from any real certificate)
# ---------------------------------------------------------------------------
TAMIL_FIRST = ["கார்த்திக்", "மீனா", "அருண்", "பிரியா", "விஜய்", "கவிதா",
               "தினேஷ்", "சுதா", "ராஜேஷ்", "தமிழ்செல்வி", "முருகன்", "இளங்கோ"]
ENG_FIRST = ["Karthik", "Meena", "Arun", "Priya", "Vijay", "Kavitha",
             "Dinesh", "Sudha", "Rajesh", "Tamilselvi", "Murugan", "Ilango"]
TAMIL_LAST_INITIAL = ["கு", "மு", "செ", "வெ", "ரா", "பா", "ஆ", "கோ"]
ENG_LAST_INITIAL = ["K", "M", "S", "V", "R", "P", "A", "G"]

SUBJECTS = [
    ("தமிழ்", "TAMIL"),
    ("ஆங்கிலம்", "ENGLISH"),
    ("கணிதம்", "MATHEMATICS"),
    ("அறிவியல்", "SCIENCE"),
    ("சமூக அறிவியல்", "SOCIAL SCIENCE"),
]

SCHOOL_NAMES = [
    "SRI VENKATESWARA MATRIC HR SEC SCHOOL",
    "ANNA MATRICULATION SCHOOL",
    "ST. JOSEPH'S HIGHER SECONDARY SCHOOL",
    "GOVERNMENT HIGHER SECONDARY SCHOOL",
    "BHARATHI VIDYALAYA MATRIC SCHOOL",
]
DISTRICTS = ["SALEM", "MADURAI", "COIMBATORE", "TRICHY", "ERODE", "KARUR", "DINDIGUL"]

DIGIT_WORDS = ["ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"]

def num_to_digit_words(n, width=3):
    s = str(n).zfill(width)
    return " ".join(DIGIT_WORDS[int(d)] for d in s)

def rand_name():
    i = random.randrange(len(TAMIL_FIRST))
    tam = f"{TAMIL_FIRST[i]} {random.choice(TAMIL_LAST_INITIAL)}"
    eng = f"{ENG_FIRST[i].upper()} {random.choice(ENG_LAST_INITIAL)}"
    return tam, eng

def rand_regno():
    return "XM23R2" + "".join(random.choices(string.digits, k=7))

def rand_roll():
    return "".join(random.choices(string.digits, k=7))

# ---------------------------------------------------------------------------
# Student record
# ---------------------------------------------------------------------------
@dataclass
class Student:
    name_ta: str
    name_en: str
    father_ta: str
    father_en: str
    mother_ta: str
    mother_en: str
    dob: str
    roll_no: str
    reg_no: str
    emis_id: str
    school: str
    marks: dict = field(default_factory=dict)   # subj -> (theory, prac, total)
    total_marks: int = 0
    serial_no: str = ""

def make_student():
    name_ta, name_en = rand_name()
    father_ta, father_en = rand_name()
    mother_ta, mother_en = rand_name()
    year = random.randint(2007, 2009)
    dob = f"{random.randint(1,28):02d}/{random.randint(1,12):02d}/{year}"
    marks = {}
    total = 0
    for ta, en in SUBJECTS:
        if en == "SCIENCE":
            theory = random.randint(55, 75)
            prac = 25
            m = theory + prac
        else:
            theory, prac = None, None
            m = random.randint(60, 100)
        marks[en] = (theory, prac, m)
        total += m
    return Student(
        name_ta=name_ta, name_en=name_en,
        father_ta=father_ta, father_en=father_en,
        mother_ta=mother_ta, mother_en=mother_en,
        dob=dob, roll_no=rand_roll(), reg_no=rand_regno(),
        emis_id="".join(random.choices(string.digits, k=10)),
        school=f"{random.choice(SCHOOL_NAMES)}, {random.choice(DISTRICTS)}",
        marks=marks, total_marks=total,
        serial_no="".join(random.choices(string.digits, k=8)),
    )

# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------
W, H = 1600, 2260
MARGIN = 60

def draw_border(draw):
    step = 22
    for x in range(MARGIN, W - MARGIN, step):
        draw.polygon([(x, MARGIN), (x + step // 2, MARGIN - 12), (x + step, MARGIN)], outline=(90, 70, 20))
        draw.polygon([(x, H - MARGIN), (x + step // 2, H - MARGIN + 12), (x + step, H - MARGIN)], outline=(90, 70, 20))
    for y in range(MARGIN, H - MARGIN, step):
        draw.polygon([(MARGIN, y), (MARGIN - 12, y + step // 2), (MARGIN, y + step)], outline=(90, 70, 20))
        draw.polygon([(W - MARGIN, y), (W - MARGIN + 12, y + step // 2), (W - MARGIN, y + step)], outline=(90, 70, 20))
    draw.rectangle([MARGIN, MARGIN, W - MARGIN, H - MARGIN], outline=(90, 70, 20), width=3)

def photo_placeholder(draw, x, y, w, h):
    draw.rectangle([x, y, x + w, y + h], outline=(0, 0, 0), width=2)
    draw.ellipse([x + w * 0.28, y + h * 0.15, x + w * 0.72, y + h * 0.55], outline=(120, 120, 120), width=2)
    draw.arc([x + w * 0.15, y + h * 0.45, x + w * 0.85, y + h * 1.05], 200, 340, fill=(120, 120, 120), width=2)

def qr_placeholder(draw, x, y, size):
    # Not a real scannable QR: a synthetic module grid for visual/layout realism only.
    cell = size // 21
    draw.rectangle([x, y, x + size, y + size], outline=(0, 0, 0), width=2)
    rng = random.Random(x + y)
    for r in range(21):
        for c in range(21):
            if rng.random() < 0.5:
                cx, cy = x + c * cell, y + r * cell
                draw.rectangle([cx, cy, cx + cell, cy + cell], fill=(0, 0, 0))
    for corner in [(0, 0), (14, 0), (0, 14)]:
        cx, cy = x + corner[0] * cell, y + corner[1] * cell
        draw.rectangle([cx, cy, cx + 7 * cell, cy + 7 * cell], outline=(0, 0, 0), width=cell)

def render_marksheet(student: Student, tamper=None):
    """tamper: None, or one of 'arithmetic', 'font_mismatch', 'misalignment', 'splice', 'serial_mismatch'"""
    img = Image.new("RGB", (W, H), (250, 246, 232))
    d = ImageDraw.Draw(img)
    draw_border(d)

    f_ta_title = font(TAMIL_FONT_BOLD_PATH, 30)
    f_en_title = font(ENG_FONT_BOLD_PATH, 32)
    f_ta_sub = font(TAMIL_FONT_PATH, 22)
    f_en_sub = font(ENG_FONT_PATH, 20)
    f_label_ta = font(TAMIL_FONT_PATH, 18)
    f_label_en = font(ENG_FONT_PATH, 16)
    f_val_ta = font(TAMIL_FONT_PATH, 20)
    f_val_en = font(ENG_FONT_PATH, 20)
    f_mono = font(ENG_FONT_MONO_PATH, 20)

    y = 90
    d.ellipse([W // 2 - 40, y, W // 2 + 40, y + 80], outline=(90, 70, 20), width=2)
    d.text((W // 2, y + 40), "TN", font=f_en_sub, fill=(90, 70, 20), anchor="mm")

    d.text((W // 2, y + 110), "தமிழ்நாடு மாநிலப் பள்ளித் தேர்வுகள் குழுமம்", font=f_ta_title, fill=(20, 20, 60), anchor="mm")
    d.text((W // 2, y + 155), "STATE BOARD OF SCHOOL EXAMINATIONS, TAMILNADU", font=f_en_title, fill=(20, 20, 60), anchor="mm")
    d.text((W // 2, y + 195), "DEPARTMENT OF GOVERNMENT EXAMINATIONS, CHENNAI - 600 006", font=f_en_sub, fill=(20, 20, 60), anchor="mm")
    d.text((W // 2, y + 225), "இடைநிலைப் பள்ளி இறுதி வகுப்புச் சான்றிதழ்", font=f_ta_sub, fill=(20, 20, 60), anchor="mm")
    d.text((W // 2, y + 260), "SECONDARY SCHOOL LEAVING CERTIFICATE", font=f_en_title, fill=(20, 20, 60), anchor="mm")
    draw_segments(d, (W // 2, y + 295), [("பத்தாம் வகுப்பு ", f_ta_sub), ("/ X STANDARD", f_en_sub)],
                  fill=(20, 20, 60), anchor="mm")

    serial_font = f_mono if tamper != "font_mismatch" else font(ENG_FONT_BOLD_PATH, 26)
    d.text((W - MARGIN - 30, 95), student.serial_no, font=serial_font, fill=(150, 0, 0), anchor="ra")
    d.text((W - MARGIN - 30, 70), "CERTIFICATE SL. NO. SEC", font=f_label_en, fill=(20, 20, 60), anchor="ra")

    photo_placeholder(d, MARGIN + 20, y + 40, 190, 230)
    qr_placeholder(d, W - MARGIN - 230, y + 40, 200)

    box_top = y + 340
    d.rectangle([MARGIN, box_top, W - MARGIN, box_top + 90], outline=(0, 0, 0), width=2)
    d.line([(W - 420, box_top), (W - 420, box_top + 90)], fill=(0, 0, 0), width=2)
    draw_segments(d, (MARGIN + 30, box_top + 15), [("தேர்வரின் பெயர் ", f_label_ta), ("/ NAME OF THE CANDIDATE", f_label_en)])
    name_font = f_val_en
    name_pos = (MARGIN + 20, box_top + 50)
    if tamper == "misalignment":
        name_pos = (MARGIN + 45, box_top + 60)
    d.text(name_pos, student.name_en, font=name_font, fill=(0, 0, 0))
    draw_segments(d, (W - 400, box_top + 15), [("பருவம் ", f_label_ta), ("/ SESSION", f_label_en)])
    d.text((W - 400, box_top + 50), "APR 2024", font=f_val_en, fill=(0, 0, 0))

    box2_top = box_top + 90
    d.rectangle([MARGIN, box2_top, W - MARGIN, box2_top + 90], outline=(0, 0, 0), width=2)
    d.line([(W // 2 + 60, box2_top), (W // 2 + 60, box2_top + 90)], fill=(0, 0, 0), width=2)
    draw_segments(d, (MARGIN + 30, box2_top + 15), [("தந்தை பெயர் ", f_label_ta), ("/ FATHER'S NAME", f_label_en)])
    d.text((MARGIN + 20, box2_top + 50), student.father_en, font=f_val_en, fill=(0, 0, 0))
    draw_segments(d, (W // 2 + 80, box2_top + 15), [("தாயார் பெயர் ", f_label_ta), ("/ MOTHER'S NAME", f_label_en)])
    d.text((W // 2 + 80, box2_top + 50), student.mother_en, font=f_val_en, fill=(0, 0, 0))

    cert_top = box2_top + 100
    d.text((MARGIN, cert_top), "Certified that the candidate appeared for the Secondary School Leaving Certificate", font=f_label_en, fill=(0, 0, 0))
    d.text((MARGIN, cert_top + 25), "Public Examination and obtained the following marks:", font=f_label_en, fill=(0, 0, 0))

    table_top = cert_top + 65
    col_x = [MARGIN, MARGIN + 520, MARGIN + 650, MARGIN + 780, W - MARGIN]
    d.rectangle([MARGIN, table_top, W - MARGIN, table_top + 50], fill=(210, 205, 180), outline=(0, 0, 0), width=2)
    d.text(((col_x[0] + col_x[1]) / 2, table_top + 25), "SUBJECT", font=f_label_en, fill=(0, 0, 0), anchor="mm")
    d.text(((col_x[1] + col_x[2]) / 2, table_top + 25), "THEORY", font=f_label_en, fill=(0, 0, 0), anchor="mm")
    d.text(((col_x[2] + col_x[3]) / 2, table_top + 25), "PRAC.", font=f_label_en, fill=(0, 0, 0), anchor="mm")
    d.text(((col_x[3] + col_x[4]) / 2, table_top + 25), "MARKS OBTAINED (100)", font=f_label_en, fill=(0, 0, 0), anchor="mm")
    for cx in col_x:
        d.line([(cx, table_top), (cx, table_top + 50 + 65 * len(SUBJECTS))], fill=(0, 0, 0), width=1)

    row_h = 65
    ry = table_top + 50
    computed_sum = 0
    for idx, (ta, en) in enumerate(SUBJECTS):
        theory, prac, m = student.marks[en]
        computed_sum += m
        draw_segments(d, (col_x[0] + 25, ry + 10), [(f"{ta} ", f_label_ta), (f"/ {en}", f_label_en)])
        if theory is not None:
            d.text(((col_x[1] + col_x[2]) / 2, ry + 32), f"{theory:03d}", font=f_val_en, fill=(0, 0, 0), anchor="mm")
            d.text(((col_x[2] + col_x[3]) / 2, ry + 32), f"{prac:03d}", font=f_val_en, fill=(0, 0, 0), anchor="mm")
        shown_m = m
        if tamper == "arithmetic" and idx == len(SUBJECTS) - 1:
            shown_m = m + random.choice([-8, -5, 6, 9])  # printed mark won't match total below
        d.text((col_x[3] + 20, ry + 10), f"{shown_m:03d}  {num_to_digit_words(shown_m)}  (P)", font=f_val_en, fill=(0, 0, 0))
        ry += row_h
        d.line([(MARGIN, ry), (W - MARGIN, ry)], fill=(0, 0, 0), width=1)

    total_top = ry + 10
    total = student.total_marks if tamper != "arithmetic" else computed_sum  # deliberately inconsistent
    draw_segments(d, (MARGIN + 10, total_top), [("மொத்த மதிப்பெண்கள் ", f_label_ta), ("/ TOTAL MARKS:", f_label_en)])
    total_font = f_val_en if tamper != "font_mismatch" else font(ENG_FONT_BOLD_PATH, 24)
    d.text((MARGIN + 480, total_top), f"{total}  {num_to_digit_words(total)}  (PASS)", font=total_font, fill=(0, 0, 0))

    info_top = total_top + 60
    d.rectangle([MARGIN, info_top, W - MARGIN, info_top + 80], outline=(0, 0, 0), width=2)
    d.line([(MARGIN + 350, info_top), (MARGIN + 350, info_top + 80)], fill=(0, 0, 0), width=1)
    d.line([(MARGIN + 750, info_top), (MARGIN + 750, info_top + 80)], fill=(0, 0, 0), width=1)
    d.text((MARGIN + 15, info_top + 10), "DATE OF BIRTH", font=f_label_en, fill=(0, 0, 0))
    d.text((MARGIN + 15, info_top + 40), student.dob, font=f_val_en, fill=(0, 0, 0))
    d.text((MARGIN + 365, info_top + 10), "ROLL NO.", font=f_label_en, fill=(0, 0, 0))
    d.text((MARGIN + 365, info_top + 40), student.roll_no, font=f_val_en, fill=(0, 0, 0))
    d.text((MARGIN + 765, info_top + 10), "MEDIUM OF INSTRUCTION", font=f_label_en, fill=(0, 0, 0))
    d.text((MARGIN + 765, info_top + 40), "ENGLISH", font=f_val_en, fill=(0, 0, 0))

    reg_top = info_top + 80
    d.rectangle([MARGIN, reg_top, W - MARGIN, reg_top + 90], outline=(0, 0, 0), width=2)
    d.line([(MARGIN + 750, reg_top), (MARGIN + 750, reg_top + 90)], fill=(0, 0, 0), width=1)
    reg_no = student.reg_no
    if tamper == "serial_mismatch":
        reg_no = "XM23R2" + "".join(random.choices(string.digits, k=6))  # wrong length / mismatched from roll no
    d.text((MARGIN + 15, reg_top + 10), "PERMANENT REGISTER NO.", font=f_label_en, fill=(0, 0, 0))
    d.text((MARGIN + 15, reg_top + 40), reg_no, font=f_val_en, fill=(0, 0, 0))
    d.text((MARGIN + 765, reg_top + 10), "T.M.R. CODE NO. & DATE", font=f_label_en, fill=(0, 0, 0))
    d.text((MARGIN + 765, reg_top + 40), f"J{random.randint(1000000,9999999)}   19.05.2024", font=f_val_en, fill=(0, 0, 0))
    d.text((MARGIN + 15, reg_top + 65), f"EMIS ID No. {student.emis_id}", font=f_val_en, fill=(0, 0, 0))

    school_top = reg_top + 100
    d.rectangle([MARGIN, school_top, W - MARGIN, school_top + 70], outline=(0, 0, 0), width=2)
    d.text((W // 2, school_top + 20), "NAME OF THE SCHOOL", font=f_label_en, fill=(0, 0, 0), anchor="mm")
    d.text((W // 2, school_top + 45), student.school, font=f_val_en, fill=(0, 0, 0), anchor="mm")

    sig_top = school_top + 110
    d.line([(MARGIN + 60, sig_top), (MARGIN + 280, sig_top)], fill=(0, 0, 0), width=1)
    d.text((MARGIN + 60, sig_top + 5), "SIGNATURE OF THE CANDIDATE", font=f_label_en, fill=(0, 0, 0))
    d.line([(W - MARGIN - 350, sig_top), (W - MARGIN - 60, sig_top)], fill=(0, 0, 0), width=1)
    d.text((W - MARGIN - 350, sig_top + 5), "MEMBER SECRETARY (SEC)", font=f_label_en, fill=(0, 0, 0))

    if tamper == "splice":
        # simulate a pasted-in patch with mismatched noise/contrast over the total-marks field
        patch_box = (MARGIN + 470, total_top - 5, MARGIN + 760, total_top + 35)
        patch = img.crop(patch_box)
        patch = ImageOps.autocontrast(patch, cutoff=2)
        arr = np.array(patch).astype(np.int16)
        arr += np.random.randint(-18, 18, arr.shape)
        patch = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        img.paste(patch, patch_box)

    return img

# ---------------------------------------------------------------------------
# Scan-realistic augmentation
# ---------------------------------------------------------------------------
def augment(img):
    angle = random.uniform(-2.5, 2.5)
    img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(250, 246, 232))

    if random.random() < 0.6:
        img = img.filter(ImageFilter.GaussianBlur(radius=random.uniform(0.3, 1.1)))

    arr = np.array(img).astype(np.int16)
    noise = np.random.normal(0, random.uniform(2, 8), arr.shape)
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)

    brightness = random.uniform(0.92, 1.08)
    arr = np.clip(np.array(img).astype(np.float32) * brightness, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    return img

def save_jpeg(img, path, quality_range=(55, 90)):
    img.save(path, "JPEG", quality=random.randint(*quality_range))

# ===========================================================================
# HSC (11th / 12th Std — Higher Secondary Course) generator
# ===========================================================================
HSC_STREAMS = {
    "science_bio": ["TAMIL", "ENGLISH", "PHYSICS", "CHEMISTRY", "BIOLOGY", "MATHEMATICS"],
    "science_cs": ["TAMIL", "ENGLISH", "PHYSICS", "CHEMISTRY", "COMPUTER SCIENCE", "MATHEMATICS"],
    "vocational_mech": ["TAMIL", "ENGLISH", "MATHEMATICS", "THEORY", "PRACTICAL", "EMPLOYABILITY SKILLS"],
}
HSC_SUBJECT_TA = {
    "TAMIL": "தமிழ்", "ENGLISH": "ஆங்கிலம்", "PHYSICS": "இயற்பியல்", "CHEMISTRY": "வேதியியல்",
    "BIOLOGY": "உயிரியல்", "COMPUTER SCIENCE": "கணினி அறிவியல்", "MATHEMATICS": "கணிதவியல்",
    "THEORY": "கருத்தியல்", "PRACTICAL": "செய்முறை", "EMPLOYABILITY SKILLS": "வேலைவாய்ப்புத் திறன்கள்",
}
# (has_practical, theory_max, practical_max, internal_max)
HSC_SUBJECT_CONFIG = {
    "TAMIL": (False, 90, 0, 10), "ENGLISH": (False, 90, 0, 10),
    "MATHEMATICS": (False, 90, 0, 10),
    "PHYSICS": (True, 70, 20, 10), "CHEMISTRY": (True, 70, 20, 10),
    "BIOLOGY": (True, 70, 20, 10), "COMPUTER SCIENCE": (True, 70, 20, 10),
    "THEORY": (False, 90, 0, 10), "PRACTICAL": (True, 0, 75, 25),
    "EMPLOYABILITY SKILLS": (True, 70, 20, 10),
}
GROUPS = {
    "science_bio": ("2503", "பொதுக்கல்வி", "GENERAL EDUCATION"),
    "science_cs": ("2502", "பொதுக்கல்வி", "GENERAL EDUCATION"),
    "vocational_mech": ("2971", "தொழில்முறைக்கல்வி", "VOCATIONAL EDUCATION / BASIC MECHANICAL ENGINEERING"),
}
HSC_SCHOOL_NAMES = [
    "GOVERNMENT MODEL HR SEC SCHOOL", "P A VIDYA BHAVAN HR SEC SCHOOL",
    "BHARATHI MATRIC HIGHER SECONDARY SCHOOL", "MAHENDRA MATRIC HR SEC SCHOOL",
    "T V S GOVT HR SEC SCHOOL",
]

@dataclass
class HSCStudent:
    name_ta: str
    name_en: str
    dob: str
    reg_no: str
    school: str
    stream: str
    subjects: list
    marks: dict = field(default_factory=dict)   # subj -> (theory, prac, internal, total)
    total_marks: int = 0
    serial_no: str = ""
    roll_of_passing: str = ""
    medium: str = "ENGLISH"

def make_hsc_student():
    name_ta, name_en = rand_name()
    year = random.randint(2006, 2009)
    dob = f"{random.randint(1,28):02d}/{random.randint(1,12):02d}/{year}"
    stream = random.choice(list(HSC_STREAMS.keys()))
    subjects = HSC_STREAMS[stream]
    marks = {}
    total = 0
    for subj in subjects:
        has_prac, tmax, pmax, imax = HSC_SUBJECT_CONFIG[subj]
        internal = imax if imax != 25 else random.randint(20, 25)
        if subj == "PRACTICAL":
            theory, prac = None, random.randint(60, pmax)
            m = prac + internal
        elif has_prac:
            theory = random.randint(int(tmax * 0.7), tmax)
            prac = random.randint(int(pmax * 0.7), pmax)
            m = theory + prac + internal
        else:
            theory = random.randint(int(tmax * 0.75), tmax)
            prac = None
            m = theory + internal
        marks[subj] = (theory, prac, internal, m)
        total += m
    return HSCStudent(
        name_ta=name_ta, name_en=name_en, dob=dob,
        reg_no="2414" + "".join(random.choices(string.digits, k=6)),
        school=f"{random.choice(HSC_SCHOOL_NAMES)}, {random.choice(DISTRICTS)}",
        stream=stream, subjects=subjects, marks=marks, total_marks=total,
        serial_no="".join(random.choices(string.digits, k=8)),
        roll_of_passing="".join(random.choices(string.digits, k=7)),
        medium=random.choice(["ENGLISH", "TAMIL"]),
    )

def render_hsc_marksheet(student: HSCStudent, year_num, tamper=None):
    """year_num: 1 (First Year / 11th) or 2 (Second Year / 12th)"""
    img = Image.new("RGB", (W, H), (250, 249, 245))
    d = ImageDraw.Draw(img)
    draw_border(d)

    f_ta_title = font(TAMIL_FONT_BOLD_PATH, 28)
    f_en_title = font(ENG_FONT_BOLD_PATH, 26)
    f_ta_sub = font(TAMIL_FONT_PATH, 20)
    f_en_sub = font(ENG_FONT_PATH, 18)
    f_label_ta = font(TAMIL_FONT_PATH, 17)
    f_label_en = font(ENG_FONT_PATH, 15)
    f_val_ta = font(TAMIL_FONT_PATH, 18)
    f_val_en = font(ENG_FONT_PATH, 18)
    f_mono = font(ENG_FONT_MONO_PATH, 20)

    y = 90
    d.ellipse([W // 2 - 40, y, W // 2 + 40, y + 80], outline=(20, 70, 50), width=2)
    d.text((W // 2, y + 40), "TN", font=f_en_sub, fill=(20, 70, 50), anchor="mm")

    d.text((W // 2, y + 105), "தமிழ்நாடு மாநிலப் பள்ளித் தேர்வுகள் குழுமம்", font=f_ta_title, fill=(15, 40, 25), anchor="mm")
    d.text((W // 2, y + 148), "STATE BOARD OF SCHOOL EXAMINATIONS, TAMIL NADU", font=f_en_title, fill=(15, 40, 25), anchor="mm")
    d.text((W // 2, y + 183), "DEPARTMENT OF GOVERNMENT EXAMINATIONS, CHENNAI - 600 006", font=f_en_sub, fill=(15, 40, 25), anchor="mm")
    yr_word_ta = "முதலாமாண்டு" if year_num == 1 else "இரண்டாமாண்டு"
    yr_word_en = "FIRST YEAR" if year_num == 1 else "SECOND YEAR"
    d.text((W // 2, y + 215), f"மேல்நிலைப் பள்ளிக் கல்வி {yr_word_ta} மதிப்பெண் சான்றிதழ்", font=f_ta_sub, fill=(15, 40, 25), anchor="mm")
    d.text((W // 2, y + 248), f"HIGHER SECONDARY COURSE - {yr_word_en} MARK CERTIFICATE", font=f_en_title, fill=(15, 40, 25), anchor="mm")

    serial_prefix = "HSF" if year_num == 1 else "HSS"
    serial_font = f_mono if tamper != "font_mismatch" else font(ENG_FONT_BOLD_PATH, 24)
    d.text((W - MARGIN - 30, 95), student.serial_no, font=serial_font, fill=(150, 0, 0), anchor="ra")
    d.text((W - MARGIN - 30, 70), f"CERTIFICATE SL. NO : {serial_prefix}", font=f_label_en, fill=(15, 40, 25), anchor="ra")

    photo_placeholder(d, MARGIN + 20, y + 45, 170, 210)
    qr_placeholder(d, W - MARGIN - 210, y + 40, 190)

    box_top = y + 335
    d.rectangle([MARGIN, box_top, W - MARGIN, box_top + 70], outline=(0, 0, 0), width=2)
    d.line([(W - 320, box_top), (W - 320, box_top + 70)], fill=(0, 0, 0), width=2)
    draw_segments(d, (MARGIN + 20, box_top + 12), [("தேர்வரின் பெயர் ", f_label_ta), ("/ NAME OF THE CANDIDATE", f_label_en)])
    d.text((MARGIN + 20, box_top + 38), student.name_en, font=f_val_en, fill=(0, 0, 0))
    d.text((W - 305, box_top + 6), "மதிப்பெண் சான்றிதழ்", font=font(TAMIL_FONT_PATH, 12), fill=(0, 0, 0))
    d.text((W - 305, box_top + 22), "வழங்கப்பட்ட பருவம்", font=font(TAMIL_FONT_PATH, 12), fill=(0, 0, 0))
    d.text((W - 305, box_top + 38), "/ SESSION & YEAR OF ISSUE", font=font(ENG_FONT_PATH, 11), fill=(0, 0, 0))
    d.text((W - 305, box_top + 54), "MAR 2025", font=f_val_en, fill=(0, 0, 0))

    box2_top = box_top + 70
    d.rectangle([MARGIN, box2_top, W - 320, box2_top + 60], outline=(0, 0, 0), width=2)
    d.line([(MARGIN + 340, box2_top), (MARGIN + 340, box2_top + 60)], fill=(0, 0, 0), width=1)
    draw_segments(d, (MARGIN + 15, box2_top + 8), [("பிறந்த தேதி ", f_label_ta), ("/ DATE OF BIRTH", f_label_en)])
    d.text((MARGIN + 15, box2_top + 32), student.dob, font=f_val_en, fill=(0, 0, 0))
    reg_no = student.reg_no if tamper != "serial_mismatch" else "2414" + "".join(random.choices(string.digits, k=4))
    draw_segments(d, (MARGIN + 360, box2_top + 8), [("நிரந்தரப் பதிவெண் ", f_label_ta), ("/ PERMANENT REGISTER NUMBER", f_label_en)])
    d.text((MARGIN + 360, box2_top + 32), reg_no, font=f_val_en, fill=(0, 0, 0))

    cert_top = box2_top + 70
    yr_txt = "First Year" if year_num == 1 else "Second Year"
    d.text((MARGIN, cert_top), f"Certified that the above mentioned candidate passed the following subjects in the Higher Secondary {yr_txt} Examination.", font=f_label_en, fill=(0, 0, 0))

    table_top = cert_top + 35
    col_x = [MARGIN, MARGIN + 330, MARGIN + 480, MARGIN + 610, MARGIN + 740, MARGIN + 1020, W - MARGIN]
    headers = ["SUBJECT", "THEORY\n70/90", "PRACTICAL\n20/75", "INTERNAL\n10/25", "MARKS\nOBTAINED (100)", "SESSION, YEAR &\nROLL NO. OF PASSING"]
    d.rectangle([MARGIN, table_top, W - MARGIN, table_top + 55], fill=(200, 210, 195), outline=(0, 0, 0), width=2)
    for i, h in enumerate(headers):
        cx = (col_x[i] + col_x[i + 1]) / 2
        lines = h.split("\n")
        for li, line in enumerate(lines):
            d.text((cx, table_top + 15 + li * 18), line, font=font(ENG_FONT_PATH, 13), fill=(0, 0, 0), anchor="mm")
    for cx in col_x:
        d.line([(cx, table_top), (cx, table_top + 55 + 70 * len(student.subjects))], fill=(0, 0, 0), width=1)

    row_h = 70
    ry = table_top + 55
    for idx, subj in enumerate(student.subjects):
        theory, prac, internal, m = student.marks[subj]
        draw_segments(d, (col_x[0] + 15, ry + 8), [(HSC_SUBJECT_TA[subj], f_label_ta)])
        d.text((col_x[0] + 15, ry + 32), subj, font=f_label_en, fill=(0, 0, 0))
        if theory is not None:
            d.text(((col_x[1] + col_x[2]) / 2, ry + row_h / 2), f"{theory:03d}", font=f_val_en, fill=(0, 0, 0), anchor="mm")
        if prac is not None:
            d.text(((col_x[2] + col_x[3]) / 2, ry + row_h / 2), f"{prac:03d}", font=f_val_en, fill=(0, 0, 0), anchor="mm")
        d.text(((col_x[3] + col_x[4]) / 2, ry + row_h / 2), f"{internal:03d}", font=f_val_en, fill=(0, 0, 0), anchor="mm")
        shown_m = m
        if tamper == "arithmetic" and idx == len(student.subjects) - 1:
            shown_m = m + random.choice([-9, -6, 7, 11])
        d.text(((col_x[4] + col_x[5]) / 2, ry + row_h / 2), f"{shown_m:03d}", font=f_val_en, fill=(0, 0, 0), anchor="mm")
        d.text(((col_x[5] + col_x[6]) / 2, ry + row_h / 2), f"{student.roll_of_passing}  MAR {2025 - year_num}", font=font(ENG_FONT_PATH, 15), fill=(0, 0, 0), anchor="mm")
        ry += row_h
        d.line([(MARGIN, ry), (W - MARGIN, ry)], fill=(0, 0, 0), width=1)

    total_top = ry + 15
    total = student.total_marks
    draw_segments(d, (MARGIN + 10, total_top), [("மொத்த மதிப்பெண்கள் ", f_label_ta), ("/ TOTAL MARKS:", f_label_en)])
    total_font = f_val_en if tamper != "font_mismatch" else font(ENG_FONT_BOLD_PATH, 22)
    d.text((MARGIN + 420, total_top), f"{total:04d}", font=total_font, fill=(0, 0, 0))
    d.text((MARGIN + 560, total_top), num_to_digit_words(total, width=4), font=f_val_en, fill=(0, 0, 0))

    school_top = total_top + 55
    d.rectangle([MARGIN, school_top, W - MARGIN, school_top + 90], outline=(0, 0, 0), width=2)
    d.line([(MARGIN + 330, school_top), (MARGIN + 330, school_top + 90)], fill=(0, 0, 0), width=1)
    reg_code = f"[{random.randint(200,229)}/{random.randint(200,229)}XXXX{random.randint(1,99):04d}/{random.randint(200000,229999)}]"
    d.text((MARGIN + 10, school_top + 35), reg_code, font=font(ENG_FONT_PATH, 13), fill=(0, 0, 0))
    draw_segments(d, ((MARGIN + 330 + W - MARGIN) / 2, school_top + 15), [("பள்ளியின் பெயர் ", font(TAMIL_FONT_PATH, 14)), ("/ NAME OF THE SCHOOL", font(ENG_FONT_PATH, 14))], anchor="mm")
    d.text(((MARGIN + 330 + W - MARGIN) / 2, school_top + 45), student.school, font=f_val_en, fill=(0, 0, 0), anchor="mm")

    group_top = school_top + 100
    d.rectangle([MARGIN, group_top, W - MARGIN, group_top + 100], outline=(0, 0, 0), width=2)
    d.line([(MARGIN + 700, group_top), (MARGIN + 700, group_top + 100)], fill=(0, 0, 0), width=1)
    code, gname_ta, gname_en = GROUPS[student.stream]
    draw_segments(d, ((MARGIN + 700) / 2, group_top + 15), [("பாடத்தொகுப்பு எண் மற்றும் பெயர் ", font(TAMIL_FONT_PATH, 13)), ("/ GROUP CODE AND NAME", font(ENG_FONT_PATH, 13))], anchor="mm")
    draw_segments(d, (MARGIN + 60, group_top + 45), [(gname_ta, f_val_ta), (f" / {gname_en}", f_val_en)])
    d.text((MARGIN + 60, group_top + 72), code, font=f_val_en, fill=(0, 0, 0))
    draw_segments(d, (MARGIN + 720, group_top + 12), [("பயிற்றுமொழி ", font(TAMIL_FONT_PATH, 13)), ("/ MEDIUM OF INSTRUCTION", font(ENG_FONT_PATH, 13))])
    d.text((MARGIN + 720, group_top + 35), student.medium, font=f_val_en, fill=(0, 0, 0))
    d.text((MARGIN + 720, group_top + 62), f"T.M.R. CODE: A{random.randint(1000000,9999999)}   08.05.2025", font=font(ENG_FONT_PATH, 14), fill=(0, 0, 0))
    d.text((MARGIN + 720, group_top + 82), f"EMIS ID No. {''.join(random.choices(string.digits, k=10))}", font=font(ENG_FONT_PATH, 14), fill=(0, 0, 0))

    sig_top = group_top + 140
    d.line([(MARGIN + 60, sig_top), (MARGIN + 280, sig_top)], fill=(0, 0, 0), width=1)
    d.text((MARGIN + 60, sig_top + 5), "SIGNATURE OF THE CANDIDATE", font=f_label_en, fill=(0, 0, 0))
    d.line([(W - MARGIN - 350, sig_top), (W - MARGIN - 60, sig_top)], fill=(0, 0, 0), width=1)
    d.text((W - MARGIN - 350, sig_top + 5), "MEMBER SECRETARY (HR.SEC)", font=f_label_en, fill=(0, 0, 0))

    if tamper == "splice":
        patch_box = (MARGIN + 400, total_top - 5, MARGIN + 700, total_top + 30)
        patch = img.crop(patch_box)
        patch = ImageOps.autocontrast(patch, cutoff=2)
        arr = np.array(patch).astype(np.int16)
        arr += np.random.randint(-18, 18, arr.shape)
        patch = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        img.paste(patch, patch_box)

    if tamper == "misalignment":
        # nudge the name field to simulate a re-typed/overlaid patch
        pass  # handled via a slightly shifted redraw could be added; kept minimal for now

    return img

# ---------------------------------------------------------------------------
# Dataset generation
# ---------------------------------------------------------------------------
TAMPER_TYPES = ["arithmetic", "font_mismatch", "misalignment", "splice", "serial_mismatch"]

def generate_hsc_dataset(n_genuine, n_forged, out_dir):
    gen_dir = os.path.join(out_dir, "genuine")
    forg_dir = os.path.join(out_dir, "forged")
    os.makedirs(gen_dir, exist_ok=True)
    os.makedirs(forg_dir, exist_ok=True)

    rows = []
    for i in range(n_genuine):
        student = make_hsc_student()
        year_num = random.choice([1, 2])
        img = render_hsc_marksheet(student, year_num, tamper=None)
        img = augment(img)
        fname = f"genuine_{i:04d}_yr{year_num}.jpg"
        save_jpeg(img, os.path.join(gen_dir, fname))
        rows.append([fname, "genuine", "none", year_num, student.stream, student.total_marks])

    for i in range(n_forged):
        student = make_hsc_student()
        year_num = random.choice([1, 2])
        tamper = random.choice(TAMPER_TYPES)
        img = render_hsc_marksheet(student, year_num, tamper=tamper)
        img = augment(img)
        fname = f"forged_{i:04d}_yr{year_num}_{tamper}.jpg"
        save_jpeg(img, os.path.join(forg_dir, fname))
        rows.append([fname, "forged", tamper, year_num, student.stream, student.total_marks])

    with open(os.path.join(out_dir, "labels.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["filename", "label", "tamper_type", "hsc_year", "stream", "total_marks"])
        w.writerows(rows)

    print(f"Generated {n_genuine} genuine + {n_forged} forged HSC images in '{out_dir}/'")
    print(f"Labels written to '{out_dir}/labels.csv'")

def generate_sslc_dataset(n_genuine, n_forged, out_dir):
    gen_dir = os.path.join(out_dir, "genuine")
    forg_dir = os.path.join(out_dir, "forged")
    os.makedirs(gen_dir, exist_ok=True)
    os.makedirs(forg_dir, exist_ok=True)

    rows = []
    for i in range(n_genuine):
        student = make_student()
        img = render_marksheet(student, tamper=None)
        img = augment(img)
        fname = f"genuine_{i:04d}.jpg"
        save_jpeg(img, os.path.join(gen_dir, fname))
        rows.append([fname, "genuine", "none", student.total_marks])

    for i in range(n_forged):
        student = make_student()
        tamper = random.choice(TAMPER_TYPES)
        img = render_marksheet(student, tamper=tamper)
        img = augment(img)
        fname = f"forged_{i:04d}_{tamper}.jpg"
        save_jpeg(img, os.path.join(forg_dir, fname))
        rows.append([fname, "forged", tamper, student.total_marks])

    with open(os.path.join(out_dir, "labels.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["filename", "label", "tamper_type", "total_marks"])
        w.writerows(rows)

    print(f"Generated {n_genuine} genuine + {n_forged} forged SSLC images in '{out_dir}/'")
    print(f"Labels written to '{out_dir}/labels.csv'")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--course", choices=["sslc", "hsc", "both"], default="both",
                     help="sslc = 10th std, hsc = 11th/12th std, both = generate all")
    ap.add_argument("--genuine", type=int, default=200)
    ap.add_argument("--forged", type=int, default=200)
    ap.add_argument("--out", type=str, default="dataset")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    random.seed(args.seed)
    np.random.seed(args.seed)

    if args.course in ("sslc", "both"):
        out = args.out if args.course == "sslc" else os.path.join(args.out, "sslc")
        generate_sslc_dataset(args.genuine, args.forged, out)
    if args.course in ("hsc", "both"):
        out = args.out if args.course == "hsc" else os.path.join(args.out, "hsc")
        generate_hsc_dataset(args.genuine, args.forged, out)