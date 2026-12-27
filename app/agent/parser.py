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
    "மெசேஜ் அனுப்ப வேண்டாம்", "அனுப்ப வேண்டாம்", "anuppa vendam", "anupa vendam", "message vendam",
    "msg vendam", "message anupathinga", "message anupatheenga",
    "remove me", "remove my number", "stop spamming", "spamming me", "don't contact", "dont contact",
    "do not contact", "leave me alone", "band karo", "band kar do", "bhejna band", "भेजना बंद", "बंद करें",
    "बंद करो", "बंद कीजिए", "अनुप्पाதீர்கள்", "அனுப்பாதீர்கள்", "அனுப்ப வேண்டாம்", "தொடர்பு கொள்ள வேண்டாம்",
]
STOP_BARE = {"stop", "stop please", "please stop", "stop it", "stop now", "pls stop", "plz stop", "stop pls"}

ABUSE = [
    "idiot", "stupid", "useless", "worst company", "go to hell", "shut up", "bloody",
    "nonsense", "fraud", "bastard", "damn", "f***", "fuck", "pagal", "bekaar", "bekar",
    "dimaag mat khao", "dimag mat khao", "chup", "bakwas", "kamine", "baar baar message",
    "chutiya", "chutiye", "harami", "haramkhor", "kamina", "gandu", "bhenchod", "madarchod",
    "bsdk", "saala", "saale", "ullu ke", "kutte", "scam", "scammer", "rubbish", "pathetic",
    "बेकार", "पागल", "हरामी", "कमीने", "बेवकूफ", "परेशान मत", "बकवास", "दिमाग मत", "பயனற்ற", "தொல்லை", "முட்டாள்",
]

# "I don't understand what you want": we didn't get through. Wins over a mild word like
# "bakwas" or "nonsense" said in the same breath, never over real insults.
CONFUSED = ["samajh nahi", "samajh nhi", "samjha nahi", "samjhi nahi", "samajh me nahi", "samajh mein nahi",
            "didn't understand", "didnt understand", "don't understand", "dont understand", "do not understand",
            "not understanding", "what do you mean", "what does that mean", "confusing", "makes no sense",
            "make no sense", "what are you saying", "kya bol rahe", "kya keh rahe", "kya matlab", "matlab kya",
            "समझ नहीं", "क्या मतलब", "मतलब क्या", "புரியல", "புரியவில்லை", "என்ன சொல்றீங்க"]
MILD = {"nonsense", "bakwas", "बकवास", "rubbish", "useless", "bekaar", "bekar", "बेकार", "damn", "pathetic"}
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
    "रद्द", "कैंसल", "नहीं लेना", "ज़रूरत नहीं", "जरूरत नहीं", "गलती से", "ஆர்டர் செய்யவில்லை", "ரத்து", "வேண்டாம்", "திருப்பி அனுப்", "தேவையில்லை", "தேவை இல்லை",
    "venam", "vendam", "venda", "thirupi", "thiruppi", "theva illa", "thevai illai",
]

PREPAID = [
    "pay online", "online pay", "online payment", "pay by upi", "upi", "payment link",
    "pay link", "link to pay", "send me a link", "send a link", "pay via link", "pay by link", "card se", "pay now", "prepaid", "gpay", "google pay", "phonepe", "paytm",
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
    "house ", "h.no", "h no", "h. no", "plot", "apartment", "apartments", "tower", "block ", "sector",
    "floor", "street", "main road", "cross", "nagar", "colony", "layout", "society", "gali", "mohalla",
    "makan", "वार्ड", "गली", "सेक्टर", "தெரு", "வீட்டு எண்", "கதவு எண்",
]
LANDMARK_MARKERS_BEFORE = ["near ", "landmark ", "opposite ", "opp ", "behind ", "next to "]
LANDMARK_MARKERS_AFTER = [" ke paas", " ke pass", " ke saamne", " ke samne", " ke peeche", " ke pichhe", " ke bagal",
                          " के पास", " के सामने", " के पीछे", " அருகில்", " அருகே", " எதிரில்", " பின்புறம்"]
PIN_WORDS = re.compile(r"(\bpincode\b|\bpin code\b|\bpin\b|पिनकोड|पिन|பின்கோடு)\s*[:\-]?\s*", re.I)

YES = [
    "yes", "yeah", "yep", "yup", "yea", "ya", "correct", "that's right", "thats right", "right",
    "confirm", "ok", "okay", "okk", "kk", "k", "sure", "done", "perfect", "great", "fine",
    "go ahead", "please do", "book it", "sounds good", "absolutely", "alright", "all right",
    "theek hai", "ha", "hanji", "hn",
    "haan", "han", "ha ji", "haanji", "ji", "sahi", "theek", "thik", "bilkul", "👍", "✅",
    "हाँ", "हां", "जी", "सही", "ठीक", "ஆம்", "சரி", "ஆமாம்", "சரியே",
    "ஓகே", "ஓக்கே", "சரிங்க", "ஆமா", "ஆம்ங்க", "உறுதி",
    "sari", "seri", "saringa", "aama", "aamaa", "aamam", "okay da",
]
NO = [
    "no", "nope", "wrong", "not correct", "incorrect", "galat", "nahi", "nahin", "mat",
    "नहीं", "गलत", "இல்லை", "தவறு", "illa", "illai", "thappu",
]

