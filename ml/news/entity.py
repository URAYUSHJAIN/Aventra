"""News → instrument linking (ML Pipeline §9). Low-confidence matches are never linked.

Aliases come from the Instrument Master (curated seed aliases, listing names with legal suffixes removed,
tickers). Matching is done only against the candidate instruments of a request, so it does not scale with the
size of the universe and never links an article to an unrelated instrument.

`link_entities` is for feeds that are already about the instrument (provider ticker tags). `link_general_news` is for
an unfiltered stream of all news (GDELT), where a name such as Target, Avalanche or Titan is usually something else:
there a match also needs the spelling of a name and, for one-word names and tickers, the words of a market story.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from ml import config
from ml.data import store
from ml.instruments.master import name_aliases

CONFIDENCE = {"explicit_metadata": 1.0, "strong_alias": 0.95, "weak_alias": 0.7}


def _contains(text: str, alias: str) -> bool:
    # Short upper-case aliases (tickers such as "TCS", "RIL") must match case-sensitively as whole words.
    flags = 0 if alias.isupper() and len(alias) <= 10 else re.IGNORECASE
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", text, flags) is not None


def alias_profile(instrument: dict) -> dict:
    """strong/weak/exclude alias lists for one master row (falls back to name + ticker when none are stored)."""
    stored = instrument.get("aliases") or []
    profile = {"strong": [], "weak": [], "exclude": []}
    for alias in stored:
        kind = "strong" if alias["kind"] in {"strong", "ticker"} else alias["kind"]
        profile.setdefault(kind, []).append(alias["alias"])
    if not profile["strong"]:
        profile["strong"] = name_aliases(instrument.get("name", ""))
        symbol = instrument.get("symbol") or ""
        if len(symbol) >= 3 and symbol.isupper():   # very short tickers produce false matches in prose
            profile["strong"].append(symbol)
    return profile


def match_instrument(text: str, profile: dict) -> tuple[float, str] | None:
    scrubbed = text
    for phrase in profile.get("exclude", []):   # remove mentions of different companies sharing the name
        scrubbed = re.sub(re.escape(phrase), " ", scrubbed, flags=re.IGNORECASE)
    if any(_contains(scrubbed, alias) for alias in profile.get("strong", [])):
        return CONFIDENCE["strong_alias"], "strong_alias"
    if any(_contains(scrubbed, alias) for alias in profile.get("weak", [])):
        return CONFIDENCE["weak_alias"], "weak_alias"
    return None


def link_entities(headline: str, summary: str = "", explicit_ids: list[str] | None = None, candidates: list[str] | None = None,
                  profiles: dict[str, dict] | None = None) -> list[dict]:
    """Return [{instrument_id, entity_match_confidence, mapping_method}] at/above ENTITY_MIN_CONFIDENCE.

    `candidates`: instrument IDs to test (their aliases are loaded from the master unless `profiles` is given).
    """
    text = f"{headline} {summary}"
    links = {iid: (CONFIDENCE["explicit_metadata"], "explicit_metadata") for iid in (explicit_ids or [])}
    for iid in candidates or []:
        if iid in links:
            continue
        profile = (profiles or {}).get(iid)
        if profile is None:
            row = store.get_instrument(iid)
            if row is None:
                continue
            profile = alias_profile(row)
        match = match_instrument(text, profile)
        if match:
            links[iid] = match
    return [{"instrument_id": iid, "entity_match_confidence": confidence, "mapping_method": method}
            for iid, (confidence, method) in links.items() if confidence >= config.ENTITY_MIN_CONFIDENCE]


# ------------------------------------------------------------------------------------------------ general news streams
_LINKING_WORDS = {"of", "and", "the", "in", "for", "on", "to", "a", "an", "at", "by", "with", "from", "as", "or", "vs", "is"}
_EQUITY_CONTEXT = re.compile(r"\b(?:shares?|stocks?|nifty|sensex|nse|bse|nasdaq|nyse|dividend|earnings|brokerages?|investors?|analysts?|shareholders?|market cap(?:italisation|italization)?|"
                             r"ipo|net profit|profits?|revenues?|quarterly|q[1-4]|fy\d\d|ebitda|crore|buyback|bonus issue)\b", re.IGNORECASE)
_CRYPTO_NAMES = {"bitcoin", "ethereum"}       # not used for anything else, so they need no further context
_CRYPTO_CONTEXT = re.compile(r"\b(?:crypto(?:s|currency|currencies)?|bitcoin|btc|ethereum|blockchain|altcoins?|stablecoins?|defi|tokens?|memecoins?|web3|on-chain|binance|coinbase)\b", re.IGNORECASE)
_MARKET_NOUN = re.compile(r"(?:['’]s)?\s+(?:shares?|stocks?|share price|q[1-4]|net profit|profit|earnings|results|revenue|dividend|market cap|buyback|token|coin|crypto|etfs?)\b", re.IGNORECASE)
# Different things whose name starts with the name of a coin.
_LONGER_NAMES = {"bitcoin": r"\s+(?:cash|sv|gold)\b", "ethereum": r"\s+(?:classic|name service)\b", "ripple": r"\s+effects?\b", "solana": r"\s+beach\b"}
# Different things whose name ends with the name of a company.
_LONGER_NAMES_BEFORE = {"titan": r"\battack on\s+$"}
# "Shares" is also a verb (a star shares a photo). It is read as the noun only before a word that follows it in market stories, or after a word that needs a noun.
_SHARES = re.compile(r"(?P<before>[\w%'’-]+\s+)?\b(?P<word>[Ss]hares|SHARES)\b(?=(?P<after>\s+[^\s]+)?)")
_NOUN_BEFORE = re.compile(r"(?:\d[\d,.]*|of|in|its|their|the|these|those|buys?|bought|sells?|sold|buying|selling|million|billion|lakhs?|crores?|more|bonus|equity|preference|outstanding|listed|"
                          r"new|unlisted|promoter|pledged|lifts?|tech|bank|banking|it|auto|metal|psu|pharma|energy|retail|global|asian|european|indian|us)\s+", re.IGNORECASE)
_NOUN_AFTER = re.compile(r"\s+(?:[^\w'’\"“‘#@].*|prices?|holders?|capital|sale|market|buy-?backs?|swap|split|allotment|transfer|issue|offer|exchange|target|today|now|this|yesterday|on|in|of|at|to|for|from|by|as|and|or|"
                         r"after|before|amid|ahead|near|under|over|below|above|against|despite|following|since|while|when|if|with|worth|down|up|flat|higher|lower|mixed|steady|sharply|slightly|marginally|nearly|almost|"
                         r"is|are|was|were|be|been|has|have|had|may|might|could|can|will|would|should|do|did|not|that|which|"
                         r"(?:fall|gain|rise|jump|drop|slip|slide|surge|soar|rall(?:y|ie)|climb|tumble|plunge|plummet|crash|sink|dip|decline|advance|rebound|recover|retreat|ease|edge|inch|zoom|spike|skyrocket|rocket|"
                         r"tank|nosedive|dive|slump|crack|shed|lose|add|hit|touch|reach|trade|open|close|end|settle|start|begin|list|debut|extend|snap|halt|move|swing|remain|stay|hold|stand|continue|outperform|"
                         r"underperform|react|respond|correct|bleed|suffer|pop|leap|bounce|cross|breach|top|scale|near|turn|go|get|see|look|make|come|keep|fetch|command|yield|double|triple|quadruple|halve|erase|pare|trim|give|"
                         r"test|break|buck|lead|lag|drag|weigh|attract|draw|offer|deliver|return|cost|change|decide|freeze|frozen|suspend|resume)(?:s|es|d|ed|ing|ping|ning|ting)?|"
                         r"rose|fell|sank|slid|shrank|began|lost|won|held|stood|went|got|saw|came|kept|broke|led|gave|froze|rising|losing|sliding|trading|closing|surging|soaring|easing|"
                         r"\d[\d.,]*\s?(?:%|pc|per|percent))(?![\w-])", re.IGNORECASE)
# Upper-case words that are common abbreviations as well as listed tickers.
_AMBIGUOUS_TICKERS = {"ALL", "AMA", "API", "ATH", "ATM", "CEO", "CFO", "DAO", "DEX", "ETF", "EUR", "FED", "GBP", "GDP", "ICO", "IPO", "KYC", "NFT", "NOW", "ONE", "SEC", "THE", "TRY", "UAE", "USA", "USD", "WHO", "WIN"}


def _without_verb_shares(text: str) -> str:
    """`text` with the verb "shares" written as "shared", which none of the market patterns accepts."""
    def read(found: re.Match) -> str:
        before, word, after = found["before"] or "", found["word"], found["after"]
        noun = after is None or _NOUN_BEFORE.fullmatch(before) or _NOUN_AFTER.match(text[found.end():])
        return found[0] if noun else before + word[0] + ("HARED" if word.isupper() else "hared")
    return _SHARES.sub(read, text)


@lru_cache(maxsize=1)
def common_words() -> frozenset[str]:
    lines = (Path(__file__).with_name("common_words.txt")).read_text(encoding="utf-8").splitlines()
    return frozenset(line for line in lines if line and not line.startswith("#"))


def general_profile(instrument: dict) -> dict:
    """{names, tickers, weak, exclude, crypto} for `link_general_news`; names are kept apart from tickers because they follow different rules."""
    stored = instrument.get("aliases") or []
    full_name = instrument.get("name") or ""
    profile = {"names": [], "tickers": [], "weak": [], "exclude": [], "crypto": instrument.get("asset_class") == "crypto"}
    for alias in stored:
        text = re.sub(r"\s+", " ", alias["alias"]).strip(" .,-")
        if len(text) < 3 or "/" in text:              # "BTC / USDT" is a pair, not a name
            continue
        if alias["kind"] in {"weak", "exclude"}:
            profile[alias["kind"]].append(text)
        elif alias["kind"] == "ticker" or (text.isupper() and " " not in text and not full_name.isupper()):
            profile["tickers"].append(text)
        else:
            profile["names"].append(text)
            shorter = re.sub(r"\s+\(?india\)?$", "", text, flags=re.IGNORECASE)      # "Maruti Suzuki India" is written "Maruti Suzuki"
            if shorter != text and " " in shorter and shorter.split()[-1].lower() not in _LINKING_WORDS:      # but not "Bank of [India]"
                profile["names"].append(shorter)
    if not stored and "/" not in full_name:
        profile["names"] = name_aliases(full_name)
    profile["needles"] = [alias.lower() for alias in profile["names"] + profile["tickers"] + profile["weak"]]       # cheap test before the rules
    return profile


def _headline_case(text: str) -> bool:
    """True when most words are capitalised anyway, so that a capital letter says nothing about a name."""
    words = re.findall(r"(?<![\w'’])[A-Za-z][a-z]{3,}", text)[1:]
    return len(words) < 3 or sum(word[0].isupper() for word in words) / len(words) > 0.6


def _is_name(text: str, start: int, end: int, headline_case: bool, one_word: bool) -> bool:
    """The occurrence is written as a name and is not a part of a longer name (Reserve [Bank of India], [Trent] Alexander-Arnold)."""
    words = text[start:end].split()
    if not all(word[0].isupper() or word[0].isdigit() or word[0] in "&(" or word.lower() in _LINKING_WORDS for word in words):
        return False
    before = re.search(r"([\w&]+) $", text[:start])
    if before and before[1][0].isupper() and before[1].lower() not in _LINKING_WORDS and (not headline_case or words[0].lower() in common_words()):
        return False
    after = re.match(r"[ -]([A-Z][a-z]+)", text[end:])
    return not (one_word and after and not headline_case)


def _general_match(text: str, market_words: set[str], profile: dict) -> tuple[float, str] | None:
    for phrase in profile["exclude"]:
        text = re.sub(re.escape(phrase), " ", text, flags=re.IGNORECASE)
    headline_case = _headline_case(text)
    for name in profile["names"]:
        words = name.lower().split()
        context = market_words - {name.upper()}       # the name itself is not evidence for a market story (BTC Pharma)
        one_word, ordinary = len(words) == 1, all(word in common_words() or word in _LINKING_WORDS for word in words)
        exchange = not profile["crypto"] and one_word and _EQUITY_CONTEXT.fullmatch(name) is not None     # BSE Limited: the word nearly always means the exchange
        longer, longer_before = (_LONGER_NAMES.get(words[0]), _LONGER_NAMES_BEFORE.get(words[0])) if one_word else (None, None)
        for found in re.finditer(rf"(?<![\w.@-]){re.escape(name)}(?![\w@]|\.\w)", text, re.IGNORECASE):
            start, end = found.span()
            if (longer and re.match(longer, text[end:], re.IGNORECASE)) or (longer_before and re.search(longer_before, text[:start], re.IGNORECASE)):
                continue
            if profile["crypto"] and name.lower() in _CRYPTO_NAMES:
                return CONFIDENCE["strong_alias"], "strong_alias"
            if not _is_name(text, start, end, headline_case, one_word and not _MARKET_NOUN.match(text[end:])):
                continue
            if not one_word and not ordinary:
                return CONFIDENCE["strong_alias"], "strong_alias"
            # A capital proves nothing at the start of a sentence or in a headline in title case.
            informative = not headline_case and re.search(r"[^\s.!?:“\"'‘|]\s*$", text[:start]) is not None
            if not one_word and informative:
                return CONFIDENCE["strong_alias"], "strong_alias"
            if context and (not (ordinary or exchange) or (informative and not exchange) or _MARKET_NOUN.match(text[end:])):
                return CONFIDENCE["strong_alias"], "strong_alias"
    letters = [c for c in text if c.isalpha()]
    shouting = bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.5
    for ticker in profile["tickers"]:
        if market_words - {ticker} and not shouting and len(ticker) >= 3 and ticker not in _AMBIGUOUS_TICKERS and ticker not in {"BSE", "NSE"} \
                and re.search(rf"(?<![\w.@&-])(?<![A-Z]{{2}} ){re.escape(ticker)}(?![\w@&]|\.\w)", text):
            return CONFIDENCE["strong_alias"], "strong_alias"
    for alias in profile["weak"]:
        for found in re.finditer(rf"(?<![\w-]){re.escape(alias)}(?!\w)", text):
            if _MARKET_NOUN.match(text[found.end():]):
                return CONFIDENCE["weak_alias"], "weak_alias"
    return None


def link_general_news(headline: str, summary: str, profiles: dict[str, dict]) -> list[dict]:
    """Same result shape and confidence floor as `link_entities`, with the stricter rules for unfiltered news. `profiles`: instrument ID → `general_profile`."""
    headline, summary = _without_verb_shares(headline), _without_verb_shares(summary or "")
    both = f"{headline} {summary}"
    lowered = both.lower()
    market_words = {crypto: {found[0].upper() for found in pattern.finditer(both)} for crypto, pattern in ((True, _CRYPTO_CONTEXT), (False, _EQUITY_CONTEXT))}
    links = []
    for iid, profile in profiles.items():
        if not any(needle in lowered for needle in profile["needles"]):
            continue
        context = market_words[profile["crypto"]]
        match = _general_match(headline, context, profile) or (_general_match(summary, context, profile) if summary else None)
        if match and match[0] >= config.ENTITY_MIN_CONFIDENCE:
            links.append({"instrument_id": iid, "entity_match_confidence": match[0], "mapping_method": match[1]})
    return links
