"""Outbound voice call for customers who don't reply (bonus).

When a customer has had the first message and one reminder and still hasn't
replied, the cron tick places one call before the chat goes to the desk.

The call runs through an adapter, like the chat channel. The pilot's adapter
is a web call: the customer's chat page rings, the call page reads the script
aloud with the browser's speech engine in the customer's language (en-IN,
hi-IN, ta-IN), and the customer answers with a keypad, the way an IVR works.
Every key press becomes an ordinary customer message, so the same engine,
confirmation step, safety guard and TMS write-back apply. A telephony adapter
(Exotel, Twilio) would read the same script with <Say> and collect digits
with <Gather>; only `place()` changes.
"""
from dataclasses import dataclass

# digit -> what the key means, written the way a customer in that language
# would say it, so the language the engine sees doesn't change mid-call.
KEYS = {
    "1": {"en": "tomorrow morning", "hi": "कल सुबह भेज दीजिए", "hinglish": "kal subah bhej do",
          "ta": "நாளை காலை வாருங்கள்"},
    "2": {"en": "tomorrow evening", "hi": "कल शाम भेज दीजिए", "hinglish": "kal shaam bhej do",
          "ta": "நாளை மாலை வாருங்கள்"},
    "3": {"en": "I will pay online", "hi": "मैं ऑनलाइन पेमेंट करूंगा", "hinglish": "online payment karunga",
          "ta": "நான் ஆன்லைனில் பணம் செலுத்துகிறேன்"},
    "4": {"en": "I don't want it, please return it", "hi": "मुझे नहीं चाहिए", "hinglish": "mujhe nahi chahiye",
          "ta": "எனக்கு இது வேண்டாம்"},
    "5": {"en": "talk to a person", "hi": "किसी से बात करनी है", "hinglish": "kisi se baat karni hai",
          "ta": "மனிதர் வேண்டும்"},
    "9": {"en": "STOP", "hi": "STOP", "hinglish": "STOP", "ta": "STOP"},
}
CONFIRM_KEYS = {
    "1": {"en": "yes", "hi": "हाँ", "hinglish": "haan", "ta": "ஆம்"},
    "2": {"en": "no", "hi": "नहीं", "hinglish": "nahi", "ta": "இல்லை"},
}

SCRIPT = {
    "greeting": {
        "en": "Hello {name}. This is an automated call from Dellivery about your {brand} order. We couldn't deliver it.",
        "hi": "नमस्ते {name}। यह Dellivery की ऑटोमेटेड कॉल है, आपके {brand} ऑर्डर के बारे में। हम इसे डिलीवर नहीं कर पाए।",
        "hinglish": "Namaste {name}. Yeh Dellivery ki automated call hai, aapke {brand} order ke baare mein. Hum delivery nahi kar paaye.",
        "ta": "வணக்கம் {name}. இது உங்கள் {brand} ஆர்டர் பற்றி Dellivery-யின் தானியங்கி அழைப்பு. அதை டெலிவரி செய்ய முடியவில்லை.",
    },
    "menu": {
        "en": "Press 1 to get it tomorrow morning. Press 2 for tomorrow evening.{prepaid_en} Press 4 if you don't want it. Press 5 to talk to our team. Press 9 to stop all calls and messages.",
        "hi": "कल सुबह के लिए 1 दबाएँ। कल शाम के लिए 2 दबाएँ।{prepaid_hi} अगर आपको नहीं चाहिए तो 4 दबाएँ। हमारी टीम से बात करने के लिए 5 दबाएँ। सभी कॉल और संदेश बंद करने के लिए 9 दबाएँ।",
        "hinglish": "Kal subah ke liye 1 dabaiye. Kal shaam ke liye 2.{prepaid_hinglish} Nahi chahiye to 4. Team se baat ke liye 5. Saari calls aur messages band karne ke liye 9.",
        "ta": "நாளை காலைக்கு 1 அழுத்தவும். நாளை மாலைக்கு 2 அழுத்தவும்.{prepaid_ta} வேண்டாம் என்றால் 4 அழுத்தவும். எங்கள் குழுவுடன் பேச 5 அழுத்தவும். அனைத்து அழைப்புகளையும் செய்திகளையும் நிறுத்த 9 அழுத்தவும்.",
    },
    "prepaid": {"en": " Press 3 to pay online instead of cash.", "hi": " नकद की जगह ऑनलाइन भुगतान के लिए 3 दबाएँ।",
                "hinglish": " Cash ki jagah online payment ke liye 3.", "ta": " பணத்திற்கு பதிலாக ஆன்லைனில் செலுத்த 3 அழுத்தவும்."},
    "address_menu": {
        "en": "We need your full address to deliver. We've sent a chat message; please reply there with your house number, a landmark and the pincode. Press 5 to talk to our team, or 9 to stop all calls and messages.",
        "hi": "डिलीवरी के लिए हमें आपका पूरा पता चाहिए। हमने चैट पर संदेश भेजा है, कृपया वहाँ मकान नंबर, लैंडमार्क और पिनकोड भेजें। टीम से बात के लिए 5, या सभी कॉल और संदेश बंद करने के लिए 9 दबाएँ।",
        "hinglish": "Delivery ke liye poora address chahiye. Chat par message bheja hai, wahan house number, landmark aur pincode bhej dijiye. Team se baat ke liye 5, ya sab band karne ke liye 9.",
        "ta": "டெலிவரிக்கு உங்கள் முழு முகவரி தேவை. அரட்டையில் செய்தி அனுப்பியுள்ளோம்; அங்கே வீட்டு எண், அடையாளம் மற்றும் பின்கோடு அனுப்புங்கள். குழுவுடன் பேச 5, அல்லது நிறுத்த 9 அழுத்தவும்.",
    },
    "confirm_menu": {"en": "Press 1 to confirm, or 2 to change it.", "hi": "पक्का करने के लिए 1, बदलने के लिए 2 दबाएँ।",
                     "hinglish": "Confirm karne ke liye 1, badalne ke liye 2.", "ta": "உறுதிப்படுத்த 1, மாற்ற 2 அழுத்தவும்."},
    "bye": {"en": "Thank you. Goodbye.", "hi": "धन्यवाद। नमस्ते।", "hinglish": "Dhanyavaad.", "ta": "நன்றி. வணக்கம்."},
}

