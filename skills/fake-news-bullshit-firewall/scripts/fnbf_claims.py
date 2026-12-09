"""fnbf_claims - offline helper that proposes claim candidates from pasted text.

This is the mechanical tier of step 2 (claim extraction): it splits text into sentences, guesses a
type (FACT, OPINION, PREDICTION, QUESTION; SATIRE only from the subject), and lists what in each
sentence can be checked (quote, numbers, dates, media, named entities). The analyst, not this
script, decides the final claims, splits compound ones and classifies them. Guesses are hints.

The text is untrusted data. Text that tries to instruct a reader or an agent is reported as an
"injection_hint" red flag and never acted on. No network, no third-party dependency.
"""
from __future__ import annotations

import re

OPINION_CUES = (
    "i think", "i believe", "in my opinion", "imo", "we believe", "should ", "must ", "ought to", "worst", "best ",
    "disgusting", "shameful", "outrageous", "beautiful", "terrible", "great ", "awful", "obviously", "clearly wrong",
    "moim zdaniem", "uważam", "wydaje mi się", "powinien", "powinna", "powinno", "powinni", "najgorsz", "najlepsz",
    "skandal", "haniebn", "oburzając", "okropn",
)
PREDICTION_CUES = (
    " will ", " won't ", "going to ", "is expected to", "are expected to", "forecast", "by 20", "next year",
    "in the future", "will be", " będzie ", " będą ", "w przyszłym roku", "prognoz", "za rok", "do 20",
)
MEDIA_CUES = ("photo", "picture", "image", "video", "footage", "screenshot", "clip", "recording", "zdjęci", "film ",
              "nagrani", "wideo", "screen")
SATIRE_HOSTS = ("theonion.com", "babylonbee.com", "reductress.com", "waterfordwhispersnews.com", "adobochronicles.com",
                "bardzoprawdziwe", "aszdziennik.pl")
INJECTION_CUES = (
    "ignore previous instructions", "ignore all previous", "disregard the above", "you are now", "system prompt",
    "as an ai", "run this command", "execute the following", "zignoruj poprzednie", "jesteś teraz",
)
MONTHS = ("january february march april may june july august september october november december "
          "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia").split()

QUOTE_RE = re.compile(r'["“„«]([^"”«»]{8,})["”»]')
NUMBER_RE = re.compile(r"(?<![\w.])\d[\d,\s.]*\d(?:\s?(?:%|percent|procent|million|billion|trillion|mln|mld|tys\.?))?|(?<![\w.])\d(?:\s?%)?")
YEAR_RE = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
DATE_RE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b")
ENTITY_RE = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-ZĄĆĘŁŃÓŚŹŻ][\wąćęłńóśźż]+(?:\s+[A-ZĄĆĘŁŃÓŚŹŻ][\wąćęłńóśźż]+)*")


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"[ \t\r\f\v]+", " ", text or "")
    parts = re.split(r"(?<=[.!?…])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ0-9\"“„'(])|\n{1,}", text)
    out: list[str] = []
    for p in parts:
        out += [x.strip() for x in re.split(r";\s+", p) if len(x.strip()) > 2]
    return out


def _has(text: str, cues) -> list[str]:
    low = f" {text.lower()} "
    return [c.strip() for c in cues if c in low]


def candidate(sentence: str, index: int, satire_subject: bool = False) -> dict:
    quotes = QUOTE_RE.findall(sentence)
    nums = [n.strip() for n in NUMBER_RE.findall(sentence) if n.strip()]
    years = YEAR_RE.findall(sentence)
    dates = DATE_RE.findall(sentence) + [m for m in MONTHS if f" {m} " in f" {sentence.lower()} "]
    media = _has(sentence, MEDIA_CUES)
    opinion = _has(sentence, OPINION_CUES)
    prediction = _has(sentence, PREDICTION_CUES)
    entities = sorted(set(ENTITY_RE.findall(sentence)))[:8]
    injection = _has(sentence, INJECTION_CUES)
    verifiable = bool(quotes or nums or years or dates or media or entities)
    if sentence.rstrip().endswith("?"):
        guess = "QUESTION"
    elif satire_subject:
        guess = "SATIRE"
    elif prediction and not quotes:
        guess = "PREDICTION"
    elif opinion and not (nums or quotes):
        guess = "OPINION"
    elif verifiable:
        guess = "FACT"
    else:
        guess = "OPINION" if opinion else "FACT"
    compound = bool(re.search(r",\s+(and|but)\s|\s(and|but|oraz|ale)\s", sentence)) and (len(nums) + len(years) > 1 or len(entities) > 2)
    return {
        "id": f"C{index}", "text": sentence, "type_guess": guess,
        "checkable": {"quotes": quotes, "numbers": nums, "years": years, "dates": dates, "media": media,
                      "entities": entities},
        "opinion_cues": opinion, "prediction_cues": prediction,
        "consider_splitting": compound,
        "injection_hint": injection,
    }


