"""Urdu script, menu-name pronunciation, and speech number helpers."""

from __future__ import annotations

import re

_URDU_NUMBERS = (
    "صفر", "ایک", "دو", "تین", "چار", "پانچ", "چھ", "سات", "آٹھ", "نو",
    "دس", "گیارہ", "بارہ", "تیرہ", "چودہ", "پندرہ", "سولہ", "سترہ", "اٹھارہ", "انیس",
    "بیس", "اکیس", "بائیس", "تئیس", "چوبیس", "پچیس", "چھبیس", "ستائیس", "اٹھائیس", "انتیس",
    "تیس", "اکتیس", "بتیس", "تینتیس", "چونتیس", "پینتیس", "چھتیس", "سینتیس", "اڑتیس", "انتالیس",
    "چالیس", "اکتالیس", "بیالیس", "تینتالیس", "چوالیس", "پینتالیس", "چھیالیس", "سینتالیس", "اڑتالیس", "انچاس",
    "پچاس", "اکیاون", "باون", "ترپن", "چون", "پچپن", "چھپن", "ستاون", "اٹھاون", "انسٹھ",
    "ساٹھ", "اکسٹھ", "باسٹھ", "تریسٹھ", "چونسٹھ", "پینسٹھ", "چھیاسٹھ", "سڑسٹھ", "اڑسٹھ", "انہتر",
    "ستر", "اکہتر", "بہتر", "تہتر", "چوہتر", "پچھتر", "چھہتر", "ستتر", "اٹھہتر", "اناسی",
    "اسی", "اکیاسی", "بیاسی", "تراسی", "چوراسی", "پچاسی", "چھیاسی", "ستاسی", "اٹھاسی", "نواسی",
    "نوے", "اکانوے", "بانوے", "ترانوے", "چورانوے", "پچانوے", "چھیانوے", "ستانوے", "اٹھانوے", "ننانوے",
)

