"""Names, symbols and kinds of instruments. Unknown names are looked up, and an unclear name is asked back."""
import re
from dataclasses import dataclass, field


@dataclass
class Instrument:
    symbol: str                 # Yahoo symbol, e.g. RELIANCE.NS, ^NSEI, USDINR=X
    name: str
    exchange: str               # NSE, BSE, INDEX, FOREX
    kind: str                   # stock, index, forex
    upstox_key: str = ""        # e.g. NSE_EQ|INE002A01018, filled by the Upstox provider
    notes: list = field(default_factory=list)

    @property
    def short(self):
        return self.symbol.replace(".NS", "").replace(".BO", "").replace("=X", "").lstrip("^")


INDICES = {
    "nifty 50": ("^NSEI", "NIFTY 50", "NSE_INDEX|Nifty 50"), "nifty": ("^NSEI", "NIFTY 50", "NSE_INDEX|Nifty 50"),
    "bank nifty": ("^NSEBANK", "NIFTY BANK", "NSE_INDEX|Nifty Bank"), "nifty bank": ("^NSEBANK", "NIFTY BANK", "NSE_INDEX|Nifty Bank"),
    "sensex": ("^BSESN", "S&P BSE SENSEX", "BSE_INDEX|SENSEX"), "nifty next 50": ("^NSMIDCP", "NIFTY NEXT 50", "NSE_INDEX|Nifty Next 50"),
    "nifty midcap 100": ("NIFTY_MIDCAP_100.NS", "NIFTY MIDCAP 100", "NSE_INDEX|NIFTY MIDCAP 100"), "nifty midcap": ("NIFTY_MIDCAP_100.NS", "NIFTY MIDCAP 100", "NSE_INDEX|NIFTY MIDCAP 100"),
    "nifty smallcap 100": ("^CNXSC", "NIFTY SMALLCAP 100", "NSE_INDEX|NIFTY SMLCAP 100"), "nifty smallcap": ("^CNXSC", "NIFTY SMALLCAP 100", "NSE_INDEX|NIFTY SMLCAP 100"),
    "nifty it": ("^CNXIT", "NIFTY IT", "NSE_INDEX|Nifty IT"), "nifty auto": ("^CNXAUTO", "NIFTY AUTO", "NSE_INDEX|Nifty Auto"),
    "nifty pharma": ("^CNXPHARMA", "NIFTY PHARMA", "NSE_INDEX|Nifty Pharma"), "nifty fmcg": ("^CNXFMCG", "NIFTY FMCG", "NSE_INDEX|Nifty FMCG"),
    "nifty metal": ("^CNXMETAL", "NIFTY METAL", "NSE_INDEX|Nifty Metal"), "nifty energy": ("^CNXENERGY", "NIFTY ENERGY", "NSE_INDEX|Nifty Energy"),
    "nifty realty": ("^CNXREALTY", "NIFTY REALTY", "NSE_INDEX|Nifty Realty"), "nifty psu bank": ("^CNXPSUBANK", "NIFTY PSU BANK", "NSE_INDEX|Nifty PSU Bank"),
    "india vix": ("^INDIAVIX", "INDIA VIX", "NSE_INDEX|India VIX"),
}
SECTORS = ["nifty bank", "nifty it", "nifty auto", "nifty pharma", "nifty fmcg", "nifty metal", "nifty energy", "nifty realty", "nifty psu bank"]

FOREX = {  # pair: (Yahoo symbol, what the number is)
    "usd inr": "USDINR=X", "eur inr": "EURINR=X", "gbp inr": "GBPINR=X", "jpy inr": "JPYINR=X",
    "eur usd": "EURUSD=X", "gbp usd": "GBPUSD=X", "usd jpy": "USDJPY=X", "aud usd": "AUDUSD=X", "usd chf": "USDCHF=X", "usd cad": "USDCAD=X",
}
FOREX_NOTE = ("Indicative interbank rate from the data provider, not a price of an exchange-traded contract. "
              "Indian residents may trade currency derivatives only on recognised exchanges (NSE, BSE, MSE) or RBI-authorised platforms, "
              "for permitted purposes. SERA gives analysis only and never connects to offshore forex platforms.")
