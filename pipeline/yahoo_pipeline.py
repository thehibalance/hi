#!/usr/bin/env python3
"""
Yahoo Finance Pipeline
Source: yfinance Python library (free, no API key needed)
URL: https://finance.yahoo.com

Pulls: employee count, revenue, market cap, sector, industry
Maps to: H (headcount, revenue/employee), M (market data)

Install: pip install yfinance --break-system-packages
"""

import json, time, sys
from pathlib import Path

try:
    import yfinance as yf
except ImportError:
    print("Install yfinance: pip install yfinance --break-system-packages")
    sys.exit(1)


def load_tickers():
    """Load tickers from existing scored data and S&P 500 list."""
    tickers = set()
    
    # From existing scores
    scores_path = Path("data/scores/all_scores.json")
    if scores_path.exists():
        for c in json.load(open(scores_path)):
            t = c.get("ticker", "")
            if t and len(t) <= 5:
                tickers.add(t.upper())
    
    # From S&P 500 domains file
    try:
        from sp500_companies import SP500
        for t in SP500:
            if isinstance(t, tuple):
                t = t[0]
            if t and isinstance(t, str) and len(t) <= 5:
                tickers.add(t.upper())
    except ImportError:
        pass
    
    return sorted(tickers)


# USD 2026-12-14: totalRevenue is in financialCurrency, not USD (as data_collector.py found on 2026-11-27).
_FX = {}
_SUBUNIT = {"GBp": ("GBP", 100.0), "GBX": ("GBP", 100.0), "ZAc": ("ZAR", 100.0), "ZAC": ("ZAR", 100.0),
            "ILA": ("ILS", 100.0)}


def _usd_per_unit(ccy):
    """USD per one unit of ccy from yfinance's {CCY}USD=X quote, cached per run. None if no sane rate."""
    if ccy in _FX:
        return _FX[ccy]
    rate = None
    for _try in range(2):
        try:
            q = yf.Ticker(f"{ccy}USD=X")
            p = None
            try:
                p = q.fast_info["last_price"]
            except Exception:
                p = None
            if not p:
                h = q.history(period="5d")
                if len(h):
                    p = float(h["Close"].dropna().iloc[-1])
            if p and 0 < float(p) < 5:
                rate = float(p)
                break
        except Exception:
            pass
        time.sleep(1)
    _FX[ccy] = rate
    print(f"    fx {ccy}USD=X = {rate}" if rate else f"    ✗ fx {ccy}USD=X: no rate, {ccy} revenue left out tonight")
    return rate


def _revenue_fx(raw):
    """(ISO currency, USD per unit of the reported figure) for a financialCurrency value; rate None if unknown."""
    c = str(raw or "USD").strip() or "USD"
    div = 1.0
    if c in _SUBUNIT:
        c, div = _SUBUNIT[c]
    c = c.upper()
    if c == "USD":
        return "USD", 1.0
    r = _usd_per_unit(c)
    return c, (r / div if r else None)


def fetch_company(ticker):
    """Fetch company data from Yahoo Finance."""
    try:
        stock = yf.Ticker(ticker)
        info = stock.info
        
        if not info or info.get("quoteType") == "NONE":
            return None
        
        employees = info.get("fullTimeEmployees")
        revenue = info.get("totalRevenue")
        market_cap = info.get("marketCap")
        name = info.get("shortName") or info.get("longName") or ticker
        sector = info.get("sector", "")
        industry = info.get("industry", "")
        
        # USD 2026-12-14: convert revenue to dollars before dividing by headcount. Without a rate there is no
        # revenue tonight, so keep-last-good keeps last night's record for this ticker.
        revenue_local = revenue
        revenue_currency, fx_to_usd = _revenue_fx(info.get("financialCurrency"))
        revenue = round(revenue_local * fx_to_usd) if (revenue_local and fx_to_usd) else None

        # Calculate revenue per employee
        rpe = None
        if employees and revenue and employees > 0:
            rpe = round(revenue / employees)
        
        return {
            "company": name,
            "ticker": ticker,
            "h_signals": {
                "headcount": employees,
                "revenue_per_employee": rpe,
            },
            "m_signals": {
                "market_cap": market_cap,
            },
            "meta": {
                "sector": sector,
                "industry": industry,
                "revenue": revenue,
                "revenue_local": revenue_local,
                "revenue_currency": revenue_currency,
                "fx_to_usd": fx_to_usd,
                "quote_currency": info.get("currency"),
            },
            "source": "Yahoo Finance",
        }
    except Exception as e:
        print(f"    ✗ {ticker}: {e}")
        return None