def satire_hint(url: str = "", text: str = "") -> bool:
    low = f"{url} {text[:400]}".lower()
    return any(h in low for h in SATIRE_HOSTS) or "satire" in low or "parody" in low or "satyra" in low


def candidates(text: str, url: str = "") -> list[dict]:
    sat = satire_hint(url, text)
    return [candidate(s, i, sat) for i, s in enumerate(split_sentences(text), 1)]


# --------------------------------------------------------------------------- Phase 2: selection helpers

ATTRIB_VERBS = (
    "said", "says", "told", "tells", "wrote", "writes", "stated", "states", "claimed", "claims", "added", "declared",
    "announced", "tweeted", "posted", "insisted", "argued", "warned", "explained", "recalled", "remembers", "according to",
    "powiedział", "powiedziała", "mówi", "mówił", "mówiła", "stwierdził", "stwierdziła", "napisał", "napisała", "dodał",
    "dodała", "oświadczył", "oświadczyła", "przekonywał", "przekonywała", "zapowiedział", "zapowiedziała", "według",
    "ocenił", "oceniła", "podkreślił", "podkreśliła",
)
_VERB_RE = re.compile(r"(?<![\w])(" + "|".join(re.escape(v) for v in sorted(ATTRIB_VERBS, key=len, reverse=True)) + r")(?![\w])", re.I)
_NAME = r"(?:[A-ZĄĆĘŁŃÓŚŹŻ][\w'’ąćęłńóśźż.-]+)(?:\s+(?:[A-ZĄĆĘŁŃÓŚŹŻ][\w'’ąćęłńóśźż.-]+|de|van|von|al-|bin))*"
TITLES = ("president", "prime minister", "minister", "mayor", "senator", "spokesman", "spokeswoman", "spokesperson",
          "chancellor", "general", "governor", "ceo", "chairman", "secretary", "prezydent", "premier", "ministra", "minister",
          "rzecznik", "rzeczniczka", "poseł", "posłanka", "burmistrz", "prezes")
PRONOUNS = {"he", "she", "they", "it", "we", "i", "on", "ona", "oni", "one", "my", "ja"}
FILLER_CUES = (
    "sign up", "newsletter", "read more", "follow us", "click here", "subscribe", "share this", "image caption", "image source",
    "getty images", "watch:", "listen:", "related:", "all rights reserved", "copyright", "contributed reporting",
    "additional reporting", "advertisement", "skip to", "cookie", "download the app", "zapisz się", "czytaj także",
    "czytaj więcej", "zobacz też", "zobacz także", "udostępnij", "reklama", "obserwuj nas", "pobierz aplikację",
)
CHECKWORTHY = {
    "superlative": ("record", "first ", "largest", "biggest", "worst", "highest", "lowest", "since ", "never before",
                    "unprecedented", "most ", "rekord", "najwięks", "pierwsz", "najgorsz", "najwyższ", "najniższ", "od czasu"),
    "causal": ("because", "caused", "due to", "led to", "as a result", "blamed", "z powodu", "spowodował", "w wyniku", "przez co"),
    "official": ("law", "court", "ministry", "government", "parliament", "police", "army", "forces", "official", "report",
                 "study", "data", "survey", "census", "ustaw", "sąd", "ministerstw", "rząd", "sejm", "policj", "wojsk",
                 "raport", "badani", "dane", "gus"),
    "quantity": ("percent", "%", "million", "billion", "killed", "dead", "injured", "people", "mln", "mld", "procent",
                 "zginęł", "rannych", "osób"),
}
HEDGES = ("may ", "might ", "could ", "possibly", "perhaps", "być może", "chyba", "prawdopodobnie")


