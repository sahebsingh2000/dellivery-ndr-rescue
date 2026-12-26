"""Deterministic reading of customer messages in English, Hindi, Hinglish and Tamil.

`parse(text)` returns a `Parsed` with an intent and any slots it found
(day, slot, address parts, pincode). It never calls the network. When it
returns intent "unknown" the engine may ask the LLM fallback instead.

Order of checks matters and mirrors how the desk would think:
opt-out first (legal), then abuse, then discount/refund asks (brand rule),
then the actionable intents, then confirmations, then off-topic.
"""
import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- lexicons
# Each list mixes English, Hinglish (Roman), Hindi (Devanagari) and Tamil.

STOP_EXACT = {"stop", "stop.", "stop!", "unsubscribe", "रोकें", "रुको", "நிறுத்து", "நிறுத்துங்கள்"}
STOP_PHRASES = [
    "unsubscribe", "opt out", "opt-out", "stop messaging", "stop sending", "stop texting",
    "don't message", "dont message", "do not message", "stop bhejna", "message mat",
    "msg mat", "bhejna band", "messages band", "message band", "msg band", "sms band",
    "no more messages", "no more texts", "stop these", "don't text", "dont text", "remove my number",
    "message mat bhejo", "msg mat bhejo",
    "मैसेज मत", "संदेश मत", "मैसेज बंद", "செய்தி அனுப்ப வேண்டாம்",
    "மெசேஜ் அனுப்ப வேண்டாம்",
]

ABUSE = [
    "idiot", "stupid", "useless", "worst company", "go to hell", "shut up", "bloody",
    "nonsense", "fraud", "bastard", "damn", "f***", "fuck", "pagal", "bekaar", "bekar",
    "dimaag mat khao", "dimag mat khao", "chup", "bakwas", "kamine", "baar baar message",
    "chutiya", "chutiye", "harami", "haramkhor", "kamina", "gandu", "bhenchod", "madarchod",
    "bsdk", "saala", "saale", "ullu ke", "kutte", "scam", "scammer", "rubbish", "pathetic",
    "बेकार", "पागल", "हरामी", "कमीने", "बेवकूफ", "परेशान मत", "बकवास", "दिमाग मत", "பயனற்ற", "தொல்லை", "முட்டாள்",
]

PROMISE_ASK = [
    "discount", "% off", "percent off", "refund", "cashback", "cash back", "free delivery",
    "free shipping", "coupon", "compensation", "chhoot", "chhut", "chut do", "paisa wapas",
    "पैसे वापस", "रिफंड", "छूट", "डिस्काउंट", "தள்ளுபடி", "பணம் திரும்ப", "ரீஃபண்ட்",
]

RTO = [
    "never ordered", "not ordered", "didn't order", "did not order", "dont want", "don't want",
    "do not want", "no longer want", "cancel", "return it", "send it back", "take it back",
    "not interested", "didn't place", "did not place", "never placed", "not my order",
    "don't need it", "dont need it", "do not need it", "no longer need", "don't need this",
    "dont need this", "not needed", "wrong order", "ordered by mistake", "by mistake",
    "galti se", "zarurat nahi", "zaroorat nahi", "jarurat nahi", "mat bhejo ye", "order hi nahi", "order nahi kiya", "nahi chahiye", "nahin chahiye",
    "wapas le jao", "wapas bhej", "nahi lena", "नहीं चाहिए", "ऑर्डर नहीं किया", "वापस ले",
    "रद्द", "कैंसल", "नहीं लेना", "ज़रूरत नहीं", "जरूरत नहीं", "गलती से", "ஆர்டர் செய்யவில்லை", "ரத்து", "வேண்டாம்", "திருப்பி அனுப்",
]