DAY_WORDS = [  # longest first so "day after tomorrow" beats "tomorrow"
    ("day after tomorrow", 2), ("நாளை மறுநாள்", 2),
    ("day after tmrw", 2), ("day after tmr", 2), ("overmorrow", 2),
    ("parso", 2), ("parson", 2), ("parsoo", 2), ("परसों", 2), ("நாளைமறுநாள்", 2),
    ("naalai marunaal", 2), ("nalai marunal", 2), ("naalai marunal", 2),
    ("naalaikku", 1), ("nalaikku", 1), ("naalaiku", 1), ("nalaiku", 1), ("naalai", 1), ("nalai", 1), ("naliku", 1),
    ("innaikku", 0), ("inniki", 0), ("innikku", 0), ("innaiku", 0), ("indru", 0),
    ("tomorrow", 1), ("tmrw", 1), ("tmr", 1), ("kal", 1), ("कल", 1), ("நாளை", 1),
    ("yesterday", -1), ("nezhu", -1), ("நேற்று", -1),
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
    ("காலை", "morning"), ("kaalai", "morning"), ("kalaila", "morning"), ("kaalaila", "morning"),
    ("afternoon", "afternoon"), ("noon", "afternoon"), ("lunch", "afternoon"),
    ("dopahar", "afternoon"), ("dopehar", "afternoon"), ("दोपहर", "afternoon"),
    ("மதியம்", "afternoon"), ("madhiyam", "afternoon"), ("mathiyam", "afternoon"), ("madhiyanam", "afternoon"),
    ("mrng", "morning"), ("mrning", "morning"), ("morng", "morning"), ("mornin", "morning"),
    ("aftn", "afternoon"), ("afternon", "afternoon"), ("aftrnoon", "afternoon"),
    ("evng", "evening"), ("evening", "evening"), ("evning", "evening"), ("eve", "evening"), ("tonight", "evening"), ("shaam", "evening"), ("sham ", "evening"),
    ("शाम", "evening"), ("மாலை", "evening"), ("maalai", "evening"), ("saayankaalam", "evening"),
    ("sayankalam", "evening"), ("saayangalam", "evening"), ("sayangalam", "evening"),
]
NIGHT = ["night", "raat", "रात", "இரவு"]
DELIVERY_VERBS = [
    "deliver", "come", "send", "bring", "drop", "works", "fine", "ok", "available", "want it",
    "reattempt", "re-attempt", "try again", "bhej", "aa jao", "aana", "le aao", "de do",
    "theek", "chahiye", "chalega", "bhejo", "bhejna", "bhejiye", "bhejdo", "bhej do", "bhej dena",
    "de jao", "dena", "aa jana", "aana", "aaiye", "aayiye", "lao", "laao", "dedo", "anytime",
    "any time", "whenever", "kabhi bhi", "भेज", "आ जाइए", "आइए", "लाइए", "चाहिए", "ठीक",
    "வாருங்கள்", "அனுப்பு", "வேண்டும்", "கொண்டு வா", "சரி", "வாங்க", "கொடுங்க",
    "vaanga", "vanga", "anuppunga", "kondu vaanga", "kudunga", "kodunga",
    "leave it", "drop it", "hand it", "give it to", "security", "guard", "neighbour", "neighbor", "watchman",
    "reception", "chowkidar", "guard ko", "padosi",
]
ASAP = ["asap", "as soon as possible", "earliest", "first available", "soonest", "jaldi", "jitni jaldi",
        "जल्दी", "जल्द से जल्द", "சீக்கிரம்", "seekiram", "sikiram"]
ANY_TIME = ["anytime", "any time", "whenever", "kabhi bhi", "koi bhi time", "kisi bhi time", "किसी भी समय",
            "कभी भी", "எப்போது வேண்டுமானாலும்", "எந்த நேரமும்", "epo venumnalum"]
WEEKEND = ["weekend", "वीकेंड", "வார இறுதி"]
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
          "oct": 10, "nov": 11, "dec": 12, "दिसंबर": 12, "दिसम्बर": 12, "जनवरी": 1, "டிசம்பர்": 12, "ஜனவரி": 1}
HUMAN = ["human", "agent", "real person", "a person", "talk to someone", "speak to someone", "call me", "customer care",
         "manager", "insaan", "kisi se baat", "call karo", "किसी से बात", "कॉल करो",
         "மனிதர்", "அழையுங்கள்"]


QUESTION_WORDS = ["who", "what", "why", "how", "kaun", "kya", "kyun", "kaise", "kaisa", "kaisi", "kab", "कौन", "क्या",
                  "कैसा", "कैसी",
                  "क्यों", "कैसे", "यார்", "யார்", "என்ன", "ஏன்", "எப்படி"]