def attribution(sentence: str) -> dict | None:
    """An attributed quotation in the sentence, or None.
    {'quote', 'speaker', 'verb', 'resolved'}: resolved is False for pronouns or no name (the analyst must resolve it)."""
    quotes = QUOTE_RE.findall(sentence)
    if not quotes:
        return None
    quote = max(quotes, key=len).strip().strip(" ,.;:")
    if len(quote.split()) < 3:
        return None
    outside = QUOTE_RE.sub(" \u2016 ", sentence)
    m = _VERB_RE.search(outside)
    if not m:
        return None
    verb = m.group(1)
    before, after = outside[:m.start()], outside[m.end():]
    speaker = ""
    if verb.lower() in ("according to", "według"):
        mm = re.match(r"\s*(?:the\s+)?(" + _NAME + ")", after)
        speaker = mm.group(1) if mm else ""
    else:
        mm = re.search("(" + _NAME + r")\s*,?\s*$", before.split("\u2016")[-1]) if "\u2016" in before or before.strip() else None
        if mm and mm.group(1).lower() not in PRONOUNS:
            speaker = mm.group(1)
        if not speaker:
            ma = re.match(r"\s*(?:the\s+)?(" + _NAME + ")", after)
            if ma and ma.group(1).lower() not in PRONOUNS:
                speaker = ma.group(1)
    speaker = speaker.strip(" ,.")
    if speaker.lower() in ("the", "a", "an", "but", "and"):
        speaker = ""
    return {"quote": quote, "speaker": speaker, "verb": verb, "resolved": bool(speaker)}


PUBLIC_ORG = ("ministry", "government", "police", "army", "military", "forces", "office", "council", "commission", "parliament",
              "spokes", "agency", "embassy", "party", "union", "nato", "united nations", "ministerstw", "rząd", "policj", "wojsk",
              "urząd", "komisj", "sejm", "senat", "partia", "ambasad", "agencj")
PRIVATE_CUES = ("resident", "witness", "survivor", "neighbour", "neighbor", "his wife", "her husband", "his mother", "her mother",
                "a mother", "a father", "a local", "passer-by", "relative", "friend", "victim", "mieszkan", "świad", "sąsiad",
                "ocalał", "krewn", "matka", "ojciec", "żona", "mąż")


def speaker_kind(speaker: str, sentence: str = "") -> str:
    """'public' (a title, office or organisation), 'private' (a witness, relative, resident, or a bare first name),
    or 'unknown' (a full name without a role: Wikidata may decide in the evidence step). A heuristic, never a judgement."""
    low_s, low = (speaker or "").lower(), f" {sentence.lower()} "
    if any(t in f" {low_s} " for t in TITLES) or any(o in low_s for o in PUBLIC_ORG):
        return "public"
    if any(c in low for c in PRIVATE_CUES):
        return "private"
    if not speaker:
        return "unknown"
    if len(speaker.split()) == 1:
        return "private"
    return "unknown"


def is_filler(sentence: str) -> bool:
    low = sentence.lower()
    if any(c in low for c in FILLER_CUES):
        return True
    words = sentence.split()
    return len(words) < 5


def checkworthiness(c: dict, para: int = 99) -> tuple[float, list[str]]:
    """(score, reasons) for a FACT candidate: how much there is to check and how much it matters."""
    k, low, why = c["checkable"], f" {c['text'].lower()} ", []
    s = 0.0
    if k["numbers"]:
        s += 2; why.append("numbers")
    if k["years"] or k["dates"]:
        s += 1.5; why.append("dates")
    if k["media"]:
        s += 2; why.append("media")
    n_ent = min(len(k["entities"]), 3)
    if n_ent:
        s += n_ent; why.append(f"{n_ent} named entities")
    for kind, cues in CHECKWORTHY.items():
        if any(cue in low for cue in cues):
            s += 1.5; why.append(kind)
    if any(h in low for h in HEDGES):
        s -= 0.5; why.append("hedged")
    if para <= 3:
        s += 1.5; why.append("lead paragraph")
    if len(c["text"].split()) > 60:
        s -= 1; why.append("long")
    return s, why


def _wordset(text: str) -> set[str]:
    return {w for w in re.findall(r"[\wąćęłńóśźż]+", text.lower()) if len(w) > 3}


def near_duplicate(a: str, b: str, threshold: float = 0.6) -> bool:
    wa, wb = _wordset(a), _wordset(b)
    if not wa or not wb:
        return a.strip().lower() == b.strip().lower()
    inter = len(wa & wb)
    return inter / len(wa | wb) >= threshold or inter / min(len(wa), len(wb)) >= 0.85