_WORD_URDU = {
    "a": "اے", "and": "اینڈ", "the": "دی", "for": "فار", "is": "از", "not": "ناٹ", "why": "وائے",
    "one": "ون", "two": "ٹو", "three": "تھری", "five": "فائیو", "o": "او", "only": "اونلی",
    "pakistani": "پاکستانی", "hotpot": "ہاٹ پاٹ", "real": "ریئل", "tikka": "تکہ", "pizza": "پیزا",
    "fajita": "فاہیتا", "sicilian": "سیسیلین", "bonfire": "بون فائر", "chicken": "چکن", "supreme": "سپریم",
    "achar": "اچار", "passion": "پیشن", "cheese": "چیز", "pepperoni": "پیپرونی", "max": "میکس",
    "signature": "سگنیچر", "special": "سپیشل", "american": "امریکن", "crispy": "کرسپی", "behari": "بہاری",
    "super": "سپر", "kebab": "کباب", "peri": "پیری", "slice": "سلائس", "tender": "ٹینڈر",
    "strips": "سٹرپس", "half": "ہاف", "new": "نیو", "york": "یارک", "stuff": "اسٹف",
    "stuffed": "اسٹفڈ", "crust": "کرسٹ", "premium": "پریمیم", "arabic": "عربک", "ranch": "رینچ",
    "italian": "اطالین", "malai": "ملائی", "creamy": "کریمی", "melt": "میلٹ", "dynamite": "ڈائنامائٹ",
    "ultimate": "الٹیمیٹ", "california": "کیلیفورنیا", "fiery": "فائری", "twister": "ٹوئسٹر", "tonight": "ٹونائٹ",
    "royal": "رائل", "pasta": "پاستا", "mexican": "میکسیکن", "burger": "برگر", "double": "ڈبل",
    "xtreme": "ایکسٹریم", "thunder": "تھنڈر", "zinger": "زنگر", "patty": "پیٹی", "chapli": "چپلی",
    "sandwich": "سینڈوچ", "mughlai": "مغلائی", "grill": "گرل", "grilled": "گرلڈ", "sauce": "ساس",
    "wrap": "ریپ", "fillet": "فلے", "trio": "ٹریو", "crunchy": "کرنچی", "madness": "میڈنیس",
    "pocket": "پاکٹ", "cheesy": "چیزی", "wings": "ونگز", "roll": "رول", "tortilla": "ٹورٹیلا",
    "oven": "اوون", "baked": "بیکڈ", "loaded": "لوڈڈ", "masala": "مسالا", "fries": "فرائز",
    "plain": "پلین", "mayo": "مایو", "poppers": "پاپرز", "nuggets": "نگٹس", "jalapeno": "جلاپینو",
    "fried": "فرائیڈ", "shake": "شیک", "shakes": "شیکس", "oreo": "اوریو", "pleasure": "پلیژر",
    "chocolate": "چاکلیٹ", "overdoze": "اوور ڈوز", "salted": "سالٹڈ", "caramel": "کیرامل",
    "nut": "نٹ", "praline": "پرالین", "pinkie": "پنکی", "barbie": "باربی", "mango": "مینگو",
    "heaven": "ہیون", "brownie": "براؤنی", "nutella": "نیٹیلا", "vanilla": "ونیلا", "classic": "کلاسک",
    "pina": "پینا", "colada": "کولاڈا", "kitkat": "کٹ کیٹ", "lotus": "لوٹس", "cardamom": "الائچی",
    "chai": "چائے", "kulfi": "قلفی", "pista": "پستہ", "strawberry": "اسٹرابیری", "tutti": "ٹوٹی",
    "frutti": "فروٹی", "mint": "منٹ", "margarita": "مارگریٹا", "apple": "ایپل", "blue": "بلو",
    "charger": "چارجر", "fresh": "فریش", "lime": "لائم", "coffee": "کافی", "cold": "کولڈ",
    "cappuccino": "کیپوچینو", "latte": "لاٹے", "tea": "ٹی", "karak": "کڑک", "water": "واٹر",
    "drink": "ڈرنک", "drinks": "ڈرنکس", "deal": "ڈیل", "student": "اسٹوڈنٹ", "birthday": "برتھ ڈے",
    "better": "بیٹر", "box": "باکس", "changer": "چینجر", "clock": "کلاک", "crazy": "کریزی",
    "final": "فائنل", "fix": "فکس", "fun": "فن", "game": "گیم", "hunger": "ہنگر", "ice": "آئس",
    "loaded": "لوڈڈ", "platter": "پلیٹر", "show": "شو", "showdown": "شو ڈاؤن", "stopper": "اسٹاپر",
    "than": "دین", "time": "ٹائم", "treat": "ٹریٹ", "value": "ویلیو", "large": "بڑا", "regular": "ریگولر",
    "small": "چھوٹا", "medium": "درمیانہ", "xl": "ایکس ایل", "pcs": "عدد", "pc": "عدد",
    "litre": "لیٹر", "liter": "لیٹر", "tin": "ٹن", "extra": "اضافی", "olive": "زیتون", "mayo": "مایو",
    "biscuit": "بسکٹ", "bottled": "بوتل والا", "bully": "بُلی", "burgers": "برگرز",
    "chip": "چِپ", "cream": "کریم", "crown": "کراؤن", "dip": "ڈِپ", "dips": "ڈِپس",
    "flavours": "فلیورز", "frappuccino": "فرپچینو", "full": "پورا", "hot": "گرم",
    "house": "ہاؤس", "iced": "آئسڈ", "l": "لیٹر", "ml": "ملی لیٹر",
    "mocktail": "ماک ٹیل", "party": "پارٹی", "pieces": "پیس", "pineapple": "انناس",
    "pizzas": "پیزے", "rolls": "رولز", "sandwiches": "سینڈوچز", "scoops": "اسکوپ",
    "served": "سرو کیا گیا", "spicy": "مصالحے دار", "steak": "اسٹیک", "with": "کے ساتھ",
    "wraps": "ریپس", "margherita": "مارگریٹا", "garlic": "گارلک", "bread": "بریڈ",
    "soft": "سافٹ", "chilled": "ٹھنڈا", "tomato": "ٹماٹر",
    "menu": "مینو", "price": "قیمت", "prices": "قیمتیں", "available": "دستیاب",
    "size": "سائز", "sizes": "سائز", "total": "کل", "order": "آرڈر",
    "number": "نمبر", "restaurant": "ریسٹورنٹ", "delivery": "ڈیلیوری",
    "pickup": "پک اپ", "confirm": "تصدیق", "extras": "اضافی چیزیں",
    "bbq": "باربی کیو", "barbecue": "باربی کیو", "naan": "نان", "seekh": "سیخ",
    "sauce": "ساس", "mushroom": "مشروم", "onion": "پیاز", "beef": "بیف",
    "mutton": "مٹن", "pepper": "پیپر", "corn": "کارن", "combo": "کومبو",
    "family": "فیملی", "meal": "میل", "cheddar": "چیڈر", "mozzarella": "موزریلا",
}

_LETTER_URDU = {
    "a": "ا", "b": "ب", "c": "ک", "d": "ڈ", "e": "ے", "f": "ف",
    "g": "گ", "h": "ہ", "i": "ی", "j": "ج", "k": "ک", "l": "ل",
    "m": "م", "n": "ن", "o": "و", "p": "پ", "q": "ک", "r": "ر",
    "s": "س", "t": "ٹ", "u": "و", "v": "و", "w": "و", "x": "کس",
    "y": "ی", "z": "ز",
}
_DIGRAPH_URDU = {
    "tch": "چ", "sh": "ش", "ch": "چ", "kh": "خ", "gh": "غ", "ph": "ف",
    "th": "تھ", "dh": "دھ", "zh": "ژ", "aa": "آ", "ee": "ی", "ii": "ی",
    "oo": "و", "ou": "او", "ow": "او", "ai": "ے", "ay": "ے", "ck": "ک",
}
_LETTER_NAMES_URDU = {
    "a": "اے", "b": "بی", "c": "سی", "d": "ڈی", "e": "ای", "f": "ایف",
    "g": "جی", "h": "ایچ", "i": "آئی", "j": "جے", "k": "کے", "l": "ایل",
    "m": "ایم", "n": "این", "o": "او", "p": "پی", "q": "کیو", "r": "آر",
    "s": "ایس", "t": "ٹی", "u": "یو", "v": "وی", "w": "ڈبلیو", "x": "ایکس",
    "y": "وائے", "z": "زیڈ",
}