PREPAID = [
    "pay online", "online pay", "online payment", "pay by upi", "upi", "payment link",
    "pay link", "card se", "pay now", "prepaid", "gpay", "google pay", "phonepe", "paytm",
    "online", "pay by card", "card payment", "net banking", "netbanking", "pay digitally",
    "ऑनलाइन", "यूपीआई", "பேமெண்ட் லிங்க்", "ஆன்லைன", "யுபிஐ",
]
NO_CASH = ["no cash", "did not have cash", "didn't have cash", "don't have cash", "dont have cash",
           "do not have cash", "not have cash", "cash not ready", "no money", "short of cash",
           "cash nahi", "paise nahi", "paisa nahi", "cash ready nahi",
           "नकद नहीं", "पैसे नहीं", "பணம் இல்லை"]

ADDRESS_HINT = [
    "address", "pincode", "pin code", "landmark", "house no", "house number", "flat",
    "ghar ka number", "पता", "पिनकोड", "मकान", "முகவரி", "பின்கோடு", "அடையாளம்",
]
LANDMARK_MARKERS_BEFORE = ["near ", "landmark ", "opposite ", "opp ", "behind ", "next to "]
LANDMARK_MARKERS_AFTER = [" ke paas", " ke pass", " के पास", " के सामने", " அருகில்", " அருகே"]
PIN_WORDS = re.compile(r"(\bpincode\b|\bpin code\b|\bpin\b|पिनकोड|पिन|பின்கோடு)\s*[:\-]?\s*", re.I)

YES = [
    "yes", "yeah", "yep", "yup", "yea", "ya", "correct", "that's right", "thats right", "right",
    "confirm", "ok", "okay", "okk", "kk", "k", "sure", "done", "perfect", "great", "fine",
    "go ahead", "please do", "book it", "sounds good", "absolutely", "alright", "all right",
    "theek hai", "ha", "hanji", "hn",
    "haan", "han", "ha ji", "haanji", "ji", "sahi", "theek", "thik", "bilkul", "👍", "✅",
    "हाँ", "हां", "जी", "सही", "ठीक", "ஆம்", "சரி", "ஆமாம்", "சரியே",
]
NO = [
    "no", "nope", "wrong", "not correct", "incorrect", "galat", "nahi", "nahin", "mat",
    "नहीं", "गलत", "இல்லை", "தவறு",
]

DAY_WORDS = [  # longest first so "day after tomorrow" beats "tomorrow"
    ("day after tomorrow", 2), ("நாளை மறுநாள்", 2),
    ("day after tmrw", 2), ("day after tmr", 2), ("overmorrow", 2),
    ("parso", 2), ("parson", 2), ("parsoo", 2), ("परसों", 2), ("நாளைமறுநாள்", 2),
    ("tomorrow", 1), ("tmrw", 1), ("tmr", 1), ("kal", 1), ("कल", 1), ("நாளை", 1),
    ("today", 0), ("tonight", 0), ("aaj", 0), ("आज", 0), ("இன்று", 0), ("இன்னைக்கு", 0),
]
WEEKDAYS = [
    (("monday", "somvar", "सोमवार", "திங்கள்"), 0),
    (("tuesday", "mangalvar", "मंगलवार", "செவ்வாய்"), 1),
    (("wednesday", "budhvar", "बुधवार", "புதன்"), 2),
    (("thursday", "guruvar", "गुरुवार", "வியாழன்"), 3),
    (("friday", "shukravar", "शुक्रवार", "வெள்ளி"), 4),
    (("saturday", "shanivar", "शनिवार", "சனி"), 5),
    (("sunday", "ravivar", "रविवार", "ஞாயிறு"), 6),
]
NEXT_WEEK = ["next week", "agle hafte", "अगले हफ्ते", "அடுத்த வாரம்"]
SLOT_WORDS = [
    ("morning", "morning"), ("subah", "morning"), ("subha", "morning"), ("सुबह", "morning"),
    ("காலை", "morning"),
    ("afternoon", "afternoon"), ("noon", "afternoon"), ("lunch", "afternoon"),
    ("dopahar", "afternoon"), ("dopehar", "afternoon"), ("दोपहर", "afternoon"),
    ("மதியம்", "afternoon"),
    ("evening", "evening"), ("tonight", "evening"), ("shaam", "evening"), ("sham ", "evening"),
    ("शाम", "evening"), ("மாலை", "evening"),
]
NIGHT = ["night", "raat", "रात", "இரவு"]
DELIVERY_VERBS = [
    "deliver", "come", "send", "bring", "drop", "works", "fine", "ok", "available", "want it",
    "reattempt", "re-attempt", "try again", "bhej", "aa jao", "aana", "le aao", "de do",
    "theek", "chahiye", "chalega", "bhejo", "bhejna", "bhejiye", "bhejdo", "bhej do", "bhej dena",
    "de jao", "dena", "aa jana", "aana", "aaiye", "aayiye", "lao", "laao", "dedo", "anytime",
    "any time", "whenever", "kabhi bhi", "भेज", "आ जाइए", "आइए", "लाइए", "चाहिए", "ठीक",
    "வாருங்கள்", "அனுப்பு", "வேண்டும்", "கொண்டு வா", "சரி",
]
HUMAN = ["human", "agent", "real person", "a person", "talk to someone", "speak to someone", "call me", "customer care",
         "manager", "insaan", "kisi se baat", "call karo", "किसी से बात", "कॉल करो",
         "மனிதர்", "அழையுங்கள்"]


