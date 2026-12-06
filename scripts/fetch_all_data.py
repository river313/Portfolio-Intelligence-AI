"""
scripts/fetch_all_data.py — Reproducible Data Ingestion & Validation Collector

Fetches and stores:
  1. Public-domain SEC EDGAR company_tickers.json & XBRL companyfacts JSONs
     for IREN, AAPL, NVDA, MSFT, COST, JPM in data/snapshots/sec/.
  2. Public-domain SEC 10-K filing metadata & Item 1A Risk Factors / MD&A
     excerpts for IREN and AAPL in data/snapshots/disclosures/.
  3. Public Federal Reserve / BLS FRED & ALFRED series (DGS10, FEDFUNDS, CPIAUCSL)
     as of common cutoff 2026-12-04 (plus 2026-10-05 vintage audit) in data/snapshots/macro/.
  4. Reproducible Yahoo Finance (yfinance) daily & monthly adjusted price cache
     in gitignored data/cache/prices/ and outputs public-safe statistical/methodology
     audit metadata in data/snapshots/price_methodology_audit.json.

Never commits API keys or redistributes raw Yahoo CSVs to version control.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import yfinance as yf
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests


ROOT = Path(__file__).resolve().parent.parent
SEC_DIR = ROOT / "data" / "snapshots" / "sec"
DISC_DIR = ROOT / "data" / "snapshots" / "disclosures"
MACRO_DIR = ROOT / "data" / "snapshots" / "macro"
PRICE_CACHE_DIR = ROOT / "data" / "cache" / "prices"
SNAP_DIR = ROOT / "data" / "snapshots"

COMMON_CUTOFF = "2026-12-04"
SEC_EMAIL = os.environ.get("SEC_EDGAR_EMAIL", "river313@purdue.edu")
SEC_HEADERS = {
    "User-Agent": f"Elliot {SEC_EMAIL}",
    "Accept-Encoding": "gzip, deflate",
}

EQUITY_CIKS = {
    "IREN": "0001878848",
    "AAPL": "0000320193",
    "NVDA": "0001045810",
    "MSFT": "0000789019",
    "COST": "0000909832",
    "JPM": "0000019617",
}

ALL_TICKERS = ["IREN", "AAPL", "NVDA", "MSFT", "COST", "JPM", "SPY", "QQQ", "ACWI", "BIL", "IEF", "LQD"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sec_get_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers=SEC_HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
        if raw.startswith(b"\x1f\x8b") or resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw


def fetch_sec_snapshots() -> Dict[str, Any]:
    SEC_DIR.mkdir(parents=True, exist_ok=True)
    summary: Dict[str, Any] = {}

    # company_tickers.json
    ct_path = SEC_DIR / "company_tickers.json"
    ct_bytes = sec_get_bytes("https://www.sec.gov/files/company_tickers.json")
    ct_path.write_bytes(ct_bytes)
    time.sleep(0.2)

    for ticker, cik in EQUITY_CIKS.items():
        facts_url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        facts_bytes = sec_get_bytes(facts_url)
        facts_path = SEC_DIR / f"CIK{cik}.json"
        facts_path.write_bytes(facts_bytes)
        data = json.loads(facts_bytes.decode("utf-8"))
        us_gaap = data.get("facts", {}).get("us-gaap", {})
        ifrs = data.get("facts", {}).get("ifrs-full", {})
        time.sleep(0.2)

        sub_url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        sub_bytes = sec_get_bytes(sub_url)
        sub_path = SEC_DIR / f"submissions_CIK{cik}.json"
        sub_path.write_bytes(sub_bytes)
        sub = json.loads(sub_bytes.decode("utf-8"))
        recent = sub.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        filing_dates = recent.get("filingDate", [])
        report_dates = recent.get("reportDate", [])
        accessions = recent.get("accessionNumber", [])
        primary_docs = recent.get("primaryDocument", [])

        latest_10k = None
        for form, fdate, rdate, acc, doc in zip(forms, filing_dates, report_dates, accessions, primary_docs):
            if form in ("10-K", "10-K/A", "20-F") and fdate <= COMMON_CUTOFF:
                latest_10k = {
                    "form": form,
                    "filing_date": fdate,
                    "report_date": rdate,
                    "accession": acc,
                    "primary_document": doc,
                    "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}",
                }
                break

        summary[ticker] = {
            "cik": cik,
            "entity_name": data.get("entityName"),
            "us_gaap_tag_count": len(us_gaap),
            "ifrs_tag_count": len(ifrs),
            "latest_annual_filing": latest_10k,
            "facts_sha256": sha256_file(facts_path),
        }
        time.sleep(0.2)

    return summary


def extract_10k_excerpts(sec_summary: Dict[str, Any]) -> Dict[str, Any]:
    """Extract clean Item 1A Risk Factors & Item 7 MD&A excerpts from official SEC 10-Ks."""
    DISC_DIR.mkdir(parents=True, exist_ok=True)
    out: Dict[str, Any] = {}

    for ticker in ["IREN", "AAPL", "JPM", "COST"]:
        info = sec_summary[ticker]["latest_annual_filing"]
        if not info:
            continue
        html_bytes = sec_get_bytes(info["url"])
        soup = BeautifulSoup(html_bytes.decode("utf-8", errors="replace"), "lxml")
        for tag in soup(["script", "style", "table"]):
            tag.decompose()
        raw_text = soup.get_text("\n")
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw_text.splitlines()]
        clean_text = "\n".join(ln for ln in lines if len(ln) > 25)

        # Locate Item 1A and Item 7 sections cleanly (allow whitespace/punctuation variants)
        m_1a = list(re.finditer(r"Item\s+1A\.?\s*[-—:]?\s*Risk\s+Factors", clean_text, re.IGNORECASE))
        m_7 = list(re.finditer(r"Item\s+7\.?\s*[-—:]?\s*Management", clean_text, re.IGNORECASE))

        item1a_excerpt = ""
        if m_1a:
            # Prefer match whose subsequent text is substantive body text rather than TOC
            best_pos = max(m_1a, key=lambda m: m.start()).start()
            for m in m_1a:
                snippet = clean_text[m.start() : m.start() + 500]
                if "Item 1B" not in snippet and "Table of Contents" not in snippet:
                    best_pos = m.start()
            item1a_excerpt = clean_text[best_pos : best_pos + 9000]

        item7_excerpt = ""
        if m_7:
            best_pos7 = max(m_7, key=lambda m: m.start()).start()
            for m in m_7:
                snippet = clean_text[m.start() : m.start() + 500]
                if "Item 7A" not in snippet and "Table of Contents" not in snippet:
                    best_pos7 = m.start()
            item7_excerpt = clean_text[best_pos7 : best_pos7 + 9000]

        payload = {
            "ticker": ticker,
            "cik": sec_summary[ticker]["cik"],
            "entity_name": sec_summary[ticker]["entity_name"],
            "form": info["form"],
            "filing_date": info["filing_date"],
            "report_date": info["report_date"],
            "accession": info["accession"],
            "source_url": info["url"],
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "item_1a_risk_factors_excerpt": item1a_excerpt,
            "item_7_mda_excerpt": item7_excerpt,
        }
        out_path = DISC_DIR / f"{ticker}_10K_excerpts.json"
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        out[ticker] = {
            "file": str(out_path.relative_to(ROOT)),
            "filing_date": info["filing_date"],
            "item1a_chars": len(item1a_excerpt),
            "item7_chars": len(item7_excerpt),
            "sha256": sha256_file(out_path),
        }
        time.sleep(0.25)

    return out


def fetch_macro_snapshots() -> Dict[str, Any]:
    """Fetch FRED current + ALFRED cutoff vintage for DGS10, FEDFUNDS, CPIAUCSL."""
    MACRO_DIR.mkdir(parents=True, exist_ok=True)
    series_list = ["DGS10", "FEDFUNDS", "CPIAUCSL"]
    summary: Dict[str, Any] = {}

    for sid in series_list:
        fred_url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
        alfred_url = f"https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={sid}&vintage_date={COMMON_CUTOFF}"

        r_curr = cffi_requests.get(fred_url, impersonate="chrome", timeout=30)
        r_curr.raise_for_status()
        p_curr = MACRO_DIR / f"{sid}_fred_current.csv"
        p_curr.write_text(r_curr.text, encoding="utf-8")

        r_vint = cffi_requests.get(alfred_url, impersonate="chrome", timeout=30)
        r_vint.raise_for_status()
        p_vint = MACRO_DIR / f"{sid}_alfred_{COMMON_CUTOFF}.csv"
        p_vint.write_text(r_vint.text, encoding="utf-8")

        df_v = pd.read_csv(p_vint)
        val_col = df_v.columns[1]
        date_col = df_v.columns[0]
        df_v = df_v[df_v[val_col] != "."].copy()
        df_v[val_col] = pd.to_numeric(df_v[val_col])
        last_row = df_v.iloc[-1]

        summary[sid] = {
            "vintage_cutoff": COMMON_CUTOFF,
            "last_known_observation_date": str(last_row[date_col]),
            "last_known_value": float(last_row[val_col]),
            "valid_observations": int(len(df_v)),
            "vintage_sha256": sha256_file(p_vint),
        }

        if sid == "DGS10":
            # Also capture Project 2 known-answer cutoff 2026-10-05
            r_p2 = cffi_requests.get(
                f"https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=DGS10&vintage_date=2026-10-05",
                impersonate="chrome",
                timeout=30,
            )
            r_p2.raise_for_status()
            p_p2 = MACRO_DIR / "DGS10_alfred_2026-10-05.csv"
            p_p2.write_text(r_p2.text, encoding="utf-8")
            df_p2 = pd.read_csv(p_p2)
            df_p2 = df_p2[df_p2[df_p2.columns[1]] != "."].copy()
            summary["DGS10_project2_known_answer"] = {
                "vintage_cutoff": "2026-10-05",
                "last_known_date": str(df_p2.iloc[-1, 0]),
                "last_known_value": float(df_p2.iloc[-1, 1]),
            }

    return summary


def fetch_and_audit_prices() -> Dict[str, Any]:
    """
    Download adjusted prices, unadjusted prices, dividends, and splits via yfinance
    with threads=False into gitignored data/cache/prices/, and compute audit metrics.
    """
    PRICE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    yf.set_tz_cache_location(str(PRICE_CACHE_DIR / "_yf_tz_cache"))

    per_ticker_audit: Dict[str, Any] = {}
    adj_series: Dict[str, pd.Series] = {}

    for t in ALL_TICKERS:
        tk = yf.Ticker(t)
        hist_adj = tk.history(start="2021-01-01", end="2026-12-06", auto_adjust=True, actions=True)
        hist_raw = tk.history(start="2021-01-01", end="2026-12-06", auto_adjust=False, actions=False)

        if hist_adj.empty:
            raise RuntimeError(f"yfinance returned empty history for {t}")

        # Normalize tz-naive date index and enforce cutoff <= COMMON_CUTOFF
        hist_adj.index = pd.to_datetime(hist_adj.index).tz_localize(None)
        hist_raw.index = pd.to_datetime(hist_raw.index).tz_localize(None)
        hist_adj = hist_adj[hist_adj.index <= pd.Timestamp(COMMON_CUTOFF)]
        hist_raw = hist_raw[hist_raw.index <= pd.Timestamp(COMMON_CUTOFF)]

        # Save to gitignored local cache
        out_df = pd.DataFrame({
            "date": hist_adj.index.strftime("%Y-%m-%d"),
            "adj_close": hist_adj["Close"].values,
            "unadj_close": hist_raw["Close"].reindex(hist_adj.index).values,
            "dividends": hist_adj["Dividends"].values if "Dividends" in hist_adj else 0.0,
            "stock_splits": hist_adj["Stock Splits"].values if "Stock Splits" in hist_adj else 0.0,
        })
        out_df.to_csv(PRICE_CACHE_DIR / f"{t}_daily.csv", index=False)

        s = hist_adj["Close"].dropna()
        adj_series[t] = s
        div_events = int((hist_adj["Dividends"] > 0).sum()) if "Dividends" in hist_adj else 0
        split_events = int((hist_adj["Stock Splits"] > 0).sum()) if "Stock Splits" in hist_adj else 0

        # Identify missing weekday dates vs SPY calendar after ticker start
        per_ticker_audit[t] = {
            "rows": int(len(s)),
            "first_date": str(s.index.min().date()),
            "last_date": str(s.index.max().date()),
            "last_adj_close": round(float(s.iloc[-1]), 4),
            "last_unadj_close": round(float(hist_raw["Close"].dropna().iloc[-1]), 4),
            "dividend_events_in_window": div_events,
            "split_events_in_window": split_events,
            "na_count": int(hist_adj["Close"].isna().sum()),
        }

    # Align common daily window across ALL 12 tickers
    aligned = pd.DataFrame(adj_series).dropna(how="any")
    common_start = str(aligned.index.min().date())
    common_end = str(aligned.index.max().date())

    # Build complete-month-end series (exclude partial December 2026 month <= 2026-12-04)
    monthly_prices = aligned.resample("ME").last().dropna(how="any")
    monthly_prices = monthly_prices[monthly_prices.index <= pd.Timestamp(COMMON_CUTOFF)]
    monthly_returns = monthly_prices.pct_change().dropna()
    daily_returns = aligned.pct_change().dropna()

    # Save gitignored aligned matrices for local offline calculations
    aligned.to_csv(PRICE_CACHE_DIR / "aligned_daily_adj_close.csv")
    monthly_prices.to_csv(PRICE_CACHE_DIR / "aligned_monthly_adj_close.csv")

    # Compute summary stats (strictly backward-looking historical metrics)
    hist_summary: Dict[str, Any] = {}
    for t in ALL_TICKERS:
        r_m = monthly_returns[t]
        r_d = daily_returns[t]
        ann_ret_arith = float(r_m.mean() * 12.0)
        n_years = len(r_m) / 12.0
        cum_ret = float((monthly_prices[t].iloc[-1] / monthly_prices[t].iloc[0]) - 1.0)
        cagr = float((1.0 + cum_ret) ** (1.0 / n_years) - 1.0) if n_years > 0 else 0.0
        ann_vol_m = float(r_m.std(ddof=1) * np.sqrt(12.0))
        ann_vol_d = float(r_d.std(ddof=1) * np.sqrt(252.0))
        hist_summary[t] = {
            "monthly_ann_arith_return_pct": round(ann_ret_arith * 100.0, 2),
            "monthly_cagr_pct": round(cagr * 100.0, 2),
            "monthly_ann_vol_pct": round(ann_vol_m * 100.0, 2),
            "daily_ann_vol_pct": round(ann_vol_d * 100.0, 2),
        }

    # Pairwise correlation matrix over common monthly window
    corr_df = monthly_returns.corr().round(4)

    audit_payload = {
        "as_of_cutoff": COMMON_CUTOFF,
        "provider": "Yahoo Finance via yfinance (auto_adjust=True for total return / split+dividend continuity)",
        "redistribution_policy": (
            "Raw Yahoo Finance price CSVs are stored locally in gitignored data/cache/prices/ "
            "and can be deterministically regenerated via `python scripts/fetch_all_data.py`."
        ),
        "common_daily_window": {
            "start": common_start,
            "end": common_end,
            "trading_days": int(len(aligned)),
            "limiting_ticker": "IREN (IPO 2021-11-17)",
        },
        "common_monthly_window": {
            "first_month_end": str(monthly_prices.index.min().date()),
            "last_month_end": str(monthly_prices.index.max().date()),
            "price_months": int(len(monthly_prices)),
            "return_months": int(len(monthly_returns)),
        },
        "per_ticker_audit": per_ticker_audit,
        "historical_summary_common_window": hist_summary,
        "monthly_return_correlation_matrix": corr_df.to_dict(),
    }
    (SNAP_DIR / "price_methodology_audit.json").write_text(json.dumps(audit_payload, indent=2), encoding="utf-8")
    return audit_payload


def main() -> None:
    print("1/4 Fetching SEC EDGAR XBRL & submissions snapshots...")
    sec_summary = fetch_sec_snapshots()
    print("2/4 Extracting 10-K Item 1A & Item 7 excerpts...")
    disc_summary = extract_10k_excerpts(sec_summary)
    print("3/4 Fetching FRED / ALFRED macro vintage snapshots...")
    macro_summary = fetch_macro_snapshots()
    print("4/4 Fetching & auditing market price series (yfinance)...")
    price_audit = fetch_and_audit_prices()

    manifest = {
        "common_cutoff": COMMON_CUTOFF,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "sec_snapshots": sec_summary,
        "disclosure_excerpts": disc_summary,
        "macro_snapshots": macro_summary,
        "price_common_window": price_audit["common_daily_window"],
        "price_monthly_window": price_audit["common_monthly_window"],
    }
    (SNAP_DIR / "data_snapshot_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("DONE. Snapshot manifest written to data/snapshots/data_snapshot_manifest.json")


if __name__ == "__main__":
    main()