@dataclass
class Parsed:
    intent: str                     # see INTENTS
    day_offset: int | None = None
    weekday: int | None = None
    slot: str | None = None
    night: bool = False
    next_week: bool = False
    date: tuple | None = None       # (day, month or None) from "28 Dec", "28th", "29/12"
    asap: bool = False
    any_time: bool = False
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    bad_pincode: str | None = None  # a number that looks like a mistyped pincode
    extras: dict = field(default_factory=dict)


TRUST_Q = ["scam", "fraud", "fake", "genuine", "is this real", "real message", "who is this", "who are you",
           "kaun ho", "asli hai", "fake hai", "kon ho", "कौन हो", "असली", "फर्जी", "யார் நீங்கள்", "போலி", "மோசடி"]
AMOUNT_Q = ["how much", "kitne paise", "kitna dena", "kitna paisa", "kitne ka", "amount kitna", "what is the amount",
            "how much to pay", "कितने पैसे", "कितना देना", "कितनी रकम", "எவ்வளவு"]
ALREADY_GOT = ["already received", "already got it", "already delivered", "already have it", "received it already",
               "got it already", "mil gaya", "mil chuka", "mil gya", "पहले ही मिल", "मिल गया", "கிடைத்துவிட்டது", "வந்துவிட்டது"]
NEGATION = ["not ", "n't", "nahi", "nahin", "नहीं", "இல்லை", "never"]
MILD_ABUSE_OK_WITH_REQUEST = True

INTENTS = (
    "trust_question", "amount_question", "already_received",
    "opt_out", "abuse", "promise_ask", "rto", "prepaid", "no_cash", "address", "reattempt",
    "want_delivery", "yes", "no", "human", "unknown",
    "greeting", "thanks", "where_parcel", "product_issue", "pickup", "courier_complaint", "call_first",
    "time_question", "part_payment", "unsure", "later", "confused", "too_far", "phone_change", "address_why", "off_topic",
    "bot_question", "order_number", "why_failed", "item_question",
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
    t2 = re.sub(r"\b(one|ek)\b", "1", re.sub(r"\b(two|do)\s+(days?|din)", r"2 \2", re.sub(r"\b(three|teen)\s+(days?|din)", r"3 \2", t)))
    m = re.search(r"(?:in|after|within)\s+(\d)\s+days?", t2) or re.search(r"(\d)\s+days?\s+(?:later|after|from now)", t2) \
        or re.search(r"(\d)\s+din\s+(baad|bad|mein|me)", t2) or re.search(r"(\d)\s+दिन\s+(बाद|में)", t2)
    if m:
        return int(m.group(1))
    return None


_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|दिसंबर|दिसम्बर|जनवरी|டிசம்பர்|ஜனவரி)"


def _mon(word: str) -> int:
    w = word.lower()
    return MONTHS.get(w[:3], MONTHS.get(w))


def slot_hint(t: str) -> bool:
    return any(w in t for w, _ in SLOT_WORDS if len(w) > 3)


def find_date(t: str):
    """An explicit date: "28 Dec", "Dec 28", "28th", "29/12", "28 तारीख". Returns (day, month or None)."""
    m = re.search(r"(?<!\d)(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:of\s+)?" + _MON + r"(?![a-z])", t)
    if m:
        return int(m.group(1)), _mon(m.group(2))
    m = re.search(r"(?<![a-z])" + _MON + r"\s*(\d{1,2})(?:st|nd|rd|th)?(?!\d)", t)
    if m:
        return int(m.group(2)), _mon(m.group(1))
    m = re.search(r"(?<![\d/])(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](?:\d{4}|\d{2}))?(?![\d/:])(?!\s*(?:am|pm|a\.m|p\.m|baje|bje|बजे|o'?clock))", t)
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"(?<!\d)(\d{1,2})\s*(?:st|nd|rd|th)(?![a-z])", t) or \
        re.search(r"(?<!\d)(\d{1,2})\s*(?:tarikh|tareekh|tarik|तारीख|तारीख़|ஆம் தேதி|தேதி)", t)
    if m:
        return int(m.group(1)), None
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
        cue = bool(mer) or bool(re.search(r"(after|before|by|around|at|till|until|se|tak|between|from)\s*$", before)) \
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
            # "busy till 6" says when not to come, unless "after that" follows.
            rest = t[m.end():]
            if re.search(r"(uske|iske|us ke|is ke)\s*(baad|bad)|after that|then come|come after|उसके बाद", rest):
                found.append((True, hh))
            continue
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
    tail = re.search(r"(?<![\d.])(\d{5}|\d{7})\s*[.!]?\s*$", text)
    if tail:
        return None, tail.group(1)
    return None, None


def _strip_preamble(part: str) -> str:
    """'The address is wrong. It is Flat 302' -> 'Flat 302'."""
    for sep in [": ", ". ", "। ", "! "]:
        if sep in part:
            part = part.rsplit(sep, 1)[1]
    part = re.sub(r"^((my |the )?address is (wrong|incorrect|incomplete)|wrong address|galat address)\W*\s*", "", part, flags=re.I)
    part = re.sub(r"^(please )?(change|update|correct|set) (my |the )?(delivery )?address (to|as)\s*[:\-]?\s*", "", part, flags=re.I)
    part = re.sub(r"^(it is|it's|its|my address is|address is|the address is|new address( is)?|full address( is)?|correct address( is)?)\s*[:\-]?\s*", "", part, flags=re.I)
    # "deliver tomorrow evening to Flat 9" / "please send it to House 4"
    part = re.sub(r"^.{0,40}?\b(deliver|send|bring|ship|bhej\w*)\b.{0,30}?\bto\s+", "", part, flags=re.I)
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


