"""
core/market_intel.py — Isolated Yahoo Finance Links & Optional Headline Retrieval

Strictly separated from the 2026-12-04 point-in-time valuation and portfolio engines.
Never modifies historical price caches, SEC snapshots, or Locked Changed-Input evidence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

from core.universe import UNIVERSE


def build_external_research_links(ticker: str) -> Dict[str, str]:
    """Return canonical Yahoo Finance quote, Yahoo Finance news, and SEC EDGAR links for any supported ticker."""
    tk = (ticker or "").strip().upper()
    if not tk or tk == "CASH" or tk not in UNIVERSE:
        return {}
    meta = UNIVERSE[tk]
    links = {
        "yahoo_quote": f"https://finance.yahoo.com/quote/{tk}",
        "yahoo_news": f"https://finance.yahoo.com/quote/{tk}/news/",
    }
    if meta.cik:
        links["sec_edgar"] = f"https://www.sec.gov/edgar/browse/?CIK={meta.cik}"
    return links


def fetch_yfinance_headlines(ticker: str, max_items: int = 5) -> Dict[str, Any]:
    """
    Attempt bounded headline retrieval via installed `yfinance` without fragile scraping.
    Returns explicit status OK or UNAVAILABLE with retrieval timestamp and graceful fallback.
    """
    tk = (ticker or "").strip().upper()
    retrieved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    links = build_external_research_links(tk)
    if not links:
        return {
            "status": "UNAVAILABLE",
            "ticker": tk,
            "retrieved_at": retrieved_at,
            "headlines": [],
            "links": links,
            "message": f"External market intelligence not applicable for '{tk}'.",
        }

    try:
        import yfinance as yf

        t_obj = yf.Ticker(tk)
        raw_news = getattr(t_obj, "news", None)
        if not raw_news or not isinstance(raw_news, list):
            return {
                "status": "UNAVAILABLE",
                "ticker": tk,
                "retrieved_at": retrieved_at,
                "headlines": [],
                "links": links,
                "message": "No recent headlines returned by Yahoo Finance for this ticker; use the external links below.",
            }

        items: List[Dict[str, str]] = []
        for entry in raw_news[:max_items]:
            if not isinstance(entry, dict):
                continue
            # Support both yfinance >=0.2.5x nested `content` schema and flat legacy dict
            content = entry.get("content") if isinstance(entry.get("content"), dict) else entry
            title = str(content.get("title") or entry.get("title") or "").strip()
            if not title:
                continue
            prov = content.get("provider")
            if isinstance(prov, dict):
                publisher = str(prov.get("displayName") or "Yahoo Finance")
            else:
                publisher = str(entry.get("publisher") or content.get("publisher") or "Yahoo Finance")

            pub_ts = content.get("pubDate") or entry.get("providerPublishTime")
            if isinstance(pub_ts, (int, float)):
                pub_str = datetime.fromtimestamp(float(pub_ts), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            else:
                pub_str = str(pub_ts or "Timestamp unavailable")

            canon = content.get("canonicalUrl") or content.get("clickThroughUrl")
            if isinstance(canon, dict):
                article_url = str(canon.get("url") or links["yahoo_news"])
            else:
                article_url = str(entry.get("link") or links["yahoo_news"])

            items.append(
                {
                    "title": title,
                    "publisher": publisher,
                    "published_at": pub_str,
                    "url": article_url,
                }
            )

        if not items:
            return {
                "status": "UNAVAILABLE",
                "ticker": tk,
                "retrieved_at": retrieved_at,
                "headlines": [],
                "links": links,
                "message": "Headline feed empty; open Yahoo Finance directly via the links below.",
            }

        return {
            "status": "OK",
            "ticker": tk,
            "retrieved_at": retrieved_at,
            "headlines": items,
            "links": links,
            "message": f"Retrieved {len(items)} headline(s) via yfinance ({retrieved_at}). Strictly separate from 2026-12-04 PIT valuation model.",
        }
    except Exception as exc:
        return {
            "status": "UNAVAILABLE",
            "ticker": tk,
            "retrieved_at": retrieved_at,
            "headlines": [],
            "links": links,
            "message": f"Live headline retrieval unavailable ({type(exc).__name__}); open Yahoo Finance links directly.",
        }
