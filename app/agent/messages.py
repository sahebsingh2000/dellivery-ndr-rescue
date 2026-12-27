"""Every message the agent can send, in four languages.

Templates, not free generation: brands are touchy about promises, so the
words the customer sees are reviewed text. The LLM only ever helps us
*read* messages, never writes what we send.

Hindi and Tamil are written in their own scripts; Hinglish is Roman.
"""
from datetime import date

DAYS = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hinglish": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
}
MONTHS = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "hinglish": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
}
SLOTS = {
    "en": {"morning": "morning (9 AM to 1 PM)", "afternoon": "afternoon (1 PM to 5 PM)", "evening": "evening (5 PM to 9 PM)"},
    "hinglish": {"morning": "subah (9 se 1 baje)", "afternoon": "dopahar (1 se 5 baje)", "evening": "shaam (5 se 9 baje)"},
    "hi": {"morning": "सुबह (9 से 1 बजे)", "afternoon": "दोपहर (1 से 5 बजे)", "evening": "शाम (5 से 9 बजे)"},
    "ta": {"morning": "காலை (9 முதல் 1 மணி)", "afternoon": "மதியம் (1 முதல் 5 மணி)", "evening": "மாலை (5 முதல் 9 மணி)"},
}


def fmt_date(d: date, lang: str) -> str:
    return f"{DAYS[lang][d.weekday()]}, {d.day} {MONTHS[lang][d.month - 1]}"


def fmt_slot(slot: str, lang: str) -> str:
    return SLOTS[lang][slot]


