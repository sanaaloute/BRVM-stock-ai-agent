"""Offline tests for BRVM / UEMOA market news parsing and CEMAC/nav-link filtering."""
from __future__ import annotations

from app.scrapers import sikafinance_actualites as mod


_HTML_WITH_NAV_AND_ARTICLES = """
<html><body>
<ul class="menu">
  <li><a href="/marches/actualites_bourse_brvm">Actualités du marché</a></li>
  <li><a href="/marches/communiques_brvm">Communiqués des sociétés</a></li>
  <li><a href="/marches/convertisseur_devises">Convertisseur de devises</a></li>
  <li><a href="/marches/indices_afrique">Indices africains</a></li>
  <li><a href="/marches/cotation_SNTS.sn">SONATEL cotation</a></li>
  <li><a href="/marches/historiques/BRVM-SP">BRVM SERVICES PUBLICS</a></li>
</ul>
<p>Retrouvez toute l'actualité économique de la sous-région par les analystes de Sika Finance.
  A voir aussi des éditions spéciales pour
  <a href="/marches/actualites_economiques_cemac">l'info économique dans la zone CEMAC</a>
  ainsi que <a href="/marches/actualites_economiques_senegal">l'actualité éco du Sénégal</a>.
</p>
<div><a href="/marches/brvm-orange-ci-dynamise-les-indices_66593">BRVM : Orange CI dynamise les indices avec 67 milliards</a> 28/12/2026 La BRVM a ouvert la semaine dans le vert.</div>
<div><a href="/marches/cameroun-cemac-croissance-annuelle_66601">Cameroun CEMAC : la croissance accélère en 2026</a> 28/12/2026 Communiqué économique.</div>
<div><a href="/marches/uemoa-inclusion-financiere-mobile-money_66611">De 37 à 74% d'inclusion financière dans l'UEMOA</a> 28/12/2026 Le mobile money progresse fortement.</div>
</body></html>
"""

_MD_LISTING = (
    "Retrouvez toute l'actualité économique de la sous-région par les analystes de Sika Finance. "
    "A voir aussi [l'info économique dans la zone CEMAC](https://www.sikafinance.com/marches/actualites_economiques_cemac).\n\n"
    "- ![](/i/info/s/a.jpg) [De 37 à 74% d'inclusion financière : le mobile money en UEMOA](https://www.sikafinance.com/marches/de-37-a-74-d-inclusion-financiere_66611) En une décennie, le mobile money a doublé l'inclusion financière dans l'UEMOA...\n"
    "- ![](/i/info/s/b.jpg) [BRVM : Orange CI dynamise les indices avec 67 milliards FCFA](https://www.sikafinance.com/marches/brvm-orange-ci-dynamise-les-indices_66593) La BRVM a ouvert la semaine dans le vert ce lundi 28 décembre...\n"
    "- [Gabon : la dette publique en hausse](https://www.sikafinance.com/marches/gabon-la-dette-publique-en-hausse_66590) Le Gabon publie un rapport...\n"
)


def test_html_parser_rejects_nav_and_cemac():
    items = mod.parse_actualites_html(_HTML_WITH_NAV_AND_ARTICLES)
    titles = [i["title"] for i in items]
    assert len(items) == 2
    assert "BRVM : Orange CI dynamise les indices avec 67 milliards" in titles[0]
    assert items[0]["date"] == "28/12/2026"
    assert all("CEMAC" not in t and "Cameroun" not in t for t in titles)
    assert all("Convertisseur" not in t and "Communiqués" not in t for t in titles)
    assert all(i["url"].endswith(("_66593", "_66611")) for i in items)


def test_markdown_parser_extracts_clean_items():
    items = mod.parse_actualites_markdown(_MD_LISTING)
    assert len(items) == 2
    assert items[0]["title"].startswith("De 37 à 74%")
    assert "mobile money" in items[0]["snippet"]
    assert "![]" not in items[0]["snippet"] and "](" not in items[0]["snippet"]
    assert items[1]["date"] == ""
    assert all("gabon" not in i["url"].lower() for i in items)