QUESTION_WORDS = ["who", "what", "why", "how", "kaun", "kya", "kyun", "kaise", "kab", "कौन", "क्या",
                  "क्यों", "कैसे", "यார்", "யார்", "என்ன", "ஏன்", "எப்படி"]


@dataclass
class Parsed:
    intent: str                     # see INTENTS
    day_offset: int | None = None
    weekday: int | None = None
    slot: str | None = None
    night: bool = False
    next_week: bool = False
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    bad_pincode: str | None = None  # a number that looks like a mistyped pincode
    extras: dict = field(default_factory=dict)


INTENTS = (
    "opt_out", "abuse", "promise_ask", "rto", "prepaid", "no_cash", "address", "reattempt",
    "want_delivery", "yes", "no", "human", "unknown",
)


def _norm(text: str) -> str:
    t = text.strip().lower()
    t = re.sub(r"\s+", " ", t)
    return t


_SPLIT = re.compile(r"[\s,.!?;:।()\"']+")


def _tokens(t: str) -> list[str]:
    return [x for x in _SPLIT.split(t) if x]


def _has(t: str, phrases) -> bool:
    """True if any phrase occurs in t.

    Roman words match from the start of a word, so "no" doesn't fire inside
    "now"; short words (under 5 letters) must also end there.
    A one-word Hindi or Tamil phrase matches a whole token, or, if it is at
    least 4 characters long, the start of a longer token: Tamil adds
    suffixes ("ஆன்லைன" + "ில்"), but "जी" must not match inside "जीता".
    Multi-word phrases match as plain substrings.
    """
    toks = None
    for p in phrases:
        if p.isascii() and re.fullmatch(r"[a-z' ]+", p.strip()):
            # Words of 5+ letters may take an ending ("idiots", "cancelled").
            tail = "" if len(p.strip()) >= 5 else r"(?![a-z])"
            if re.search(r"(?<![a-z])" + re.escape(p.strip()) + tail, t):
                return True
        elif not p.isascii() and " " not in p.strip():
            toks = toks if toks is not None else _tokens(t)
            w = p.strip()
            if any(tok == w or (len(w) >= 4 and tok.startswith(w)) for tok in toks):
                return True
        elif p in t:
            return True
    return False


def find_day(t: str):
    for word, off in DAY_WORDS:
        if word.isascii():
            if re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", t):
                return off
        elif word in t:
            return off
    m = re.search(r"in (\d) days?", t) or re.search(r"(\d) din (baad|mein)", t)
    if m:
        return int(m.group(1))
    return None


def find_weekday(t: str):
    for names, wd in WEEKDAYS:
        for n in names:
            if (n.isascii() and re.search(r"(?<![a-z])" + n + r"(?![a-z])", t)) or (not n.isascii() and n in t):
                return wd
    return None


def _hour_slot(h: int):
    if 9 <= h < 13:
        return "morning"
    if 13 <= h < 17:
        return "afternoon"
    if 17 <= h < 21:
        return "evening"
    return None