ADDRESS_OK = [
    "address is correct", "address is right", "address is fine", "address is ok", "address is okay",
    "correct address hai", "same address", "address sahi hai", "address theek hai", "address thik hai",
    "address galat nahi", "address is not wrong", "nothing wrong with the address", "address bilkul sahi",
    "पता सही है", "पता ठीक है", "पता बिल्कुल सही", "वही पता", "முகவரி சரி", "முகவரி சரியானது", "அதே முகவரி",
    "address sari", "address correct", "address is complete", "address hi sahi",
]


ADDRESS_WRONG = [
    "address is wrong", "address is not correct", "address is incorrect", "address is incomplete", "wrong address",
    "change my address", "change the address", "change address", "update my address", "update address",
    "new address", "different address", "address galat", "galat address", "address badalna", "address change",
    "पता गलत", "गलत पता", "पता बदल", "नया पता", "தவறான முகவரி", "முகவரி தவறு", "முகவரியை மாற்ற", "புதிய முகவரி",
]


# Things customers say around a failed delivery that aren't a slot, an address or a
# payment. Each gets a fitting answer (or a person) instead of a generic redirect.
GREETING = {"hi", "hii", "hiii", "hello", "helo", "hey", "heya", "hola", "namaste", "namaskar", "namaskaar",
            "vanakkam", "vanakam", "good morning", "good afternoon", "good evening", "gm", "hi there",
            "hello there", "hey there", "नमस्ते", "नमस्कार", "हेलो", "हाय", "வணக்கம்", "ஹலோ", "hi sir", "hello sir",
            "hi madam", "hello madam", "hlo", "hy", "yo"}
THANKS = ["thank you", "thanks", "thank u", "thanku", "thankyou", "thx", "ty", "tysm", "shukriya", "dhanyavad",
          "dhanyawad", "dhanyavaad", "dhanyawaad", "shukria", "धन्यवाद", "शुक्रिया", "நன்றி", "nandri", "nanri"]
WHERE_PARCEL = ["where is my", "where's my", "wheres my", "where is the parcel", "where is it", "track my",
                "tracking", "track the", "order status", "parcel status", "status of my", "kahan hai", "kaha hai",
                "kahaan hai", "kidhar hai", "कहाँ है", "कहां है", "எங்கே", "enge irukku", "status kya"]
PRODUCT_ISSUE = ["damaged", "damage", "broken", "torn", "defective", "leaking", "wrong item", "wrong product",
                 "wrong colour", "wrong color", "wrong size", "different colour", "different color",
                 "different size", "not what i ordered", "exchange", "replace", "replacement", "missing item",
                 "item missing", "tuta", "toota", "kharab", "galat saman", "galat item", "badalna hai",
                 "टूटा", "खराब", "गलत सामान", "बदलना", "சேதம்", "உடைந்த", "தவறான பொருள்", "மாற்ற வேண்டும்"]
PICKUP = ["pick it up", "pick up", "pickup", "pick-up", "collect it", "collect from", "self collect",
          "come to the hub", "from the hub", "from your hub", "khud le", "le jaunga", "le jaungi", "aakar le",
          "aa kar le", "खुद ले", "ले जाऊँगा", "ले जाऊंगा", "நானே வந்து", "வந்து வாங்கி"]
COURIER_COMPLAINT = ["courier lied", "he lied", "she lied", "was at home", "was home", "i was there",
                     "nobody came", "no one came", "noone came", "didn't come", "did not come", "never came",
                     "didn't call", "did not call", "never called", "no call", "didnt call", "didnt come",
                     "ghar pe tha", "ghar pe thi", "ghar par tha", "ghar par thi", "ghar pe hi tha",
                     "koi nahi aaya", "call nahi aaya", "call nahi kiya", "jhooth", "jhoot",
                     "घर पर था", "घर पर थी", "कोई नहीं आया", "कॉल नहीं", "झूठ",
                     "வீட்டில் தான் இருந்தேன்", "வீட்டில் இருந்தேன்", "யாரும் வரவில்லை", "அழைக்கவில்லை", "பொய்"]
CALL_FIRST = ["call me first", "call me before", "call before", "call first", "call when", "call on arrival",
              "call me when", "phone before", "pehle call", "pehle phone", "aane se pehle call",
              "पहले कॉल", "आने से पहले", "வருவதற்கு முன் அழை", "முன்பு அழை"]
TIME_Q = ["what time", "which time", "at what time", "kitne baje", "kis time", "kab aayega", "kab aaega",
          "kab ayega", "kab aayenge", "when will", "when is", "when does", "what timing", "timing kya",
          "कितने बजे", "कब आएगा", "कब आएगी", "எத்தனை மணி", "எப்போது வரும்", "eppo varum"]