CURRENCY_WORDS = {"dollar": "usd", "dollars": "usd", "us dollar": "usd", "rupee": "inr", "rupees": "inr", "indian rupee": "inr", "euro": "eur", "euros": "eur",
                  "pound": "gbp", "pounds": "gbp", "sterling": "gbp", "yen": "jpy", "japanese yen": "jpy", "aussie": "aud", "swiss franc": "chf", "canadian dollar": "cad"}

STOCKS = {  # spoken name: NSE symbol
    "reliance": "RELIANCE", "reliance industries": "RELIANCE", "tcs": "TCS", "tata consultancy services": "TCS", "infosys": "INFY", "infy": "INFY",
    "hdfc bank": "HDFCBANK", "hdfc": "HDFCBANK", "icici bank": "ICICIBANK", "icici": "ICICIBANK", "sbi": "SBIN", "state bank of india": "SBIN", "state bank": "SBIN",
    "itc": "ITC", "bharti airtel": "BHARTIARTL", "airtel": "BHARTIARTL", "larsen and toubro": "LT", "larsen & toubro": "LT", "l&t": "LT", "l and t": "LT", "lt": "LT",
    "wipro": "WIPRO", "axis bank": "AXISBANK", "kotak bank": "KOTAKBANK", "kotak mahindra bank": "KOTAKBANK", "maruti": "MARUTI", "maruti suzuki": "MARUTI",
    "bajaj finance": "BAJFINANCE", "bajaj finserv": "BAJAJFINSV", "tata steel": "TATASTEEL", "hindustan unilever": "HINDUNILVR", "hul": "HINDUNILVR",
    "sun pharma": "SUNPHARMA", "adani enterprises": "ADANIENT", "adani ports": "ADANIPORTS", "asian paints": "ASIANPAINT", "hcl tech": "HCLTECH", "hcl technologies": "HCLTECH",
    "tech mahindra": "TECHM", "ultratech cement": "ULTRACEMCO", "ultratech": "ULTRACEMCO", "titan": "TITAN", "nestle india": "NESTLEIND", "power grid": "POWERGRID",
    "ntpc": "NTPC", "ongc": "ONGC", "coal india": "COALINDIA", "jsw steel": "JSWSTEEL", "hindalco": "HINDALCO", "grasim": "GRASIM", "cipla": "CIPLA",
    "dr reddy": "DRREDDY", "dr reddys": "DRREDDY", "eicher motors": "EICHERMOT", "hero motocorp": "HEROMOTOCO", "britannia": "BRITANNIA", "bajaj auto": "BAJAJ-AUTO",
    "mahindra and mahindra": "M&M", "m&m": "M&M", "mahindra": "M&M", "indusind bank": "INDUSINDBK", "sbi life": "SBILIFE", "hdfc life": "HDFCLIFE",
    "apollo hospitals": "APOLLOHOSP", "tata consumer": "TATACONSUM", "trent": "TRENT", "bel": "BEL", "bharat electronics": "BEL", "shriram finance": "SHRIRAMFIN",
    "zomato": "ETERNAL", "eternal": "ETERNAL", "jio financial": "JIOFIN", "irctc": "IRCTC", "dmart": "DMART", "avenue supermarts": "DMART", "lic": "LICI",
    "tata power": "TATAPOWER", "vedanta": "VEDL", "yes bank": "YESBANK", "bank of baroda": "BANKBARODA", "pnb": "PNB", "punjab national bank": "PNB",
    "paytm": "PAYTM", "nykaa": "NYKAA", "hal": "HAL", "hindustan aeronautics": "HAL", "dlf": "DLF", "pidilite": "PIDILITIND", "havells": "HAVELLS",
}
# Names that mean more than one listed company: SERA asks which one.
AMBIGUOUS = {
    "tata": ["TCS", "TATASTEEL", "TATAPOWER", "TATACONSUM", "TITAN"], "tata motors": ["TMPV", "TMCV", "TATAMOTORS"], "adani": ["ADANIENT", "ADANIPORTS", "ADANIPOWER", "ADANIGREEN"],
    "bajaj": ["BAJFINANCE", "BAJAJFINSV", "BAJAJ-AUTO"], "hdfc": None, "mahindra": None, "reliance": None,
}