VOICE_LANG = {"en": "en-IN", "hi": "hi-IN", "hinglish": "en-IN", "ta": "ta-IN"}


def s(key: str, lang: str, **kw) -> str:
    lang = lang if lang in ("en", "hi", "hinglish", "ta") else "en"
    return SCRIPT[key][lang].format(**kw)


def menu(lang: str, reason: str | None, cod: bool, awaiting_confirm: bool, allowed: tuple) -> tuple[str, list[str]]:
    """What the call says next and which keys work."""
    if awaiting_confirm:
        return s("confirm_menu", lang), ["1", "2"]
    if reason == "ADDRESS_ISSUE":
        return s("address_menu", lang), ["5", "9"]
    show_prepaid = cod and "prepaid" in allowed
    kw = {f"prepaid_{x}": (SCRIPT["prepaid"][x] if show_prepaid else "") for x in ("en", "hi", "hinglish", "ta")}
    keys = ["1", "2"] + (["3"] if show_prepaid else []) + (["4"] if "rto" in allowed else []) + ["5", "9"]
    text = SCRIPT["menu"][lang if lang in SCRIPT["menu"] else "en"].format(**kw)
    if "rto" not in allowed:
        text = text.replace(s_part(lang), "")
    return text, keys


def s_part(lang: str) -> str:
    return {"en": " Press 4 if you don't want it.", "hi": " अगर आपको नहीं चाहिए तो 4 दबाएँ।",
            "hinglish": " Nahi chahiye to 4.", "ta": " வேண்டாம் என்றால் 4 அழுத்தவும்."}.get(lang, "")


def key_text(digit: str, lang: str, awaiting_confirm: bool) -> str | None:
    table = CONFIRM_KEYS if awaiting_confirm else KEYS
    row = table.get(digit)
    if not row:
        return None
    return row.get(lang) or row["en"]


@dataclass
class PlacedCall:
    channel: str
    note: str


class WebVoice:
    """The pilot adapter: the customer's chat page rings and the call runs in
    the browser. Nothing leaves our server, so no phone number is sent anywhere."""
    name = "web-voice"

    def place(self, conv) -> PlacedCall:
        return PlacedCall(self.name, "rings on the customer's chat page; keypad answers")


ADAPTER = WebVoice()