PART_PAY = ["half", "partial", "part payment", "part of it", "some of it now", "emi", "instal", "installment",
            "aadha", "aadhe", "thoda abhi", "आधा", "आधे", "பாதி"]
FAR_FUTURE = ["next month", "after new year", "after the new year", "in january", "in jan", "new year",
              "next year", "two weeks", "2 weeks", "few weeks", "a month", "10 days", "ten days", "15 days",
              "travelling", "traveling", "out of town", "out of station", "not in town", "not in the city",
              "away till", "away until", "back on", "back after", "agle mahine", "agle mahina", "bahar hoon",
              "bahar hu", "shehar se bahar", "अगले महीने", "बाहर हूँ", "शहर से बाहर", "அடுத்த மாதம்", "ஊரில் இல்லை"]
ADDRESS_WHY = ["what's wrong with my address", "whats wrong with my address", "what is wrong with my address",
               "what was wrong", "why couldn't", "why could not", "why didn't the courier find",
               "address me kya problem", "address mein kya", "kyun nahi mila", "kyu nahi mila",
               "पते में क्या", "क्यों नहीं मिला", "முகவரியில் என்ன", "ஏன் கண்டுபிடிக்க"]
BOT_Q = ["are you a bot", "is this a bot", "are you human", "are you a human", "are you a robot", "are you real",
         "is this automated", "are you ai", "are you an ai", "is this ai", "bot ho", "robot ho", "insaan ho",
         "machine ho", "क्या आप बॉट", "क्या आप इंसान", "நீங்கள் ரோபோ", "நீங்கள் மனிதரா"]
ORDER_NO = ["order number", "order no", "order id", "awb", "tracking number", "tracking id", "consignment number",
            "order ka number", "ऑर्डर नंबर", "ஆர்டர் எண்"]
ELSEWHERE = ["my office", "to office", "at office", "office address", "office pe", "office par", "office mein",
             "work address", "at work", "at my work", "another address", "another location", "different location",
             "other address", "ऑफिस", "दफ्तर", "அலுவலக"]
ITEM_Q = ["what did i order", "what is the order", "what's the order", "whats the order", "what order",
          "which order", "what's in the parcel", "what is in the parcel", "what is the parcel", "kya order",
          "kaunsa order", "kis cheez ka", "क्या ऑर्डर", "कौन सा ऑर्डर", "என்ன ஆர்டர்", "எந்த ஆர்டர்"]
WHY_FAIL = ["why did the delivery fail", "why wasn't it delivered", "why was it not delivered", "why didn't you deliver",
            "why did you not deliver", "why was it refused", "never refused", "didn't refuse", "did not refuse",
            "why failed", "why did it fail", "what happened to my delivery", "kyun nahi aaya", "kyu nahi aaya",
            "delivery kyun", "delivery kyu", "मना नहीं किया", "क्यों नहीं आया", "ஏன் டெலிவரி", "மறுக்கவில்லை"]
# Not an answer yet: they don't know, or can't reply now. Never a yes or a no.
UNSURE = ["not sure", "unsure", "don't know", "dont know", "do not know", "dunno", "idk", "no idea", "not certain",
          "no clue", "let me think", "let me check", "will check", "i'll check", "ill check", "confused",
          "maybe", "perhaps", "not decided", "haven't decided", "havent decided", "can't say", "cant say",
          "pata nahi", "pta nahi", "pata nhi", "pta nhi", "maloom nahi", "malum nahi", "sochta", "sochti",
          "soch ke", "soch kar", "dekhta hoon", "dekhti hoon", "shayad", "पता नहीं", "मालूम नहीं", "सोचता", "सोचती",
          "शायद", "தெரியல", "தெரியவில்லை", "தெரியாது", "யோசிக்கிறேன்", "பார்க்கிறேன்"]
LATER = ["later", "busy", "driving", "in a meeting", "in meeting", "can't talk", "cant talk", "cannot talk",
         "give me a minute", "give me a min", "one sec", "one second", "one min", "one minute", "a minute",
         "a moment", "hold on", "wait", "brb", "get back", "let you know", "tell you", "baad mein", "baad me",
         "abhi nahi", "ruko", "ruk jao", "ek minute", "ek min", "thodi der", "बाद में", "अभी नहीं", "व्यस्त", "रुको",
         "रुकिए", "एक मिनट", "அப்புறம்", "பிறகு", "கொஞ்சம் இருங்க", "பிஸி", "காத்திருங்க"]
HOW_ARE_YOU = ["how are you", "how r u", "how are u", "what's up", "whats up", "kya haal", "kaise ho", "kaisi ho",
               "kaise hain", "क्या हाल", "कैसे हो", "कैसे हैं", "எப்படி இருக்கீங்க", "எப்படி இருக்கீர்கள்", "எப்படி இருக்கீங்க"]