def test_filter_rejects_boilerplate_snippet_and_premium():
    raw = [
        {"title": "l'info économique dans la zone CEMAC", "url": "https://www.sikafinance.com/marches/actualites_economiques_cemac", "snippet": "Retrouvez toute l'actualité économique de la sous-région"},
        {"title": "Article premium payant de la BRVM", "url": "https://www.sikafinance.com/premium/article-premium-brvm_66072", "snippet": "Paywall"},
        {"title": "BRVM : la cote progresse nettement ce mardi", "url": "https://sikafinance.com/marches/brvm-la-cote-progresse_66620", "snippet": "Retrouvez toute l'actualité économique de la sous-région par les analystes de Sika Finance. La séance du mardi progresse nettement à Abidjan. Les investisseurs saluent la hausse."},
    ]
    out = mod.filter_market_news_items(raw)
    assert mod.is_valid_market_article_url("https://sikafinance.com/marches/brvm-la-cote-progresse_66620?p=2") is False
    assert len(out) == 1
    assert out[0]["url"].endswith("_66620")
    assert "Retrouvez toute" not in out[0]["snippet"]
    assert out[0]["snippet"] == "La séance du mardi progresse nettement à Abidjan. Les investisseurs saluent la hausse."


def test_fetch_uses_tavily_listing_before_browser(monkeypatch):
    def fail_http(*a, **k):
        raise RuntimeError("403 Forbidden")

    monkeypatch.setattr(mod, "http_get", fail_http)
    monkeypatch.setattr(mod, "SLEEP", 0)
    monkeypatch.setattr(mod.config, "TAVILY_API_KEY", "fake-key")

    import tavily

    class _FakeTavily:
        def __init__(self, api_key=None):
            pass

        def extract(self, urls):
            return {"results": [{"url": urls[0], "raw_content": _MD_LISTING}]}

        def search(self, **kwargs):
            return {"results": []}

    monkeypatch.setattr(tavily, "TavilyClient", _FakeTavily)

    import app.utils.browser_fetch as bf

    def no_browser(*a, **k):
        raise AssertionError("browser render must not be needed when Tavily extract succeeds")

    monkeypatch.setattr(bf, "fetch_html_browser", no_browser)

    out = mod.fetch_sikafinance_actualites(limit=10)
    assert out["error"] is None
    assert len(out["items"]) == 2
    assert all(i["url"].endswith(("_66611", "_66593")) for i in out["items"])


def test_market_news_payload_does_not_cache_nav_short_circuit(monkeypatch):
    from app.api import mobile as mobile_mod
    from app.utils import news as news_util

    nav_items = [
        {"date": "", "title": "Actualités du marché", "url": "https://www.sikafinance.com/marches/actualites_bourse_brvm", "snippet": ""},
        {"date": "", "title": "Communiqués des sociétés", "url": "https://www.sikafinance.com/marches/communiques_brvm", "snippet": ""},
        {"date": "", "title": "Convertisseur de devises", "url": "https://www.sikafinance.com/marches/convertisseur_devises", "snippet": ""},
        {"date": "", "title": "Indices africains", "url": "https://www.sikafinance.com/marches/indices_afrique", "snippet": ""},
        {"date": "", "title": "l'info économique dans la zone CEMAC", "url": "https://www.sikafinance.com/marches/actualites_economiques_cemac", "snippet": "Retrouvez toute l'actualité économique de la sous-région par les analystes de Sika Finance."},
        {"date": "", "title": "l'actualité éco du Sénégal", "url": "https://www.sikafinance.com/marches/actualites_economiques_senegal", "snippet": "Retrouvez toute l'actualité économique de la sous-région"},
    ]
    calls = {"listing": 0, "search": 0}

    def fake_listing(limit=25):
        calls["listing"] += 1
        return {"source": "sikafinance_actualites", "items": nav_items}

    def fake_search(limit=20):
        calls["search"] += 1
        return {
            "source": "search",
            "items": [
                {"date": "Mon, 28 Dec 2026 13:00:00 GMT", "title": "BRVM : les indices régionaux progressent à Abidjan", "url": "https://www.sikafinance.com/marches/brvm-indices-regionaux_66630", "snippet": "Les indices de la BRVM terminent la séance en hausse à Abidjan."},
                {"date": "", "title": "Cameroun CEMAC : actualité économique du bassin", "url": "https://www.sikafinance.com/marches/cameroun-cemac-bassin_66631", "snippet": "Zone CEMAC"},
            ],
        }

    monkeypatch.setattr(news_util, "get_sikafinance_actualites_bourse", fake_listing)
    monkeypatch.setattr(mobile_mod, "_tavily_site_news", fake_search)
    monkeypatch.setattr(mobile_mod, "_news_cache", {"at": 0.0, "payload": None})

    p = mobile_mod._market_news_payload()
    assert len(p["items"]) == 1
    it = p["items"][0]
    assert it["title"].startswith("BRVM")
    assert it["date"] == "28/12/2026"
    assert "CEMAC" not in str(p)
    assert "convertisseur" not in str(p)

    p2 = mobile_mod._market_news_payload()
    assert p2 is p
    assert calls == {"listing": 1, "search": 1}