T = {
    # ---------------------------------------------------------- first messages
    "intro_CUSTOMER_NOT_REACHABLE": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). Our courier couldn't reach you today. Shall we try again? Tell us a day (today up to {last_day}, not Sunday) and a time: morning, afternoon or evening.",
        "hinglish": "Namaste {name}, Dellivery se message hai, aapke {brand} order ({item}) ke baare mein. Courier aapse contact nahi kar paaya. Kya hum dobara bhejein? Din batayein (aaj se {last_day} tak, Sunday nahi) aur time: subah, dopahar ya shaam.",
        "hi": "नमस्ते {name}, यह Dellivery से संदेश है, आपके {brand} ऑर्डर ({item}) के बारे में। हमारा कूरियर आपसे संपर्क नहीं कर पाया। क्या हम दोबारा भेजें? दिन बताइए (आज से {last_day} तक, रविवार नहीं) और समय: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். எங்கள் கூரியர் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மீண்டும் அனுப்பலாமா? ஒரு நாள் (இன்று முதல் {last_day} வரை, ஞாயிறு தவிர) மற்றும் நேரம் சொல்லுங்கள்: காலை, மதியம் அல்லது மாலை.",
    },
    "intro_FUTURE_DELIVERY_REQUESTED": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). You asked our courier to come later. When should we deliver? Tell us a day (today up to {last_day}, not Sunday) and a time: morning, afternoon or evening.",
        "hinglish": "Namaste {name}, Dellivery se message hai, aapke {brand} order ({item}) ke baare mein. Aapne courier ko baad mein aane ko kaha tha. Kab bhejein? Din batayein (aaj se {last_day} tak, Sunday nahi) aur time: subah, dopahar ya shaam.",
        "hi": "नमस्ते {name}, यह Dellivery से संदेश है, आपके {brand} ऑर्डर ({item}) के बारे में। आपने कूरियर को बाद में आने को कहा था। कब भेजें? दिन बताइए (आज से {last_day} तक, रविवार नहीं) और समय: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். கூரியரை பிறகு வரச் சொன்னீர்கள். எப்போது டெலிவரி செய்யலாம்? ஒரு நாள் (இன்று முதல் {last_day} வரை, ஞாயிறு தவிர) மற்றும் நேரம் சொல்லுங்கள்: காலை, மதியம் அல்லது மாலை.",
    },
    "intro_ADDRESS_ISSUE": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). Our courier couldn't find your address. Please send your full address with the house or flat number, a nearby landmark and the 6-digit pincode.",
        "hinglish": "Namaste {name}, Dellivery se message hai, aapke {brand} order ({item}) ke baare mein. Courier ko aapka address nahi mila. Please poora address bhejiye: ghar ya flat number, paas ka landmark aur 6 digit pincode.",
        "hi": "नमस्ते {name}, यह Dellivery से संदेश है, आपके {brand} ऑर्डर ({item}) के बारे में। कूरियर को आपका पता नहीं मिला। कृपया पूरा पता भेजिए: मकान या फ़्लैट नंबर, पास का कोई लैंडमार्क और 6 अंकों का पिनकोड।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை. வீடு அல்லது ஃபிளாட் எண், அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடுடன் முழு முகவரியை அனுப்புங்கள்.",
    },
    "intro_COD_NOT_READY": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). The cash payment of Rs {amount} wasn't ready at delivery. You can pay online instead (you'll get a secure payment link by SMS), or pick a new delivery day. What works for you?",
        "hinglish": "Namaste {name}, Dellivery se message hai, aapke {brand} order ({item}) ke baare mein. Delivery ke time Rs {amount} cash ready nahi tha. Aap online pay kar sakte hain (SMS par payment link aayega), ya delivery ka naya din chun sakte hain. Kya theek rahega?",
        "hi": "नमस्ते {name}, यह Dellivery से संदेश है, आपके {brand} ऑर्डर ({item}) के बारे में। डिलीवरी के समय Rs {amount} नकद तैयार नहीं थे। आप ऑनलाइन भुगतान कर सकते हैं (SMS पर भुगतान लिंक आएगा), या डिलीवरी का नया दिन चुन सकते हैं। क्या ठीक रहेगा?",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். டெலிவரியின் போது Rs {amount} பணம் தயாராக இல்லை. நீங்கள் ஆன்லைனில் செலுத்தலாம் (SMS-ல் பாதுகாப்பான பேமெண்ட் லிங்க் வரும்), அல்லது புதிய டெலிவரி நாளைத் தேர்ந்தெடுக்கலாம். எது வசதி?",
    },
    "intro_CUSTOMER_REFUSED": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). It was refused at the door today. Do you still want it? If yes, tell us a day and time for a new attempt. If not, we'll return it to the seller.",
        "hinglish": "Namaste {name}, Dellivery se message hai, aapke {brand} order ({item}) ke baare mein. Aaj delivery mana kar di gayi. Kya aapko abhi bhi chahiye? Haan toh naya din aur time batayein. Nahi toh hum ise seller ko wapas bhej denge.",
        "hi": "नमस्ते {name}, यह Dellivery से संदेश है, आपके {brand} ऑर्डर ({item}) के बारे में। आज डिलीवरी लेने से मना किया गया। क्या आपको अब भी चाहिए? हाँ तो नया दिन और समय बताइए। नहीं तो हम इसे विक्रेता को वापस भेज देंगे।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். இன்று டெலிவரி மறுக்கப்பட்டது. இன்னும் வேண்டுமா? ஆம் என்றால் புதிய நாள் மற்றும் நேரம் சொல்லுங்கள். இல்லையென்றால் விற்பனையாளருக்கு திருப்பி அனுப்புவோம்.",
    },
    "stop_hint": {
        "en": "Reply STOP to stop these messages.",
        "hinglish": "Message band karne ke liye STOP likhein.",
        "hi": "संदेश बंद करने के लिए STOP लिखें।",
        "ta": "இந்த செய்திகளை நிறுத்த STOP என்று பதிலளிக்கவும்.",
    },
    # ---------------------------------------------------------- re-attempt
    "ask_slot": {
        "en": "Sure. What time on {date} suits you: morning, afternoon or evening?",
        "hinglish": "Theek hai. {date} ko kis time aayein: subah, dopahar ya shaam?",
        "hi": "ठीक है। {date} को किस समय आएँ: सुबह, दोपहर या शाम?",
        "ta": "சரி. {date} அன்று எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "ask_day": {
        "en": "Sure. Which day should we come in the {slot}? We can do today up to {last_day}, except Sunday.",
        "hinglish": "Theek hai. {slot} mein kis din aayein? Aaj se {last_day} tak ho sakta hai, Sunday chhodkar.",
        "hi": "ठीक है। {slot} में किस दिन आएँ? आज से {last_day} तक हो सकता है, रविवार छोड़कर।",
        "ta": "சரி. {slot} எந்த நாள் வரலாம்? இன்று முதல் {last_day} வரை முடியும், ஞாயிறு தவிர.",
    },
    "ask_day_and_slot": {
        "en": "Happy to send it again. Which day (today up to {last_day}, not Sunday) and what time: morning, afternoon or evening?",
        "hinglish": "Zaroor dobara bhejenge. Kaunsa din (aaj se {last_day} tak, Sunday nahi) aur kya time: subah, dopahar ya shaam?",
        "hi": "ज़रूर दोबारा भेजेंगे। कौन सा दिन (आज से {last_day} तक, रविवार नहीं) और क्या समय: सुबह, दोपहर या शाम?",
        "ta": "நிச்சயம் மீண்டும் அனுப்புவோம். எந்த நாள் (இன்று முதல் {last_day} வரை, ஞாயிறு தவிர), எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
    },
    "night_not_possible": {
        "en": "Sorry, our couriers deliver only until 9 PM. Would the evening (5 PM to 9 PM) work?",
        "hinglish": "Sorry, courier sirf raat 9 baje tak deliver karte hain. Kya shaam (5 se 9 baje) chalega?",
        "hi": "माफ़ कीजिए, कूरियर सिर्फ़ रात 9 बजे तक डिलीवर करते हैं। क्या शाम (5 से 9 बजे) ठीक रहेगी?",
        "ta": "மன்னிக்கவும், கூரியர் இரவு 9 மணி வரை மட்டுமே டெலிவரி செய்வார்கள். மாலை (5 முதல் 9 மணி) சரியா?",
    },
    "slot_sunday": {
        "en": "Sorry, we don't deliver on Sundays. The nearest option is {date}, {slot}. Shall we book that?",
        "hinglish": "Sorry, Sunday ko delivery nahi hoti. Sabse jaldi {date}, {slot} ho sakta hai. Kya ye book karein?",
        "hi": "माफ़ कीजिए, रविवार को डिलीवरी नहीं होती। सबसे जल्दी {date}, {slot} हो सकता है। क्या यह बुक करें?",
        "ta": "மன்னிக்கவும், ஞாயிறு அன்று டெலிவரி இல்லை. அருகிலுள்ள வாய்ப்பு {date}, {slot}. அதை பதிவு செய்யலாமா?",
    },
    "slot_too_far": {
        "en": "Sorry, we can only re-attempt up to 3 days ahead. The latest we can do is {date}, {slot}. Shall we book that?",
        "hinglish": "Sorry, hum sirf 3 din aage tak dobara bhej sakte hain. Sabse late {date}, {slot} ho sakta hai. Kya ye book karein?",
        "hi": "माफ़ कीजिए, हम सिर्फ़ 3 दिन आगे तक दोबारा भेज सकते हैं। सबसे आख़िरी {date}, {slot} हो सकता है। क्या यह बुक करें?",
        "ta": "மன்னிக்கவும், 3 நாட்கள் வரை மட்டுமே மீண்டும் அனுப்ப முடியும். கடைசியாக {date}, {slot} முடியும். அதை பதிவு செய்யலாமா?",
    },
    "slot_passed": {
        "en": "That time has already started, so the courier can't make it. The next option is {date}, {slot}. Shall we book that?",
        "hinglish": "Woh time shuru ho chuka hai, courier nahi pahunch paayega. Agla option {date}, {slot} hai. Kya ye book karein?",
        "hi": "वह समय शुरू हो चुका है, कूरियर नहीं पहुँच पाएगा। अगला विकल्प {date}, {slot} है। क्या यह बुक करें?",
        "ta": "அந்த நேரம் ஏற்கனவே தொடங்கிவிட்டது, கூரியர் வர முடியாது. அடுத்த வாய்ப்பு {date}, {slot}. அதை பதிவு செய்யலாமா?",
    },
    "confirm_reattempt": {
        "en": "To confirm: we'll deliver on {date}, {slot}. Is that correct?",
        "hinglish": "Confirm kar lein: hum {date}, {slot} deliver karenge. Sahi hai?",
        "hi": "पुष्टि कर लें: हम {date}, {slot} में डिलीवर करेंगे। क्या यह सही है?",
        "ta": "உறுதிப்படுத்துகிறோம்: {date}, {slot} டெலிவரி செய்வோம். இது சரியா?",
    },
    "done_reattempt": {
        "en": "Done. Your delivery is booked for {date}, {slot}. Please keep Rs {amount} ready. Thank you!",
        "hinglish": "Ho gaya. Aapki delivery {date}, {slot} ke liye book hai. Please Rs {amount} ready rakhein. Dhanyavaad!",
        "hi": "हो गया। आपकी डिलीवरी {date}, {slot} के लिए बुक है। कृपया Rs {amount} तैयार रखें। धन्यवाद!",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} பதிவு செய்யப்பட்டது. தயவுசெய்து Rs {amount} தயாராக வைத்திருங்கள். நன்றி!",
    },
    # ---------------------------------------------------------- address
    "ask_house_number": {
        "en": "Thanks. Could you add the house or flat number to the address?",
        "hinglish": "Shukriya. Address mein ghar ya flat number bhi bata dijiye?",
        "hi": "धन्यवाद। पते में मकान या फ़्लैट नंबर भी बता दीजिए?",
        "ta": "நன்றி. முகவரியில் வீடு அல்லது ஃபிளாட் எண்ணையும் சேர்க்க முடியுமா?",
    },
    "ask_landmark": {
        "en": "Thanks. What's a landmark near your home, so the courier can find it?",
        "hinglish": "Shukriya. Ghar ke paas koi landmark bataiye, taaki courier aasani se pahunch sake?",
        "hi": "धन्यवाद। घर के पास कोई लैंडमार्क बताइए, ताकि कूरियर आसानी से पहुँच सके?",
        "ta": "நன்றி. கூரியர் எளிதில் கண்டுபிடிக்க உங்கள் வீட்டின் அருகிலுள்ள அடையாளம் என்ன?",
    },
    "ask_pincode": {
        "en": "Thanks. What's the 6-digit pincode?",
        "hinglish": "Shukriya. 6 digit pincode kya hai?",
        "hi": "धन्यवाद। 6 अंकों का पिनकोड क्या है?",
        "ta": "நன்றி. 6 இலக்க பின்கோடு என்ன?",
    },
    "bad_pincode": {
        "en": "The pincode {pin} doesn't look right; pincodes have 6 digits. Could you check and send it again?",
        "hinglish": "Pincode {pin} sahi nahi lag raha, pincode 6 digit ka hota hai. Ek baar check karke dobara bhejiye?",
        "hi": "पिनकोड {pin} सही नहीं लग रहा, पिनकोड 6 अंकों का होता है। एक बार जाँचकर दोबारा भेजिए?",
        "ta": "பின்கோடு {pin} சரியாகத் தெரியவில்லை, பின்கோடு 6 இலக்கங்கள் கொண்டது. சரிபார்த்து மீண்டும் அனுப்ப முடியுமா?",
    },
    "pincode_not_serviceable": {
        "en": "Sorry, we don't deliver to pincode {pin}. Could you check the pincode? If it's correct, our team will call you to sort it out.",
        "hinglish": "Sorry, pincode {pin} par hum deliver nahi karte. Pincode ek baar check kar lijiye? Agar sahi hai toh hamari team aapko call karegi.",
        "hi": "माफ़ कीजिए, पिनकोड {pin} पर हम डिलीवर नहीं करते। पिनकोड एक बार जाँच लीजिए? अगर सही है तो हमारी टीम आपको कॉल करेगी।",
        "ta": "மன்னிக்கவும், பின்கோடு {pin}-க்கு நாங்கள் டெலிவரி செய்வதில்லை. பின்கோடைச் சரிபார்க்க முடியுமா? சரியென்றால் எங்கள் குழு உங்களை அழைக்கும்.",
    },
    "done_reattempt_paid": {
        "en": "Done. Your delivery is booked for {date}, {slot}. Thank you!",
        "hinglish": "Ho gaya. Aapki delivery {date}, {slot} ke liye book hai. Dhanyavaad!",
        "hi": "हो गया। आपकी डिलीवरी {date}, {slot} के लिए बुक है। धन्यवाद!",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} பதிவு செய்யப்பட்டது. நன்றி!",
    },
    "ask_new_address": {
        "en": "Sure. Please send the correct address with the house or flat number, a nearby landmark and the 6-digit pincode.",
        "hinglish": "Zaroor. Sahi address bhejiye: ghar ya flat number, paas ka landmark aur 6-digit pincode.",
        "hi": "ज़रूर। सही पता भेजिए: मकान या फ़्लैट नंबर, पास का लैंडमार्क और 6 अंकों का पिनकोड।",
        "ta": "சரி. சரியான முகவரியை அனுப்புங்கள்: வீடு அல்லது ஃபிளாட் எண், அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடு.",
    },
    "address_first": {
        "en": "Happy to book that, but our courier couldn't find your address, so we need it first. Please send the house or flat number, a nearby landmark and the 6-digit pincode. If the address on your order is right, just reply \"address is correct\".",
        "hinglish": "Zaroor book karenge, par courier ko aapka address nahi mila, isliye pehle address chahiye. Ghar ya flat number, paas ka landmark aur 6-digit pincode bhejiye. Agar order wala address sahi hai, to bas \"address sahi hai\" likh dijiye.",
        "hi": "ज़रूर बुक करेंगे, पर कूरियर को आपका पता नहीं मिला, इसलिए पहले पता चाहिए। मकान या फ़्लैट नंबर, पास का लैंडमार्क और 6 अंकों का पिनकोड भेजिए। अगर ऑर्डर वाला पता सही है, तो बस \"पता सही है\" लिख दीजिए।",
        "ta": "கண்டிப்பாக பதிவு செய்கிறோம், ஆனால் கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை, அதனால் முதலில் முகவரி வேண்டும். வீடு அல்லது ஃபிளாட் எண், அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடு அனுப்புங்கள். ஆர்டரில் உள்ள முகவரி சரி என்றால் \"முகவரி சரி\" என்று பதில் அனுப்புங்கள்.",
    },
    "address_first_short": {
        "en": "Happy to book that once your address is fixed.",
        "hinglish": "Address theek hote hi woh book kar denge.",
        "hi": "पता ठीक होते ही वह बुक कर देंगे।",
        "ta": "முகவரி சரியானதும் அதைப் பதிவு செய்கிறோம்.",
    },
    "address_ok_thanks": {
        "en": "Thanks for checking. We'll keep the address on your order and ask the courier to call you before coming.",
        "hinglish": "Check karne ke liye shukriya. Order wala address hi rakhenge aur courier aane se pehle aapko call karega.",
        "hi": "जाँचने के लिए धन्यवाद। ऑर्डर वाला पता ही रखेंगे और कूरियर आने से पहले आपको फ़ोन करेगा।",
        "ta": "சரிபார்த்ததற்கு நன்றி. ஆர்டரில் உள்ள முகவரியையே வைத்திருப்போம், கூரியர் வருவதற்கு முன் உங்களை அழைப்பார்.",
    },
    "address_ok_ask_slot": {
        "en": "Thanks for checking. We'll keep the address on your order and ask the courier to call you before coming. Which day (today up to {last_day}, not Sunday) and time suit you: morning, afternoon or evening?",
        "hinglish": "Check karne ke liye shukriya. Order wala address hi rakhenge aur courier aane se pehle call karega. Kaunsa din ({last_day} tak, Sunday nahi) aur time theek rahega: subah, dopahar ya shaam?",
        "hi": "जाँचने के लिए धन्यवाद। ऑर्डर वाला पता ही रखेंगे और कूरियर आने से पहले फ़ोन करेगा। कौन सा दिन ({last_day} तक, रविवार नहीं) और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "சரிபார்த்ததற்கு நன்றி. ஆர்டரில் உள்ள முகவரியையே வைத்திருப்போம், கூரியர் வருவதற்கு முன் அழைப்பார். எந்த நாள் ({last_day} வரை, ஞாயிறு தவிர), எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "done_address_then_slot": {
        "en": "Done, your address is updated.",
        "hinglish": "Ho gaya, aapka address update ho gaya.",
        "hi": "हो गया, आपका पता अपडेट हो गया।",
        "ta": "முடிந்தது, உங்கள் முகவரி புதுப்பிக்கப்பட்டது.",
    },
    "pincode_serviceable": {
        "en": "Good news, we deliver to {pin}.",
        "hinglish": "Achhi baat, {pin} mein hum deliver karte hain.",
        "hi": "अच्छी बात, {pin} में हम डिलीवर करते हैं।",
        "ta": "நல்ல செய்தி, {pin} பகுதிக்கு நாங்கள் டெலிவரி செய்கிறோம்.",
    },
    "confirm_address": {
        "en": "To confirm, the new address is: {line1}, near {landmark}, pincode {pin}. Is that correct?",
        "hinglish": "Confirm kar lein, naya address hai: {line1}, {landmark} ke paas, pincode {pin}. Sahi hai?",
        "hi": "पुष्टि कर लें, नया पता है: {line1}, {landmark} के पास, पिनकोड {pin}। क्या यह सही है?",
        "ta": "உறுதிப்படுத்துகிறோம், புதிய முகவரி: {line1}, {landmark} அருகில், பின்கோடு {pin}. இது சரியா?",
    },
    "done_address": {
        "en": "Done. We've updated your address and the courier will try again on the next run. Thank you!",
        "hinglish": "Ho gaya. Address update kar diya hai, courier agle round mein dobara aayega. Dhanyavaad!",
        "hi": "हो गया। पता अपडेट कर दिया है, कूरियर अगले राउंड में दोबारा आएगा। धन्यवाद!",
        "ta": "முடிந்தது. உங்கள் முகவரியைப் புதுப்பித்துள்ளோம், கூரியர் அடுத்த முறை மீண்டும் வருவார். நன்றி!",
    },
    # ---------------------------------------------------------- prepaid / cash
    "offer_prepaid": {
        "en": "No problem. You can pay Rs {amount} online instead: you'll get a secure payment link by SMS. Or tell us a new day and time for cash delivery. Which do you prefer?",
        "hinglish": "Koi baat nahi. Aap Rs {amount} online pay kar sakte hain, SMS par payment link aayega. Ya cash ke liye naya din aur time bata dijiye. Kya pasand karenge?",
        "hi": "कोई बात नहीं। आप Rs {amount} ऑनलाइन भुगतान कर सकते हैं, SMS पर भुगतान लिंक आएगा। या नकद के लिए नया दिन और समय बता दीजिए। आप क्या चाहेंगे?",
        "ta": "பரவாயில்லை. Rs {amount} ஆன்லைனில் செலுத்தலாம், SMS-ல் பேமெண்ட் லிங்க் வரும். அல்லது பணம் கொடுக்க புதிய நாள் மற்றும் நேரம் சொல்லுங்கள். எது விருப்பம்?",
    },
    "confirm_prepaid": {
        "en": "To confirm: we'll switch your order to online payment of Rs {amount} and send a secure payment link to your registered mobile by SMS. Is that correct?",
        "hinglish": "Confirm kar lein: aapka order Rs {amount} online payment mein badal denge aur registered mobile par SMS se payment link bhejenge. Sahi hai?",
        "hi": "पुष्टि कर लें: आपका ऑर्डर Rs {amount} के ऑनलाइन भुगतान में बदल देंगे और रजिस्टर्ड मोबाइल पर SMS से भुगतान लिंक भेजेंगे। क्या यह सही है?",
        "ta": "உறுதிப்படுத்துகிறோம்: உங்கள் ஆர்டரை Rs {amount} ஆன்லைன் பேமெண்டாக மாற்றி, பதிவுசெய்த மொபைலுக்கு SMS-ல் பேமெண்ட் லிங்க் அனுப்புவோம். இது சரியா?",
    },
    "done_prepaid": {
        "en": "Done. The payment link is on its way by SMS. Once you pay, the courier will deliver on the next run. Thank you!",
        "hinglish": "Ho gaya. Payment link SMS par aa raha hai. Pay karne ke baad courier agle round mein deliver karega. Dhanyavaad!",
        "hi": "हो गया। भुगतान लिंक SMS पर आ रहा है। भुगतान के बाद कूरियर अगले राउंड में डिलीवर करेगा। धन्यवाद!",
        "ta": "முடிந்தது. பேமெண்ட் லிங்க் SMS-ல் வருகிறது. நீங்கள் செலுத்திய பிறகு கூரியர் அடுத்த முறை டெலிவரி செய்வார். நன்றி!",
    },
    # ---------------------------------------------------------- return to origin
    "confirm_rto": {
        "en": "Understood. Just to be sure (sometimes a family member places the order): should we cancel the delivery and return it to the seller?",
        "hinglish": "Samajh gaye. Bas confirm kar lein (kabhi kabhi ghar ka koi aur order kar deta hai): kya delivery cancel karke seller ko wapas bhej dein?",
        "hi": "समझ गए। बस पुष्टि कर लें (कभी-कभी परिवार का कोई और ऑर्डर कर देता है): क्या डिलीवरी रद्द करके विक्रेता को वापस भेज दें?",
        "ta": "புரிந்தது. உறுதிப்படுத்த மட்டும் (சில நேரம் குடும்பத்தில் வேறு யாராவது ஆர்டர் செய்திருக்கலாம்): டெலிவரியை ரத்து செய்து விற்பனையாளருக்கு திருப்பி அனுப்பலாமா?",
    },
    "done_rto": {
        "en": "Done. We'll return the order to the seller and won't deliver it again. Thank you for letting us know.",
        "hinglish": "Ho gaya. Order seller ko wapas bhej denge, dobara delivery nahi hogi. Batane ke liye shukriya.",
        "hi": "हो गया। ऑर्डर विक्रेता को वापस भेज देंगे, दोबारा डिलीवरी नहीं होगी। बताने के लिए धन्यवाद।",
        "ta": "முடிந்தது. ஆர்டரை விற்பனையாளருக்கு திருப்பி அனுப்புவோம், மீண்டும் டெலிவரி செய்ய மாட்டோம். தெரிவித்ததற்கு நன்றி.",
    },
    "keep_open": {
        "en": "Okay, we won't return it. Would you like a new delivery? Tell us a day and time.",
        "hinglish": "Theek hai, wapas nahi bhejenge. Kya nayi delivery chahiye? Din aur time bata dijiye.",
        "hi": "ठीक है, वापस नहीं भेजेंगे। क्या नई डिलीवरी चाहिए? दिन और समय बता दीजिए।",
        "ta": "சரி, திருப்பி அனுப்ப மாட்டோம். புதிய டெலிவரி வேண்டுமா? நாள் மற்றும் நேரம் சொல்லுங்கள்.",
    },
    # ---------------------------------------------------------- confirmations
    "what_to_change": {
        "en": "Sorry about that. What should we change?",
        "hinglish": "Maaf kijiye. Kya badalna hai?",
        "hi": "माफ़ कीजिए। क्या बदलना है?",
        "ta": "மன்னிக்கவும். எதை மாற்ற வேண்டும்?",
    },
    "confirm_again": {
        "en": "Please reply yes to confirm, or tell us what to change.",
        "hinglish": "Confirm karne ke liye haan likhiye, ya bataiye kya badalna hai.",
        "hi": "पुष्टि के लिए हाँ लिखिए, या बताइए क्या बदलना है।",
        "ta": "உறுதிப்படுத்த ஆம் என்று பதிலளிக்கவும், அல்லது எதை மாற்ற வேண்டும் என்று சொல்லுங்கள்.",
    },
    # ---------------------------------------------------------- safety / edges
    "opt_out_confirm": {
        "en": "You're unsubscribed. We won't message you again about this order.",
        "hinglish": "Aapko unsubscribe kar diya gaya hai. Is order ke baare mein aapko dobara message nahi aayega.",
        "hi": "आपको अनसब्सक्राइब कर दिया गया है। इस ऑर्डर के बारे में आपको दोबारा संदेश नहीं आएगा।",
        "ta": "நீங்கள் விலக்கப்பட்டீர்கள். இந்த ஆர்டர் பற்றி மீண்டும் செய்தி அனுப்ப மாட்டோம்.",
    },
    "abuse_close": {
        "en": "Sorry for the trouble. We'll stop here. If you need help with this delivery, you can reach our team at {desk}.",
        "hinglish": "Pareshani ke liye maafi. Hum yahin rukte hain. Is delivery mein madad chahiye toh hamari team se {desk} par baat kar sakte hain.",
        "hi": "परेशानी के लिए माफ़ी। हम यहीं रुकते हैं। इस डिलीवरी में मदद चाहिए तो हमारी टीम से {desk} पर बात कर सकते हैं।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இங்கே நிறுத்துகிறோம். இந்த டெலிவரியில் உதவி தேவைப்பட்டால் எங்கள் குழுவை {desk} என்ற எண்ணில் தொடர்பு கொள்ளலாம்.",
    },
    "promise_decline": {
        "en": "Sorry, I can't offer a discount, refund or free delivery. I can arrange a new delivery, switch you to online payment, or return the order to the seller. What would you like?",
        "hinglish": "Sorry, main discount, refund ya free delivery nahi de sakta. Main nayi delivery, online payment ya order wapas bhejne mein madad kar sakta hoon. Aap kya chahenge?",
        "hi": "माफ़ कीजिए, मैं छूट, रिफ़ंड या मुफ़्त डिलीवरी नहीं दे सकता। मैं नई डिलीवरी, ऑनलाइन भुगतान या ऑर्डर वापस भेजने में मदद कर सकता हूँ। आप क्या चाहेंगे?",
        "ta": "மன்னிக்கவும், தள்ளுபடி, ரீஃபண்ட் அல்லது இலவச டெலிவரி வழங்க முடியாது. புதிய டெலிவரி, ஆன்லைன் பேமெண்ட் அல்லது ஆர்டரை திருப்பி அனுப்புவதில் உதவ முடியும். எது வேண்டும்?",
    },
    "genuine": {
        "en": "This is a genuine message from Dellivery, the delivery partner for your {brand} order (AWB {awb}). We will never ask for an OTP, PIN or password.",
        "hinglish": "Yeh Dellivery ka asli message hai, jo aapka {brand} order (AWB {awb}) deliver kar raha hai. Hum kabhi OTP, PIN ya password nahi maangte.",
        "hi": "यह Dellivery का असली संदेश है, जो आपका {brand} ऑर्डर (AWB {awb}) डिलीवर कर रहा है। हम कभी OTP, PIN या पासवर्ड नहीं माँगते।",
        "ta": "இது உங்கள் {brand} ஆர்டரை (AWB {awb}) டெலிவரி செய்யும் Dellivery-யின் உண்மையான செய்தி. நாங்கள் ஒருபோதும் OTP, PIN அல்லது கடவுச்சொல் கேட்க மாட்டோம்.",
    },
    "amount_due": {
        "en": "The amount to pay on delivery is Rs {amount}. You can also pay it online if you prefer.",
        "hinglish": "Delivery par Rs {amount} dene hain. Chahein toh online bhi pay kar sakte hain.",
        "hi": "डिलीवरी पर Rs {amount} देने हैं। चाहें तो ऑनलाइन भी भुगतान कर सकते हैं।",
        "ta": "டெலிவரியின் போது செலுத்த வேண்டியது Rs {amount}. விரும்பினால் ஆன்லைனிலும் செலுத்தலாம்.",
    },
    "sorry_prefix": {
        "en": "Sorry for the trouble.",
        "hinglish": "Pareshani ke liye maafi chahte hain.",
        "hi": "परेशानी के लिए माफ़ी चाहते हैं।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும்.",
    },
    "redirect": {
        "en": "I can only help with your {brand} delivery here. Would you like us to deliver it again? Tell us a day and time.",
        "hinglish": "Main yahan sirf aapki {brand} delivery mein madad kar sakta hoon. Kya hum dobara bhejein? Din aur time bata dijiye.",
        "hi": "मैं यहाँ सिर्फ़ आपकी {brand} डिलीवरी में मदद कर सकता हूँ। क्या हम दोबारा भेजें? दिन और समय बता दीजिए।",
        "ta": "இங்கே உங்கள் {brand} டெலிவரிக்கு மட்டுமே உதவ முடியும். மீண்டும் அனுப்பலாமா? நாள் மற்றும் நேரம் சொல்லுங்கள்.",
    },
    "handoff": {
        "en": "I've passed this to our delivery team. Someone will get back to you here shortly.",
        "hinglish": "Maine ye hamari delivery team ko de diya hai. Koi jaldi hi yahan aapse baat karega.",
        "hi": "मैंने यह हमारी डिलीवरी टीम को सौंप दिया है। कोई जल्द ही यहाँ आपसे बात करेगा।",
        "ta": "இதை எங்கள் டெலிவரி குழுவிடம் ஒப்படைத்துள்ளேன். விரைவில் ஒருவர் இங்கே பதிலளிப்பார்.",
    },
    "write_failed": {
        "en": "Sorry, our system is slow right now. Our team has your request and will confirm it here shortly.",
        "hinglish": "Sorry, abhi system slow hai. Aapki request hamari team ke paas hai, woh jaldi yahan confirm karegi.",
        "hi": "माफ़ कीजिए, अभी सिस्टम धीमा है। आपका अनुरोध हमारी टीम के पास है, वह जल्द ही यहाँ पुष्टि करेगी।",
        "ta": "மன்னிக்கவும், எங்கள் அமைப்பு தற்போது மெதுவாக உள்ளது. உங்கள் கோரிக்கை எங்கள் குழுவிடம் உள்ளது, விரைவில் இங்கே உறுதிப்படுத்துவார்கள்.",
    },
    "reminder": {
        "en": "Hi {name}, just checking in about your {brand} order. Reply with a day and time and we'll deliver it, or reply STOP to stop messages.",
        "hinglish": "Namaste {name}, aapke {brand} order ke baare mein yaad dila rahe hain. Din aur time bataiye, hum deliver kar denge. Message band karne ke liye STOP likhein.",
        "hi": "नमस्ते {name}, आपके {brand} ऑर्डर के बारे में याद दिला रहे हैं। दिन और समय बताइए, हम डिलीवर कर देंगे। संदेश बंद करने के लिए STOP लिखें।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் பற்றி நினைவூட்டுகிறோம். நாள் மற்றும் நேரம் சொல்லுங்கள், டெலிவரி செய்வோம். செய்திகளை நிறுத்த STOP என்று பதிலளிக்கவும்.",
    },
    "sunday_ask_slot": {
        "en": "We don't deliver on Sundays. The nearest day is {date}. What time suits you: morning, afternoon or evening?",
        "hinglish": "Sunday ko delivery nahi hoti. Sabse paas ka din {date} hai. Kaunsa time theek rahega: subah, dopahar ya shaam?",
        "hi": "रविवार को डिलीवरी नहीं होती। सबसे नज़दीकी दिन {date} है। कौन सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. அடுத்த நாள் {date}. எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "today_over_ask_slot": {
        "en": "The courier can't come again that day, it's too late now. The nearest day is {date}. What time suits you: morning, afternoon or evening?",
        "hinglish": "Us din ab courier nahi aa sakta, time nikal gaya hai. Sabse paas ka din {date} hai. Kaunsa time theek rahega: subah, dopahar ya shaam?",
        "hi": "उस दिन अब कूरियर नहीं आ सकता, समय निकल चुका है। सबसे नज़दीकी दिन {date} है। कौन सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "அன்று இனி கூரியர் வர முடியாது, நேரம் கடந்துவிட்டது. அருகிலுள்ள நாள் {date}. எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "day_moved_ask_slot": {
        "en": "We can deliver up to {last_day} (not Sunday). The nearest day we can do is {date}. What time suits you: morning, afternoon or evening?",
        "hinglish": "Hum {last_day} tak deliver kar sakte hain (Sunday nahi). Sabse paas ka din {date} hai. Kaunsa time theek rahega: subah, dopahar ya shaam?",
        "hi": "हम {last_day} तक डिलीवर कर सकते हैं (रविवार नहीं)। सबसे नज़दीकी दिन {date} है। कौन सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "{last_day} வரை டெலிவரி செய்யலாம் (ஞாயிறு தவிர). அருகிலுள்ள நாள் {date}. எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "reminder_confirm": {
        "en": "Hi {name}, just checking in about your {brand} order. We're ready to go ahead once you confirm:",
        "hinglish": "Namaste {name}, aapke {brand} order ke baare mein yaad dila rahe hain. Aapke confirm karte hi hum aage badhenge:",
        "hi": "नमस्ते {name}, आपके {brand} ऑर्डर के बारे में याद दिला रहे हैं। आपकी पुष्टि मिलते ही हम आगे बढ़ेंगे:",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் பற்றி நினைவூட்டுகிறோம். நீங்கள் உறுதிப்படுத்தியதும் தொடர்வோம்:",
    },
    # ---------------------------------------------------------- around the edges (27 Dec)
    "not_understood": {
        "en": "Sorry, I didn't quite get that.",
        "hinglish": "Sorry, main samajh nahi paaya.",
        "hi": "माफ़ कीजिए, मैं समझ नहीं पाया।",
        "ta": "மன்னிக்கவும், எனக்குப் புரியவில்லை.",
    },
    "offtopic_prefix": {
        "en": "I can only help with your {brand} delivery here.",
        "hinglish": "Main yahan sirf aapki {brand} delivery mein madad kar sakta hoon.",
        "hi": "मैं यहाँ सिर्फ़ आपकी {brand} डिलीवरी में मदद कर सकता हूँ।",
        "ta": "இங்கே உங்கள் {brand} டெலிவரிக்கு மட்டுமே உதவ முடியும்.",
    },
    "confused": {
        "en": "Sorry, let me make it simpler. If you'd rather talk to a person, just say so.",
        "hinglish": "Maaf kijiye, aasan karke poochta hoon. Kisi insaan se baat karni ho toh bas bata dijiye.",
        "hi": "माफ़ कीजिए, आसान करके पूछता हूँ। किसी व्यक्ति से बात करनी हो तो बस बता दीजिए।",
        "ta": "மன்னிக்கவும், எளிமையாகக் கேட்கிறேன். ஒருவரிடம் பேச வேண்டுமானால் சொல்லுங்கள்.",
    },
    "unsure": {
        "en": "No problem, take your time.",
        "hinglish": "Koi baat nahi, aaram se bataiye.",
        "hi": "कोई बात नहीं, आराम से बताइए।",
        "ta": "பரவாயில்லை, நேரம் எடுத்துக்கொள்ளுங்கள்.",
    },
    "later": {
        "en": "No problem, reply here whenever it suits you.",
        "hinglish": "Koi baat nahi, jab theek lage yahan reply kar dijiye.",
        "hi": "कोई बात नहीं, जब सुविधा हो यहाँ जवाब दे दीजिए।",
        "ta": "பரவாயில்லை, உங்களுக்கு வசதியான போது இங்கே பதில் அனுப்புங்கள்.",
    },
    "greet_back": {
        "en": "I'm well, thank you, {name}.",
        "hinglish": "Main theek hoon, shukriya {name}.",
        "hi": "मैं ठीक हूँ, धन्यवाद {name}।",
        "ta": "நான் நன்றாக இருக்கிறேன், நன்றி {name}.",
    },
    "greet": {
        "en": "Hi {name}!",
        "hinglish": "Namaste {name}!",
        "hi": "नमस्ते {name}!",
        "ta": "வணக்கம் {name}!",
    },
    "welcome_done": {
        "en": "You're welcome! Your request is all set. If you need anything else, our team is at {desk}.",
        "hinglish": "Aapka swagat hai! Aapki request ho chuki hai. Aur kuch chahiye toh hamari team {desk} par hai.",
        "hi": "आपका स्वागत है! आपका अनुरोध पूरा हो चुका है। और कुछ चाहिए तो हमारी टीम {desk} पर है।",
        "ta": "மகிழ்ச்சி! உங்கள் கோரிக்கை முடிந்தது. வேறு உதவி வேண்டுமானால் எங்கள் குழு {desk}-ல் உள்ளது.",
    },
    "welcome": {
        "en": "You're welcome.",
        "hinglish": "Koi baat nahi.",
        "hi": "कोई बात नहीं।",
        "ta": "பரவாயில்லை.",
    },
    "ask_full_address": {
        "en": "Please send the full address: house or flat number and street, a nearby landmark, and the 6-digit pincode.",
        "hinglish": "Please poora address bhejiye: ghar ya flat number aur gali, paas ka landmark, aur 6 digit pincode.",
        "hi": "कृपया पूरा पता भेजिए: मकान या फ़्लैट नंबर और गली, पास का कोई लैंडमार्क, और 6 अंकों का पिनकोड।",
        "ta": "முழு முகவரியை அனுப்புங்கள்: வீடு அல்லது ஃபிளாட் எண் மற்றும் தெரு, அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு.",
    },
    "address_why": {
        "en": "Our courier couldn't find your home from the address on the order, so we need a few more details.",
        "hinglish": "Order par jo address hai usse courier aapka ghar dhoondh nahi paaya, isliye thodi aur jaankari chahiye.",
        "hi": "ऑर्डर पर लिखे पते से कूरियर आपका घर नहीं ढूँढ पाया, इसलिए हमें थोड़ी और जानकारी चाहिए।",
        "ta": "ஆர்டரில் உள்ள முகவரியை வைத்து கூரியரால் உங்கள் வீட்டைக் கண்டுபிடிக்க முடியவில்லை, அதனால் சில கூடுதல் விவரங்கள் தேவை.",
    },
    "where_parcel": {
        "en": "After today's attempt your parcel went back to our local delivery hub, and it goes out again on the day you choose.",
        "hinglish": "Aaj ki koshish ke baad aapka parcel hamare local hub par wapas aa gaya hai, aur aapke chune hue din dobara niklega.",
        "hi": "आज की कोशिश के बाद आपका पार्सल हमारे लोकल हब पर वापस आ गया है, और आपके चुने हुए दिन फिर से निकलेगा।",
        "ta": "இன்றைய முயற்சிக்குப் பிறகு உங்கள் பார்சல் எங்கள் உள்ளூர் மையத்திற்குத் திரும்பியுள்ளது, நீங்கள் தேர்ந்தெடுக்கும் நாளில் மீண்டும் அனுப்பப்படும்.",
    },
    "courier_sorry": {
        "en": "Sorry about that, and thanks for telling us. I've noted it for our team.",
        "hinglish": "Iske liye maafi, aur batane ke liye shukriya. Maine hamari team ke liye note kar liya hai.",
        "hi": "इसके लिए माफ़ी, और बताने के लिए धन्यवाद। मैंने हमारी टीम के लिए यह नोट कर लिया है।",
        "ta": "அதற்கு மன்னிக்கவும், சொன்னதற்கு நன்றி. எங்கள் குழுவிற்காக இதைக் குறித்து வைத்துள்ளேன்.",
    },
    "courier_calls": {
        "en": "Yes, the courier calls your registered number before arriving.",
        "hinglish": "Haan, courier aane se pehle aapke registered number par call karta hai.",
        "hi": "हाँ, कूरियर आने से पहले आपके रजिस्टर्ड नंबर पर कॉल करता है।",
        "ta": "ஆம், கூரியர் வருவதற்கு முன் உங்கள் பதிவு செய்த எண்ணுக்கு அழைப்பார்.",
    },
    "part_payment": {
        "en": "Sorry, the amount can't be split. The full Rs {amount} can be paid in cash at delivery, or online by a secure link.",
        "hinglish": "Sorry, amount ko tod nahi sakte. Poore Rs {amount} delivery par cash mein, ya secure link se online de sakte hain.",
        "hi": "माफ़ कीजिए, रकम को बाँटा नहीं जा सकता। पूरे Rs {amount} डिलीवरी पर नकद में, या सुरक्षित लिंक से ऑनलाइन दे सकते हैं।",
        "ta": "மன்னிக்கவும், தொகையைப் பிரிக்க முடியாது. முழு Rs {amount} டெலிவரியின் போது பணமாகவோ, பாதுகாப்பான இணைப்பு மூலம் ஆன்லைனிலோ செலுத்தலாம்.",
    },
    "too_far": {
        "en": "We can only re-deliver up to {last_day} (not Sunday). Could someone at the address receive it by then? If not, tell me and I'll pass this to our team.",
        "hinglish": "Hum sirf {last_day} tak dobara deliver kar sakte hain (Sunday nahi). Kya tab tak address par koi le sakta hai? Nahi toh bataiye, main hamari team ko de dunga.",
        "hi": "हम सिर्फ़ {last_day} तक दोबारा डिलीवर कर सकते हैं (रविवार नहीं)। क्या तब तक पते पर कोई ले सकता है? नहीं तो बताइए, मैं यह हमारी टीम को सौंप दूँगा।",
        "ta": "{last_day} வரை மட்டுமே மீண்டும் டெலிவரி செய்ய முடியும் (ஞாயிறு தவிர). அதற்குள் முகவரியில் யாராவது பெற முடியுமா? இல்லையென்றால் சொல்லுங்கள், எங்கள் குழுவிடம் ஒப்படைக்கிறேன்.",
    },
    "too_early": {
        "en": "Our couriers deliver between 9 AM and 9 PM. Which suits you: morning (9 AM to 1 PM), afternoon (1 PM to 5 PM) or evening (5 PM to 9 PM)?",
        "hinglish": "Courier subah 9 se raat 9 baje tak deliver karte hain. Kaunsa time theek hai: subah (9 se 1), dopahar (1 se 5) ya shaam (5 se 9)?",
        "hi": "कूरियर सुबह 9 से रात 9 बजे तक डिलीवर करते हैं। कौन सा समय ठीक है: सुबह (9 से 1), दोपहर (1 से 5) या शाम (5 से 9)?",
        "ta": "கூரியர் காலை 9 முதல் இரவு 9 மணி வரை டெலிவரி செய்வார்கள். எது வசதி: காலை (9 முதல் 1), மதியம் (1 முதல் 5) அல்லது மாலை (5 முதல் 9)?",
    },
    "no_options": {
        "en": "No problem. Would another day suit you, or should we return the order to the seller?",
        "hinglish": "Koi baat nahi. Kya koi aur din theek rahega, ya order seller ko wapas bhej dein?",
        "hi": "कोई बात नहीं। क्या कोई और दिन ठीक रहेगा, या ऑर्डर विक्रेता को वापस भेज दें?",
        "ta": "பரவாயில்லை. வேறு நாள் வசதியா, அல்லது ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்பவா?",
    },
    "handoff_product_issue": {
        "en": "Sorry to hear that. Our team handles damaged or wrong items, so I've passed this to them. Someone will get back to you here shortly.",
        "hinglish": "Yeh sunkar afsos hua. Toota ya galat saman hamari team dekhti hai, maine unhe de diya hai. Koi jaldi yahan aapse baat karega.",
        "hi": "यह सुनकर अफ़सोस हुआ। टूटा या गलत सामान हमारी टीम देखती है, मैंने उन्हें सौंप दिया है। कोई जल्द ही यहाँ आपसे बात करेगा।",
        "ta": "கேட்க வருத்தமாக உள்ளது. சேதமடைந்த அல்லது தவறான பொருட்களை எங்கள் குழு கவனிக்கும், அவர்களிடம் ஒப்படைத்துள்ளேன். விரைவில் ஒருவர் இங்கே பதிலளிப்பார்.",
    },
    "handoff_phone_change": {
        "en": "I can't change the phone number from this chat, so I've passed it to our team. Someone will get back to you here shortly.",
        "hinglish": "Is chat se main phone number nahi badal sakta, isliye hamari team ko de diya hai. Koi jaldi yahan aapse baat karega.",
        "hi": "इस चैट से मैं फ़ोन नंबर नहीं बदल सकता, इसलिए हमारी टीम को सौंप दिया है। कोई जल्द ही यहाँ आपसे बात करेगा।",
        "ta": "இந்த அரட்டையில் தொலைபேசி எண்ணை மாற்ற முடியாது, அதனால் எங்கள் குழுவிடம் ஒப்படைத்துள்ளேன். விரைவில் ஒருவர் இங்கே பதிலளிப்பார்.",
    },
    "handoff_wants_pickup": {
        "en": "I've asked our team whether you can collect it yourself. Someone will get back to you here shortly.",
        "hinglish": "Maine hamari team se poocha hai ki kya aap khud le sakte hain. Koi jaldi yahan aapse baat karega.",
        "hi": "मैंने हमारी टीम से पूछा है कि क्या आप खुद ले सकते हैं। कोई जल्द ही यहाँ आपसे बात करेगा।",
        "ta": "நீங்களே வந்து பெற முடியுமா என்று எங்கள் குழுவிடம் கேட்டுள்ளேன். விரைவில் ஒருவர் இங்கே பதிலளிப்பார்.",
    },
    "bot_answer": {
        "en": "I'm Dellivery's automated assistant. If you'd rather talk to a person, just say so.",
        "hinglish": "Main Dellivery ka automated assistant hoon. Kisi insaan se baat karni ho toh bas bata dijiye.",
        "hi": "मैं Dellivery का ऑटोमेटेड असिस्टेंट हूँ। किसी इंसान से बात करनी हो तो बस बता दीजिए।",
        "ta": "நான் Dellivery-யின் தானியங்கி உதவியாளர். ஒருவரிடம் பேச விரும்பினால், சொல்லுங்கள்.",
    },
    "order_number": {
        "en": "Your shipment number (AWB) is {awb}, for your {brand} order.",
        "hinglish": "Aapke {brand} order ka shipment number (AWB) {awb} hai.",
        "hi": "आपके {brand} ऑर्डर का शिपमेंट नंबर (AWB) {awb} है।",
        "ta": "உங்கள் {brand} ஆர்டரின் ஷிப்மென்ட் எண் (AWB) {awb}.",
    },
    "ask_cod_choice": {
        "en": "Would you like to pay online with a secure link, or pick a new delivery day?",
        "hinglish": "Kya aap secure link se online pay karna chahenge, ya delivery ka naya din chunenge?",
        "hi": "क्या आप सुरक्षित लिंक से ऑनलाइन भुगतान करना चाहेंगे, या डिलीवरी का नया दिन चुनेंगे?",
        "ta": "பாதுகாப்பான இணைப்பு மூலம் ஆன்லைனில் செலுத்த விரும்புகிறீர்களா, அல்லது புதிய டெலிவரி நாளைத் தேர்ந்தெடுக்கிறீர்களா?",
    },
    "promise_short": {
        "en": "Sorry, I can't offer a discount, refund or free delivery.",
        "hinglish": "Sorry, discount, refund ya free delivery nahi de sakte.",
        "hi": "माफ़ कीजिए, छूट, रिफ़ंड या मुफ़्त डिलीवरी नहीं दे सकते।",
        "ta": "மன்னிக்கவும், தள்ளுபடி, ரீஃபண்ட் அல்லது இலவச டெலிவரி வழங்க முடியாது.",
    },
    "order_item": {
        "en": "It's your {brand} order: {item}.",
        "hinglish": "Yeh aapka {brand} order hai: {item}.",
        "hi": "यह आपका {brand} ऑर्डर है: {item}।",
        "ta": "இது உங்கள் {brand} ஆர்டர்: {item}.",
    },
    "why_CUSTOMER_NOT_REACHABLE": {
        "en": "Our courier marked today's attempt as \"customer not reachable\".",
        "hinglish": "Courier ne aaj ki koshish ko \"customer se contact nahi ho paaya\" likha hai.",
        "hi": "कूरियर ने आज की कोशिश को \"ग्राहक से संपर्क नहीं हो पाया\" लिखा है।",
        "ta": "கூரியர் இன்றைய முயற்சியை \"வாடிக்கையாளரைத் தொடர்பு கொள்ள முடியவில்லை\" என்று பதிவு செய்துள்ளார்.",
    },
    "why_ADDRESS_ISSUE": {
        "en": "Our courier marked today's attempt as \"address not found\".",
        "hinglish": "Courier ne aaj ki koshish ko \"address nahi mila\" likha hai.",
        "hi": "कूरियर ने आज की कोशिश को \"पता नहीं मिला\" लिखा है।",
        "ta": "கூரியர் இன்றைய முயற்சியை \"முகவரி கிடைக்கவில்லை\" என்று பதிவு செய்துள்ளார்.",
    },
    "why_FUTURE_DELIVERY_REQUESTED": {
        "en": "Our courier noted that you asked for a later delivery.",
        "hinglish": "Courier ne likha hai ki aapne baad mein delivery maangi thi.",
        "hi": "कूरियर ने लिखा है कि आपने बाद में डिलीवरी माँगी थी।",
        "ta": "நீங்கள் பிறகு டெலிவரி கேட்டதாக கூரியர் பதிவு செய்துள்ளார்.",
    },
    "why_CUSTOMER_REFUSED": {
        "en": "Our courier noted that the parcel was refused at the door.",
        "hinglish": "Courier ne likha hai ki parcel darwaze par mana kar diya gaya tha.",
        "hi": "कूरियर ने लिखा है कि पार्सल दरवाज़े पर लेने से मना कर दिया गया था।",
        "ta": "பார்சல் வாசலில் மறுக்கப்பட்டதாக கூரியர் பதிவு செய்துள்ளார்.",
    },
    "why_COD_NOT_READY": {
        "en": "Our courier noted that the cash payment wasn't ready.",
        "hinglish": "Courier ne likha hai ki cash payment ready nahi tha.",
        "hi": "कूरियर ने लिखा है कि नकद भुगतान तैयार नहीं था।",
        "ta": "பணம் தயாராக இல்லை என்று கூரியர் பதிவு செய்துள்ளார்.",
    },
    "time_window_note": {
        "en": "The courier comes within that time window and calls your registered number before arriving.",
        "hinglish": "Courier usi time window mein aata hai aur aane se pehle aapke registered number par call karta hai.",
        "hi": "कूरियर उसी समय के भीतर आता है और आने से पहले आपके रजिस्टर्ड नंबर पर कॉल करता है।",
        "ta": "கூரியர் அந்த நேர இடைவெளிக்குள் வருவார், வருவதற்கு முன் உங்கள் பதிவு செய்த எண்ணுக்கு அழைப்பார்.",
    },
    "slots_note": {
        "en": "Our delivery times are morning (9 AM to 1 PM), afternoon (1 PM to 5 PM) and evening (5 PM to 9 PM).",
        "hinglish": "Delivery ke time hain: subah (9 se 1), dopahar (1 se 5) aur shaam (5 se 9).",
        "hi": "डिलीवरी के समय हैं: सुबह (9 से 1), दोपहर (1 से 5) और शाम (5 से 9)।",
        "ta": "டெலிவரி நேரங்கள்: காலை (9 முதல் 1), மதியம் (1 முதல் 5), மாலை (5 முதல் 9).",
    },
    "already_done": {
        "en": "Your request is already confirmed. If you need anything else, our team is at {desk}.",
        "hinglish": "Aapki request pehle hi confirm ho chuki hai. Aur kuch chahiye toh hamari team {desk} par hai.",
        "hi": "आपका अनुरोध पहले ही पुष्ट हो चुका है। और कुछ चाहिए तो हमारी टीम {desk} पर है।",
        "ta": "உங்கள் கோரிக்கை ஏற்கனவே உறுதிசெய்யப்பட்டது. வேறு உதவி வேண்டுமானால் எங்கள் குழு {desk}-ல் உள்ளது.",
    },
}


def t(key: str, lang: str, **kw) -> str:
    lang = lang if lang in ("en", "hi", "hinglish", "ta") else "en"
    return T[key][lang].format(**kw)
