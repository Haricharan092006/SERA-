"""Company facts and news from the data provider, with source and date. Missing figures stay missing."""
FIELDS = [("sector", "Sector"), ("industry", "Industry"), ("marketCap", "Market capitalisation"), ("totalRevenue", "Revenue (last 12 months)"),
          ("netIncomeToCommon", "Net profit (last 12 months)"), ("trailingEps", "EPS (trailing)"), ("trailingPE", "P/E (trailing)"), ("priceToBook", "P/B"),
          ("returnOnEquity", "ROE"), ("totalDebt", "Total debt"), ("debtToEquity", "Debt to equity"), ("dividendYield", "Dividend yield"),
          ("dividendRate", "Dividend per share"), ("fiftyTwoWeekHigh", "52-week high"), ("fiftyTwoWeekLow", "52-week low")]


def _fmt(key, value):
    if value is None:
        return None
    if key in ("marketCap", "totalRevenue", "netIncomeToCommon", "totalDebt"):
        return f"₹{value / 1e7:,.0f} crore"
    if key == "returnOnEquity":
        return f"{value * 100:.1f}%"
    if key == "dividendYield":
        return f"{value:.2f}%" if value > 0.5 else f"{value * 100:.2f}%"
    if isinstance(value, float):
        return f"{value:,.2f}"
    return str(value)


def fundamentals(provider, instrument):
    if instrument.kind != "stock" or provider is None:
        return {"available": False, "reason": "Company figures exist only for stocks."}
    info = provider.info(instrument)
    if not info:
        return {"available": False, "reason": "The provider gave no company figures."}
    rows = [(label, _fmt(key, info.get(key))) for key, label in FIELDS]
    return {"available": True, "source": "Yahoo Finance company data (as reported by the provider; check the company's filings for official figures)",
            "summary": (info.get("longBusinessSummary") or "")[:700], "figures": [(l, v) for l, v in rows if v is not None],
            "missing": [l for l, v in rows if v is None] + ["ROCE (not provided by this source)", "Quarterly results and corporate announcements (see NSE/BSE announcements)"]}


def news(provider, instrument):
    if provider is None:
        return []
    return provider.news(instrument)


FOREX_EVENTS = ("Scheduled events that often move currencies: RBI monetary policy decisions, US Federal Reserve (FOMC) decisions, "
                "US jobs reports, inflation (CPI) releases and GDP releases. SERA has no economic calendar feed yet, so check the RBI and Fed websites for dates.")