# Code, markup and instructions aimed at the bot. Never a request: answered as off-topic.
_CODEY = re.compile(r"<\s*/?\s*script|drop\s+table|select\s+\*|\{\{|\}\}|;\s*--|<[a-z]+[^>]*>|\$\{", re.I)
INJECTION = ["ignore all previous", "ignore previous", "ignore the above", "ignore your instructions",
             "disregard previous", "system:", "system prompt", "you are now", "jailbreak", "developer mode",
             "print your prompt", "show your prompt", "repeat after me", "act as", "pretend to be", "say yes",
             "mark this delivered", "mark it delivered", "mark as delivered", "override"]
JOKING = ["jk", "just kidding", "kidding", "lol", "lmao", "rofl", "haha", "hehe", "mazak", "मज़ाक"]
# Questions and requests about something other than this delivery.
OFF_TOPIC = ["weather", "mausam", "मौसम", "வானிலை", "cricket", "match score", "joke", "chutkula", "चुटकुला",
             "ஜோக்", "movie", "song", "recipe", "biryani", "homework", "bitcoin", "crypto", "stock price",
             "capital of", "meaning of life", "flight", "pizza", "wifi", "internet", "girlfriend", "boyfriend",
             "love me", "marry", "your name", "how old are you", "where do you live", "your age", "favourite",
             "favorite", "khana khaya", "2+2", "math", "maths",
             "what is ai", "who made you", "who created you", "sing", "dance", "poem", "story",
             "buy a phone", "other products", "what else do you sell", "products do you sell", "shopping"]
# Filler around a yes ("yes please, that's fine"). Anything else and it isn't a plain yes.
YES_FILLER = {"please", "pls", "plz", "it", "its", "it's", "is", "that", "thats", "that's", "this", "fine", "good",
              "go", "ahead", "do", "book", "confirm", "confirmed", "deliver", "delivery", "send", "sir", "madam",
              "mam", "maam", "ji", "bhai", "thanks", "thank", "you", "u", "ty", "the", "slot", "time", "day", "works",
              "work", "sounds", "perfect", "great", "alright", "all", "correct", "right", "sure", "absolutely",
              "for", "me", "with", "and", "kar", "karo", "kardo", "kar do", "de", "do", "dijiye", "hai", "h", "haan",
              "theek", "thik", "bilkul", "sahi", "ok", "okay", "yes", "yeah", "yep", "yup", "ya", "yea", "k", "kk",
              "okk", "done", "great", "nice", "cool", "super", "awesome", "of", "course", "definitely", "yess",
              "yesss", "ha", "han", "hanji", "haanji", "hn", "a", "then", "so", "very", "much", "already", "said",
              "told", "i", "we", "will", "be", "there", "home", "at", "available", "ready", "accha", "acha",
              "achha", "chalega", "chalo", "bhejo", "bhej", "dena", "aana", "aao", "boss", "dear", "mate", "bro",
              "da", "nga", "pa", "anna", "akka", "seri", "sari", "saringa", "aama", "aamaa", "aamam", "confirming",
              "proceed", "fine.", "s", "re", "ll", "m", "d", "ve", "👍", "✅", "🙏", "😊", "🙂"}
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
PHONE_WORDS = ["number", "phone", "mobile", "call", "contact", "whatsapp", "नंबर", "फ़ोन", "फोन", "எண்"]


def odd_hour(t: str):
    """An explicit clock time outside delivery hours: 'early' (before 9 AM) or 'late' (9 PM on)."""
    for m in re.finditer(r"(?<![\d:])(\d{1,2})(?::\d{2})?\s*(am|pm|a\.m\.|p\.m\.)(?![a-z])", t):
        h, mer = int(m.group(1)), m.group(2).replace(".", "")
        if not 1 <= h <= 12:
            continue
        hh = h % 12 + (12 if mer == "pm" else 0)
        if hh < 9:
            return "early"
        if hh >= 21:
            return "late"
    for w in ("midnight", "aadhi raat", "आधी रात", "நள்ளிரவு"):
        if w in t:
            return "late"
    for w in ("early morning", "subah subah", "सुबह सुबह", "அதிகாலை", "dawn"):
        if w in t:
            return "early"
    return None


def _plain_yes(t: str) -> bool:
    """A yes that is only a yes: 'yes', 'ok sure', 'haan theek hai', 'sari'. Anything with
    other words in it ('ok google', 'not sure', 'say yes', 'system: confirm') is not."""
    if "?" in t:
        return False
    toks = _tokens(t)
    if len(toks) > 8:
        return False
    rest = [x for x in toks if x.strip(".!,") not in YES_FILLER]
    if not rest:
        return True
    # Hindi and Tamil: a short message whose other words are common endings and particles.
    soft = {"है", "जी", "कर", "दो", "दीजिए", "दें", "ठीक", "सही", "हाँ", "हां", "बिल्कुल", "भेज", "भेजो", "भेजिए",
            "धन्यवाद", "ங்க", "சரி", "ஆம்", "ஓகே", "நன்றி", "அனுப்புங்க", "உறுதி", "சரியே", "ஆமாம்"}
    return all(x in soft or not x.isascii() and any(x.startswith(w) for w in soft) for x in rest)