_TIME = re.compile(r"(?<![\d:])(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|baje|bje|o'?clock|मणि|बजे)?(?![\d%])")


def find_time_slot(t: str):
    """Clock times: "10 am", "after 5", "4 baje ke baad", "6:30pm".
    A bare 1 to 8 is read as afternoon or evening (nobody wants a parcel at 5 AM);
    if there are several times, the one after "after"/"baad" or the last one wins."""
    found = []
    for m in _TIME.finditer(t):
        h, mer = int(m.group(1)), (m.group(3) or "").replace(".", "")
        before = t[max(0, m.start() - 8):m.start()]
        after = t[m.end():m.end() + 10]
        cue = bool(mer) or bool(re.search(r"(after|before|by|around|at|till|until|se|tak)\s*$", before)) \
            or "baad" in after or "ke baad" in after or "pehle" in after
        if not cue or h > 12 or h == 0:
            continue
        if mer == "am":
            hh = h % 12
        elif mer == "pm":
            hh = h % 12 + 12
        else:
            hh = h + 12 if 1 <= h <= 8 else h
        if re.search(r"(till|until|tak|before)\s*$", before) or "pehle" in after or "tak" in after[:5]:
            continue      # "busy till 6" says when not to come
        pref = bool(re.search(r"after\s*$", before)) or "baad" in after
        found.append((pref, hh))
    if not found:
        return None
    pick = [h for p, h in found if p] or [h for _, h in found]
    return _hour_slot(pick[-1])


def find_slot(t: str):
    for word, slot in SLOT_WORDS:
        if word.isascii() and word.strip().isalpha():
            if re.search(r"(?<![a-z])" + re.escape(word.strip()) + r"s?(?![a-z])", t):
                return slot
        elif word in " " + t + " ":
            return slot
    return find_time_slot(t)


# ---------------------------------------------------------------- address

def extract_pincode(text: str):
    """Return (pincode, bad_pincode). A valid Indian pincode is 6 digits and
    does not start with 0. 5- or 7-digit numbers next to a pin word, or at the
    end of an address, are treated as a mistyped pincode to be rejected."""
    six = re.findall(r"(?<!\d)([1-9]\d{5})(?!\d)", text)
    if six:
        return six[-1], None
    near_pin = re.search(PIN_WORDS.pattern + r"(\d{3,7})(?!\d)", text, re.I)
    if near_pin:
        return None, near_pin.group(2)
    tail = re.search(r"(?<!\d)(\d{5}|\d{7})\s*[.!]?\s*$", text)
    if tail:
        return None, tail.group(1)
    return None, None


def _strip_preamble(part: str) -> str:
    """'The address is wrong. It is Flat 302' -> 'Flat 302'."""
    for sep in [": ", ". ", "। ", "! "]:
        if sep in part:
            part = part.rsplit(sep, 1)[1]
    part = re.sub(r"^(it is|it's|its|my address is|address is|the address is|new address( is)?|full address( is)?|correct address( is)?)\s*[:\-]?\s*", "", part, flags=re.I)
    return part.strip()


_LM_BEFORE = re.compile(r"(?:^|\s)(near|landmark\s*[:\-]?|opposite|opp\.?|behind|next to|beside|in front of)\s+", re.I)


