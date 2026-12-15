"""Build the public-API company record (identifiers, country, standard) for an entity."""

from .helpers import ISO2, ISO3, LANG, STD, iso, slug
from .library import _need, _result


# ----------------------------------------------------------------------------- 1. company record
def company_record(company_id):
    """Public-API company record built from a company's documents."""
    docs = _need(company_id)
    metas = [(_result(d).get("meta") or {}) for d in docs]
    ent = docs[0]["entity"]
    years = sorted({d["fiscal_year"] for d in docs if d["fiscal_year"]})
    cur = next((m["currencies"]["reporting"] for m in metas if (m.get("currencies") or {}).get("reporting")), None)
    country = next((m["country"].get("name") if isinstance(m.get("country"), dict) else m.get("country") for m in metas if m.get("country")), None)
    iso2 = ISO2.get((country or "").lower())
    lang = next(((m.get("language") or {}).get("primary") for m in metas if (m.get("language") or {}).get("primary")), None)
    idents = next((m.get("identifiers") for m in metas if m.get("identifiers")), None) or {}
    quarterly = any((d["report_type"] or "") in ("interim", "quarterly") for d in docs)
    per_end = next((d["period_end"] for d in docs if d["period_end"]), None)
    return {
        "cik": idents.get("cik"), "company_id": slug(ent), "company_name": ent, "type": None, "use": True, "yearsImport": len(years) or None,
        "company_name_long": next((m.get("entity", {}).get("name") for m in metas if isinstance(m.get("entity"), dict) and m["entity"].get("name")), ent),
        "source_document_quantitative": "annual_reports", "quarter_source_document_quantitative": "quarterly_reports" if quarterly else None,
        "group_id": None, "current_year": years[-1] if years else None, "from_year": years[0] if years else None, "is_quarter": quarterly,
        "financial_start_quarter": int(f"{years[0]}12") if years else None, "from_quarter": None, "current_quarter": None, "is_mid_year": False,
        "announcements": False, "news_articles": False, "research_notes": False, "social_media": False, "twitter_handle": None, "include_header": True,
        "revenue": None, "country": country, "industry_id": None, "industry_name": None, "currency": cur, "pat": None, "shareholder_equity": None,
        "published_data_2020_notes": None, "rct_id": None, "source_language": LANG.get(lang, lang), "confidentiality": "public",
        "counterparty_release_date_year": None, "counterparty_release_date_quarter": None, "stella_status_year": None, "stella_status_quarter": None,
        "stella_availability_date_year": None, "stella_availability_date_quarter": None, "sg_cre_review_date_year": None, "sg_cre_review_date_quarter": None,
        "iso3_code": ISO3.get(iso2), "annualReviewDate": None, "reviewFrequency": "Quarter" if quarterly else "Year",
        "latestFinancialsAvailableQuarter": None, "latestFinancialsAvailableYear": iso(per_end), "isFinancialReportsEligible": False,
        "isAVailableInMyCredit": False, "accountingStandards": STD.get(iso2), "bdrCode": None, "clientLevel": None, "leiCode": idents.get("lei"),
        "entityLevel": "Group", "gxReviewFrequency": "Quarter" if quarterly else "Year", "sourceAnomaliesCheck": "", "address": "",
        "accountingType": "Consolidated", "vendor": "", "isSPV": False, "isLbo": False, "snl_id": "", "ciq_id": "", "identifiers": "None",
        "isConfidential": False, "datasetSetId": "", "spreadingSetId": STD.get(iso2, "").replace("US-", "") or "",
    }