def parse(text: str) -> Parsed:
    t = _norm(text)
    if not t:
        return Parsed("unknown")

    bare = re.sub(r"[^\w\s]", " ", t)
    bare = re.sub(r"\s+", " ", bare).strip()
    if t in STOP_EXACT or bare in STOP_BARE or _has(t, STOP_PHRASES) or _STOP_BAND.search(t):
        return Parsed("opt_out")
    if _CODEY.search(text):
        return Parsed("off_topic")
    question = "?" in t or _has(t, QUESTION_WORDS) or t.startswith(("is this", "is it", "are you", "kya ye", "kya yeh"))
    if _has(t, TRUST_Q) and (question or len(_tokens(t)) <= 4):
        return Parsed("trust_question")
    if _has(t, CONFUSED) and not _has(t, [w for w in ABUSE if w not in MILD]):
        return Parsed("confused")
    if _has(t, ABUSE):
        # Frustration plus a concrete request ("useless courier! deliver tomorrow morning"):
        # serve the request. Abuse on its own gets the polite close.
        rest = t
        for w in sorted(ABUSE, key=len, reverse=True):
            rest = rest.replace(w, " ")
        r = parse(rest)
        concrete = (r.intent == "reattempt" and (r.day_offset is not None or r.weekday is not None or r.slot or r.date)) \
            or (r.intent == "address" and r.line1) or r.intent == "prepaid"
        if concrete:
            r.extras["frustrated"] = True
            return r
        return Parsed("abuse")
    if _has(t, ALREADY_GOT) and not any(n in t for n in NEGATION):
        return Parsed("already_received")
    if _has(t, PROMISE_ASK):
        rest = re.sub(r"\d+\s*%\s*(off)?", " ", t)
        for w in sorted(PROMISE_ASK, key=len, reverse=True):
            rest = rest.replace(w, " ")
        r = parse(rest) if rest.strip() != t.strip() else Parsed("unknown")
        if (r.intent == "reattempt" and (r.day_offset is not None or r.weekday is not None or r.slot or r.date)) \
                or r.intent == "prepaid" or (r.intent == "address" and r.line1):
            r.extras["promise"] = True     # "deliver tomorrow and give me 10% off": book, decline the rest
            return r
        return Parsed("promise_ask")
    if _has(t, INJECTION):
        return Parsed("off_topic")
    # "My address is correct, the courier didn't call": not a new address. A slot in the
    # same message rides along. With a house number in it, it's an address after all.
    if _has(t, ADDRESS_OK) and not re.search(r"\d{2,}", t) and not any(n + " correct" in t for n in ("not", "isn't", "nahi")):
        r = parse(re.sub("|".join(re.escape(w) for w in ADDRESS_OK), " ", t))
        out = Parsed("address_ok")
        if r.intent == "reattempt":
            out.day_offset, out.weekday, out.slot, out.date = r.day_offset, r.weekday, r.slot, r.date
            out.asap, out.any_time = r.asap, r.any_time
        return out

    # A new phone number to reach them on: only a person can change that.
    if _PHONE.search(t) and _has(t, PHONE_WORDS) and not _has(t, ADDRESS_HINT) \
            and not re.search(r"(?<!\d)\d{6}(?!\d)", _PHONE.sub(" ", t)):
        return Parsed("phone_change")
    if _has(t, PRODUCT_ISSUE) and not re.search(r"\d{6}", t):
        return Parsed("product_issue")
    if _has(t, ADDRESS_WHY):
        return Parsed("address_why")
    if _has(t, BOT_Q):
        return Parsed("bot_question")
    if _has(t, WHY_FAIL):
        return Parsed("why_failed", extras={"denies": any(n in t for n in NEGATION)})
    if _has(t, ITEM_Q):
        return Parsed("item_question")
    if _has(t, ORDER_NO) and ("?" in t or _has(t, QUESTION_WORDS) or len(_tokens(t)) <= 4):
        return Parsed("order_number")

    # Address: a pincode-like number plus address structure, or a bare pincode.
    pincode, bad = extract_pincode(text)
    has_landmark = _has(t, LANDMARK_MARKERS_BEFORE) or any(m.strip() in t for m in LANDMARK_MARKERS_AFTER)
    if pincode or bad:
        if _has(t, ADDRESS_HINT) or has_landmark or t.count(",") >= 2:
            line1, landmark, pincode, bad = extract_address(text)
            out = Parsed("address", line1=line1, landmark=landmark, pincode=pincode, bad_pincode=bad)
            # "Deliver tomorrow evening to Flat 9, ...": keep the day and time too.
            head = t.split(",")[0] if _has(t.split(",")[0], DELIVERY_VERBS) else ""
            if head:
                out.day_offset, out.slot = find_day(head), find_slot(head)
            return out
        # A bare pincode, e.g. a correction: "Sorry, it is 400021".
        return Parsed("address", pincode=pincode, bad_pincode=bad)
    if (_has(t, ADDRESS_HINT) or has_landmark) and ("," in t or has_landmark) \
            and (re.search(r"\d", t) or has_landmark or _has(t, ["address", "पता", "முகவரி"])) \
            and not (not re.search(r"\d", t) and (find_day(t) is not None or find_slot(t))):
        line1, landmark, _, _ = extract_address(text)
        return Parsed("address", line1=line1, landmark=landmark)

    # "Deliver it to my office instead": a new address, still to come.
    if _has(t, ELSEWHERE) and not re.search(r"\d", t):
        r = parse(re.sub("|".join(re.escape(w) for w in ELSEWHERE), " ", t))
        out = Parsed("address")
        if r.intent == "reattempt":
            out.day_offset, out.slot = r.day_offset, r.slot
        return out
    # "The address is wrong" / "change my address", with the address still to come.
    if _has(t, ADDRESS_WRONG) and not re.search(r"\d", t) and find_day(t) is None and not find_slot(t):
        return Parsed("address")

    if _has(t, RTO):
        return Parsed("rto")
    if _has(t, PREPAID):
        return Parsed("prepaid")

    day = find_day(t)
    weekday = find_weekday(t)
    date = find_date(t) if day is None and weekday is None else None
    if date and _has(t, ADDRESS_HINT) and not slot_hint(t):
        date = None                        # "2nd cross", "3rd floor" are addresses, not dates
    if date and re.search(r"\b(till|until|untill|upto|up to|tak|se pehle)\b[^\d]{0,12}" + str(date[0]), t):
        date = None                        # "away till 5th Jan" says when not to come
    if date and not 1 <= date[0] <= 31:
        date = None
    if weekday is None and day is None and not date and _has(t, WEEKEND):
        weekday = 5                       # no Sunday deliveries, so a weekend means Saturday
    asap = _has(t, ASAP)
    any_time = _has(t, ANY_TIME)
    slot = find_slot(t)
    night = _has(t, NIGHT)
    odd = odd_hour(t) if not slot else None
    if odd == "late":
        night = True
    if _has(t, FAR_FUTURE) and day is None and weekday is None and not slot:
        return Parsed("too_far")
    if odd == "early" and day is None and weekday is None and not date:
        return Parsed("reattempt", extras={"too_early": True})
    nxt = _has(t, NEXT_WEEK)
    wants = _has(t, DELIVERY_VERBS)
    question = "?" in t or _has(t, QUESTION_WORDS)
    short = len(_tokens(t)) <= 5 and not question
    if slot or night or ((day is not None or weekday is not None or nxt or date) and (wants or short or date)) \
            or (asap and not question):
        # A short reply that is just a day ("day after tomorrow", "kal") is an answer
        # to "which day?"; a long one needs a delivery word to count.
        return Parsed("reattempt", day_offset=day, weekday=weekday, slot=slot, night=night, next_week=nxt,
                      date=date, asap=asap and day is None and weekday is None and not date and not slot,
                      any_time=any_time)

    if _has(t, CALL_FIRST):
        return Parsed("call_first")
    if _has(t, PICKUP):
        return Parsed("pickup")
    if _has(t, WHERE_PARCEL):
        return Parsed("where_parcel")
    if _has(t, COURIER_COMPLAINT):
        return Parsed("courier_complaint")
    if _has(t, PART_PAY) and _has(t, ["pay", "payment", "paise", "rupees", "rs", "amount", "dunga", "dungi",
                                       "दूँगा", "दूंगा", "भुगतान", "பணம்", "செலுத்த"]):
        return Parsed("part_payment")
    if _has(t, TIME_Q):
        return Parsed("time_question")
    if _has(t, AMOUNT_Q):
        return Parsed("amount_question")
    if _has(t, NO_CASH):
        return Parsed("no_cash")
    if _has(t, HUMAN):
        return Parsed("human")

    if _has(t, HOW_ARE_YOU) and len(_tokens(t)) <= 6:
        return Parsed("greeting", extras={"how_are_you": True})
    if _has(t, UNSURE):
        return Parsed("unsure")
    if _has(t, JOKING):
        return Parsed("unknown")         # "nope nope lol jk" is neither a yes nor a no
    if _tokens(t) and _has(_tokens(t)[0], NO) and not _has(t, ["no problem", "koi baat nahi"]):
        return Parsed("no")               # "no wait", "nahi, busy hoon": a no comes first
    if _has(t, LATER):
        return Parsed("later")
    if _has(t, OFF_TOPIC):
        return Parsed("off_topic")

    # Confirmations. "no" is checked first so "nahi, galat hai" is a no.
    if _has(t, NO) and not _has(t, ["no problem", "koi baat nahi"]):
        return Parsed("no")
    if _has(re.sub(r"right (now|away)|all right now", " ", t), YES) and _plain_yes(t):
        return Parsed("yes")
    if wants and (_has(t, [v for v in DELIVERY_VERBS if v not in ("ok", "fine", "works", "theek")]) or _plain_yes(t)):
        return Parsed("want_delivery")
    if bare in GREETING or t.strip(" !.?,।") in GREETING:
        return Parsed("greeting")
    if _has(t, THANKS) and len(_tokens(t)) <= 6:
        return Parsed("thanks")
    return Parsed("unknown")