class Unclear(Exception):
    """The name fits more than one instrument. .choices holds them."""
    def __init__(self, name, choices):
        super().__init__(name)
        self.name, self.choices = name, choices


def _clean(text):
    t = text.lower().strip(" .?!")
    t = re.sub(r"\b(?:the|share|shares|stock|stocks|of|for|price|company|ltd|limited|index|scrip)\b", " ", t)
    t = t.replace("/", " ").replace("-", " ").replace("&", " and ")
    return re.sub(r"\s+", " ", t).strip()


def forex_pair(text):
    t = " " + _clean(text) + " "
    for word, code in sorted(CURRENCY_WORDS.items(), key=lambda x: -len(x[0])):
        t = t.replace(f" {word} ", f" {code} ")
    t = re.sub(r"\b(usd|inr|eur|gbp|jpy|aud|chf|cad)(usd|inr|eur|gbp|jpy|aud|chf|cad)\b", r"\1 \2", t)
    t = re.sub(r"\b(?:to|vs|versus|against|and|in)\b", " ", t)
    codes = re.findall(r"\b(usd|inr|eur|gbp|jpy|aud|chf|cad)\b", t)
    if len(codes) == 1 and codes[0] != "inr":
        codes = [codes[0], "inr"] if codes[0] != "usd" or "inr" in t else [codes[0], "inr"]
    if len(codes) >= 2:
        pair = f"{codes[0]} {codes[1]}"
        if pair in FOREX:
            return pair
        if f"{codes[1]} {codes[0]}" in FOREX:
            return f"{codes[1]} {codes[0]}"
    return None


def resolve(text, search=None):
    """Instrument for a spoken name. search(name) -> [(symbol, long name, exchange)] looks up unknown names."""
    t = _clean(text)
    if not t:
        raise Unclear(text, [])
    pair = forex_pair(text)
    if pair:
        return Instrument(FOREX[pair], pair.upper().replace(" ", "/"), "FOREX", "forex", notes=[FOREX_NOTE])
    if t in INDICES:
        symbol, name, key = INDICES[t]
        return Instrument(symbol, name, "NSE" if symbol != "^BSESN" else "BSE", "index", key)
    bse = bool(re.search(r"\b(?:bse|bombay)\b", t))
    t = re.sub(r"\b(?:on |in )?(?:nse|bse|bombay)\b", "", t).strip()
    if t in AMBIGUOUS and AMBIGUOUS[t]:
        raise Unclear(text, AMBIGUOUS[t])
    symbol = STOCKS.get(t) or STOCKS.get(t.replace(" ", ""))
    if not symbol and re.fullmatch(r"[a-z0-9&]{2,15}", t.replace(" ", "")) and t.upper().replace(" ", "") in set(STOCKS.values()):
        symbol = t.upper().replace(" ", "")
    if symbol:
        return Instrument(f"{symbol}.BO" if bse else f"{symbol}.NS", symbol, "BSE" if bse else "NSE", "stock")
    if search:
        found = [f for f in search(t) if f[2] in ("NSE", "BSE")]
        names = {}
        for symbol, name, exchange in found:
            names.setdefault(symbol.split(".")[0], (symbol, name, exchange))
        if len(names) == 1 or found and _clean(found[0][1]).startswith(t) and len(names) <= 3 and all(n[0].split(".")[0] == found[0][0].split(".")[0] for n in names.values()):
            symbol, name, exchange = found[0]
            return Instrument(symbol, name, exchange, "stock")
        if len(names) > 1:
            raise Unclear(text, [f"{n[1]} ({k})" for k, n in list(names.items())[:4]])
    if re.fullmatch(r"[a-z0-9&]{2,15}", t.replace(" ", "")) and len(t.split()) <= 2:
        symbol = t.upper().replace(" ", "")      # a symbol that the provider will check
        return Instrument(f"{symbol}.BO" if bse else f"{symbol}.NS", symbol, "BSE" if bse else "NSE", "stock", notes=["Symbol taken as spoken; the data provider checks it."])
    raise Unclear(text, [])