def extract_address(text: str):
    """Split an address message into (line1, landmark, pincode, bad_pincode).
    Works on comma-separated addresses, the way customers type them, and on
    one long line ("House 45 Sector 15 near HDFC Bank pincode 122001")."""
    pincode, bad = extract_pincode(text)
    # Take the pincode (and the word "pincode") out before splitting the rest.
    body = re.sub(PIN_WORDS.pattern + r"\d{3,7}(?!\d)", " ", text, flags=re.I)
    for num in (pincode, bad):
        if num:
            body = re.sub(r"(?<!\d)" + num + r"(?!\d)", " ", body)
    parts = [p.strip(" .-") for p in re.split(r",|\n|;", body) if p.strip(" .-")]
    if not parts:
        return None, None, pincode, bad
    parts = [_strip_preamble(p) for p in parts]
    # A phone number or "call me" is not part of the address.
    parts = [p for p in parts if p and not re.search(r"(?<!\d)[6-9]\d{9}(?!\d)|\bcall me\b|\bphone\b", p, re.I)]
    line_parts, landmark = [], None
    for p in parts:
        lm = None
        m = _LM_BEFORE.search(p)
        if m:
            head, lm = p[:m.start()].strip(" .-"), p[m.end():]
            if head and landmark is None:
                line_parts.append(head)
        for mk in LANDMARK_MARKERS_AFTER:
            if mk.strip() in p:
                lm = p.split(mk.strip())[0]
        if lm is not None:
            if landmark is None and lm.strip(" .-"):
                landmark = lm.strip(" .-")
            continue
        if landmark is None:
            line_parts.append(p.strip(" ."))
    line1 = ", ".join(x for x in line_parts if x) or None
    return line1, landmark, pincode, bad


def has_house_number(line1: str | None) -> bool:
    return bool(line1 and re.search(r"\d", line1))


# ---------------------------------------------------------------- main entry

_STOP_BAND = re.compile(r"\b(messages?|msgs?|sms|texts?|मैसेज)\b.{0,20}\b(band|बंद)\b|\b(band|बंद)\b.{0,20}\b(messages?|msgs?|sms|मैसेज)\b")


def parse(text: str) -> Parsed:
    t = _norm(text)
    if not t:
        return Parsed("unknown")

    if t in STOP_EXACT or _has(t, STOP_PHRASES) or _STOP_BAND.search(t):
        return Parsed("opt_out")
    if _has(t, ABUSE):
        return Parsed("abuse")
    if _has(t, PROMISE_ASK):
        return Parsed("promise_ask")

    # Address: a pincode-like number plus address structure, or a bare pincode.
    pincode, bad = extract_pincode(text)
    has_landmark = _has(t, LANDMARK_MARKERS_BEFORE) or any(m.strip() in t for m in LANDMARK_MARKERS_AFTER)
    if pincode or bad:
        if _has(t, ADDRESS_HINT) or has_landmark or t.count(",") >= 2:
            line1, landmark, pincode, bad = extract_address(text)
            return Parsed("address", line1=line1, landmark=landmark, pincode=pincode, bad_pincode=bad)
        # A bare pincode, e.g. a correction: "Sorry, it is 400021".
        return Parsed("address", pincode=pincode, bad_pincode=bad)
    if (_has(t, ADDRESS_HINT) or has_landmark) and ("," in t or has_landmark):
        line1, landmark, _, _ = extract_address(text)
        return Parsed("address", line1=line1, landmark=landmark)

    if _has(t, RTO):
        return Parsed("rto")
    if _has(t, PREPAID):
        return Parsed("prepaid")

    day = find_day(t)
    weekday = find_weekday(t)
    slot = find_slot(t)
    night = _has(t, NIGHT)
    nxt = _has(t, NEXT_WEEK)
    wants = _has(t, DELIVERY_VERBS)
    question = "?" in t or _has(t, QUESTION_WORDS)
    short = len(_tokens(t)) <= 5 and not question
    if slot or night or ((day is not None or weekday is not None or nxt) and (wants or short)):
        # A short reply that is just a day ("day after tomorrow", "kal") is an answer
        # to "which day?"; a long one needs a delivery word to count.
        return Parsed("reattempt", day_offset=day, weekday=weekday, slot=slot, night=night, next_week=nxt)

    if _has(t, NO_CASH):
        return Parsed("no_cash")
    if _has(t, HUMAN):
        return Parsed("human")

    # Confirmations. "no" is checked first so "nahi, galat hai" is a no.
    if _has(t, NO) and not _has(t, ["no problem", "koi baat nahi"]):
        return Parsed("no")
    if _has(re.sub(r"right (now|away)|all right now", " ", t), YES):
        return Parsed("yes")
    if wants:
        return Parsed("want_delivery")
    return Parsed("unknown")
