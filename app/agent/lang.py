"""Detect which of our four languages a customer message is written in.

We look at the script first (Tamil and Devanagari are unambiguous), then
for Roman-script text we look for common Hindi words to tell Hinglish
from English. This is cheap, deterministic and good enough for routing;
the TMS `preferred_language` is only used until the customer writes.
"""
import re

LANGS = ("en", "hi", "hinglish", "ta")

_TAMIL = re.compile(r"[\u0B80-\u0BFF]")
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")

# Roman-script Hindi words that rarely appear in English sentences.
_HINGLISH_WORDS = {
    "hai", "hain", "nahi", "nahin", "haan", "han", "kal", "parso", "parson",
    "aaj", "subah", "dopahar", "shaam", "sham", "raat", "bhej", "bhejo",
    "bhejna", "karo", "kar", "do", "dena", "chahiye", "ghar", "tha", "thi",
    "mein", "ko", "ke", "paas", "galat", "sahi", "theek", "thik", "jao",
    "aa", "bhaiya", "kya", "kyun", "kaun", "mat", "band", "lunga", "lungi",
    "toh", "phir", "pehle", "maine", "mera", "meri", "abhi", "wapas", "le",
    "tum", "log", "bekaar", "pagal", "accha", "acha", "batao", "jeeta",
    "kab", "kaise", "hoon", "hu", "raha", "rahi", "baar", "dimaag", "khao",
    "dunga", "dungi", "doonga", "karunga", "karungi", "karenge", "hoga", "hogi", "wala", "wali",
    "aap", "aapka", "aapki", "mujhe", "yeh", "ye", "woh", "bhai", "yaar", "thoda", "jaldi",
    "paise", "paisa", "kitne", "kitna", "bilkul", "matlab", "lekin", "aur", "tak", "baje",
    "ji", "bhejiye", "aana", "aaiye", "dijiye", "kijiye", "chalega", "milega", "liya", "diya",
}

# Tamil written in Roman letters ("naalai saayankaalam vaanga"): answer in Tamil script.
_TANGLISH_WORDS = {
    "naalai", "nalai", "naalaikku", "nalaikku", "naalaiku", "nalaiku", "indru", "inniki", "innaiku",
    "innikku", "kaalai", "kalaila", "maalai", "saayankaalam", "sayankalam", "sayangalam", "madhiyam",
    "mathiyam", "vaanga", "vanga", "anuppunga", "kudunga", "kodunga", "venam", "vendam", "illa",
    "illai", "sari", "seri", "saringa", "aama", "aamaa", "enakku", "ungal", "panam", "veetla",
    "veetil", "romba", "konjam", "seekiram", "marunaal",
}

_WORD = re.compile(r"[a-zA-Z']+")


def detect_language(text: str, fallback: str = "en") -> str:
    """Return one of LANGS. `fallback` is used when the text has no signal
    (for example "STOP", "ok" or a bare pincode)."""
    if not text or not text.strip():
        return fallback
    if _TAMIL.search(text):
        return "ta"
    if _DEVANAGARI.search(text):
        return "hi"
    words = [w.lower() for w in _WORD.findall(text)]
    if not words:
        return fallback
    ta_hits = sum(1 for w in words if w in _TANGLISH_WORDS)
    if ta_hits >= 2 or (ta_hits == 1 and len(words) <= 2):
        return "ta"
    hits = sum(1 for w in words if w in _HINGLISH_WORDS)
    # "do" and "le" are also English words, so require two hits, or one
    # hit in a very short message ("Haan", "sahi").
    if hits >= 2 or (hits == 1 and len(words) <= 2 and words[0] not in {"do", "le"}):
        return "hinglish"
    # Words that carry no language signal on their own.
    neutral = {"stop", "ok", "okay", "yes", "no", "sorry", "hi", "hello"}
    if all(w in neutral for w in words):
        return fallback
    return "en"