def _urdu_pronunciation(word: str) -> str:
    """Give unknown Latin menu words a readable Urdu-script approximation."""
    if word.isupper() and 2 <= len(word) <= 5:
        return " ".join(_LETTER_NAMES_URDU.get(char.lower(), char) for char in word)
    lowered = word.casefold()
    result = []
    index = 0
    while index < len(lowered):
        matched = next(
            ((latin, urdu) for latin, urdu in sorted(_DIGRAPH_URDU.items(), key=lambda pair: -len(pair[0]))
             if lowered.startswith(latin, index)),
            None,
        )
        if matched:
            latin, urdu = matched
            result.append(urdu)
            index += len(latin)
        else:
            result.append(_LETTER_URDU.get(lowered[index], lowered[index]))
            index += 1
    return "".join(result)


def urdu_number(value: int) -> str:
    """Return common menu amounts as spoken Urdu words."""
    value = int(value)
    if value < 0:
        return "منفی " + urdu_number(-value)
    if value < 100:
        return _URDU_NUMBERS[value]
    if value < 1000:
        hundreds, remainder = divmod(value, 100)
        lead = "ایک سو" if hundreds == 1 else f"{urdu_number(hundreds)} سو"
        return lead if not remainder else f"{lead} {urdu_number(remainder)}"
    if value < 100_000:
        thousands, remainder = divmod(value, 1000)
        lead = "ایک ہزار" if thousands == 1 else f"{urdu_number(thousands)} ہزار"
        return lead if not remainder else f"{lead} {urdu_number(remainder)}"
    if value < 1_000_000:
        lakhs, remainder = divmod(value, 100_000)
        lead = "ایک لاکھ" if lakhs == 1 else f"{urdu_number(lakhs)} لاکھ"
        return lead if not remainder else f"{lead} {urdu_number(remainder)}"
    return str(value)


def urdu_menu_name(text: str) -> str:
    """Pronounce known platform menu names in Urdu script for the local Urdu voice."""
    phrases = {
        "served with fries and dip": "فرائز اور ڈِپ کے ساتھ پیش کیا جاتا ہے",
        "2 scoops regular / 3 scoops large": "ریگولر کپ میں دو اسکوپ، بڑے کپ میں تین اسکوپ",
        "two flavours, half and half": "دو ذائقے، آدھا آدھا",
        "bottled water": "بوتل والا پانی",
        "house signature pizza": "ریسٹورنٹ کا خاص پیزا",
        "party value deal": "پارٹی کے لیے خاص آفر",
    }
    phrase = phrases.get(text.casefold().strip())
    if phrase:
        return phrase
    return re.sub(
        r"[A-Za-z]+",
        lambda match: _WORD_URDU.get(match.group(0).casefold()) or _urdu_pronunciation(match.group(0)),
        text,
    )


def prepare_urdu_speech(text: str) -> str:
    """Normalize prices, order references, and Latin menu terms before Urdu TTS."""
    letters = {
        "A": "اے", "B": "بی", "C": "سی", "D": "ڈی", "E": "ای",
        "F": "ایف", "G": "جی", "H": "ایچ", "I": "آئی", "J": "جے",
        "K": "کے", "L": "ایل", "M": "ایم", "N": "این", "O": "او",
        "P": "پی", "Q": "کیو", "R": "آر", "S": "ایس", "T": "ٹی",
        "U": "یو", "V": "وی", "W": "ڈبلیو", "X": "ایکس", "Y": "وائے", "Z": "زیڈ",
    }

    def say_order(match: re.Match[str]) -> str:
        code = match.group(0)
        suffix = code.split("-", 1)[1]
        return "آر اے " + "، ".join(
            urdu_number(int(char)) if char.isdigit() else letters.get(char.upper(), char)
            for char in suffix
        )

    prepared = re.sub(r"\bRA-[A-Fa-f0-9]{6,}\b", say_order, text)
    prepared = re.sub(r"\bRs\.?\s*(\d+(?:\.\d{1,2})?)", lambda m: f"{_spoken_amount(m.group(1))} روپے", prepared, flags=re.I)
    prepared = re.sub(r"\bPKR\s*(\d+(?:\.\d{1,2})?)", lambda m: f"{_spoken_amount(m.group(1))} روپے", prepared, flags=re.I)
    prepared = re.sub(r"\d+(?:\.\d{1,2})?", lambda m: _spoken_amount(m.group(0)), prepared)
    return urdu_menu_name(prepared)


def _spoken_amount(value: str) -> str:
    if "." in value:
        whole, fraction = value.split(".", 1)
        return f"{urdu_number(int(whole))} اعشاریہ {urdu_number(int(fraction))}"
    return urdu_number(int(value))