def run_pipeline(limit=None):
    output_dir = Path("data/yahoo")
    output_dir.mkdir(parents=True, exist_ok=True)
    
    tickers = load_tickers()
    if limit:
        tickers = tickers[:limit]
    
    print(f"\n{'='*60}")
    print(f"  Yahoo Finance Pipeline")
    print(f"{'='*60}")
    print(f"  Tickers to fetch: {len(tickers)}")
    print(f"  Rate limit: 0.5s between requests")
    print(f"{'='*60}\n")
    
    records = []
    errors = 0
    
    for i, ticker in enumerate(tickers):
        result = fetch_company(ticker)
        if result:
            records.append(result)
            emp = result["h_signals"]["headcount"]
            rpe = result["h_signals"]["revenue_per_employee"]
            emp_str = f"{emp:,}" if emp else "—"
            rpe_str = f"${rpe:,}" if rpe else "—"
            print(f"  [{i+1}/{len(tickers)}] {ticker:6s} {result['company'][:30]:30s} Emp: {emp_str:>10s}  RPE: {rpe_str:>12s}")
        else:
            errors += 1
            print(f"  [{i+1}/{len(tickers)}] {ticker:6s} — skipped")
        
        # Rate limit
        if i < len(tickers) - 1:
            time.sleep(0.5)
    
    # keep-last-good 2026-12-14 (DECISION-h1-requires-yahoo-confirmation-and-yahoo-keeps-its-last-dated-record.md):
    # a ticker whose fetch failed tonight, or came back without headcount or revenue per employee, keeps last
    # night's record if that one had both. On 2026-12-11 only 421 of 1,070 records had them.
    from datetime import datetime as _dt
    _now = _dt.now().isoformat(timespec="seconds")
    for _r in records:
        if isinstance(_r, dict):
            _r.setdefault("fetched", _now)
    _ok = lambda _r: isinstance(_r, dict) and bool((_r.get("h_signals") or {}).get("headcount")) \
        and bool((_r.get("h_signals") or {}).get("revenue_per_employee"))
    try:
        _prev = {str(_r.get("ticker")).upper(): _r for _r in json.load(open(output_dir / "all_companies.json"))
                 if isinstance(_r, dict) and _r.get("ticker")}
    except (OSError, ValueError, TypeError, AttributeError):
        _prev = {}
    _want = {str(_t).upper() for _t in tickers}
    _at = {str(_r.get("ticker")).upper(): _i for _i, _r in enumerate(records) if isinstance(_r, dict) and _r.get("ticker")}
    _kept = 0
    for _t, _old in _prev.items():
        if _t not in _want or not _ok(_old):
            continue
        if _t in _at and _ok(records[_at[_t]]):
            continue
        _k = dict(_old, refresh_failed=_now)
        _k.setdefault("fetched", "before 2026-12-14")
        if _t in _at:
            records[_at[_t]] = _k
        else:
            records.append(_k)
        _kept += 1
    print(f"  keep-last-good: {_kept} tickers kept last night's record because tonight's fetch failed or came back empty")

    # Save
    output_file = output_dir / "all_companies.json"
    with open(output_file, "w") as f:
        json.dump(records, f, indent=2)
    
    # Stats
    has_emp = sum(1 for r in records if r["h_signals"]["headcount"])
    has_rpe = sum(1 for r in records if r["h_signals"]["revenue_per_employee"])
    has_mcap = sum(1 for r in records if r["m_signals"]["market_cap"])
    
    print(f"\n{'='*60}")
    print(f"  COMPLETE")
    print(f"  Companies fetched: {len(records)}")
    print(f"  Errors/skipped:    {errors}")
    print(f"  With headcount:    {has_emp}")
    print(f"  With rev/employee: {has_rpe}")
    print(f"  With market cap:   {has_mcap}")
    print(f"  Output: {output_file}")
    print(f"  Maps to: H (headcount, revenue/employee), M (market data)")
    print(f"{'='*60}\n")
    
    return records


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Yahoo Finance Pipeline")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of tickers")
    args = parser.parse_args()
    run_pipeline(limit=args.limit)
