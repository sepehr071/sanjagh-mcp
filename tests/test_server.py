import asyncio

import pytest

from sanjagh_mcp import server


def test_search_normalizes_persian_and_keeps_catalog_category(monkeypatch):
    async def fetch(path):
        assert path == "/catalog"
        return """
        <main><ul><li><a href='/subcats/تأسیسات'>تأسیسات</a><ul>
          <li><a href='/price/سرویس-کولر'>سرویس کولر</a></li>
          <li><a href='/price/سرویس-کولر'>سرویس کولر</a></li>
          <li><a href='/price/نصب-کولر'>نصب کولر</a></li>
        </ul></li></ul></main>
        <footer><a href='/price/دیگر'>سرویس دیگر</a></footer>
        """

    monkeypatch.setattr(server, "_fetch", fetch)
    result = asyncio.run(server.sj_search_services("كولر سرويس"))
    assert result["count"] == 1
    assert result["services"][0]["service_slug"] == "سرویس-کولر"
    assert result["services"][0]["category"] == "تأسیسات"


def test_prices_use_displayed_toman_and_deduplicate_tables(monkeypatch):
    table = """
        <table><tr><th>شرح خدمت</th><th>قیمت میانهٔ بازار (تومان)</th></tr>
          <tr><td>۶ ساعت نظافت</td><td><span>کل کار</span><div>۱٬۵۷۰٬۰۰۰ - ٢٬٠٧٠٬٠٠٠</div></td></tr>
          <tr><td>هزینه کارشناس</td><td><span>هر سرویس</span><div>۲۰۰٬۰۰۰</div></td></tr>
        </table>
        """

    async def fetch(path):
        assert path == "/price/نظافت"
        return f"""
        <script type='application/ld+json'>{{"@type":"Product","name":"نظافت"}}</script>
        <script type='application/ld+json'>{{"@type":"WebPage","dateModified":"2026-11-28T20:30:00.000Z"}}</script>
        <main>{table}{table}<a href='/order/مشهد/نظافت'>نظافت مشهد</a></main>
        """

    monkeypatch.setattr(server, "_fetch", fetch)
    result = asyncio.run(server.sj_get_service_prices("نظافت"))
    assert result["currency"] == "toman"
    assert result["market_scope"] == "unspecified"
    assert result["price_type"] == "market_median_estimate"
    assert result["source_updated_at"] == "2026-11-28T20:30:00.000Z"
    assert [city["city"] for city in result["city_listings"]] == ["مشهد"]
    assert result["prices"] == [
        {"description": "۶ ساعت نظافت", "billing_unit": "کل کار", "min_toman": 1570000, "max_toman": 2070000},
        {"description": "هزینه کارشناس", "billing_unit": "هر سرویس", "min_toman": 200000, "max_toman": 200000},
    ]


def test_specialist_cards_use_public_profiles_and_source_city(monkeypatch):
    async def fetch(path):
        assert path == "/order/خرم-آباد/نظافت"
        return """
        <script type='application/ld+json'>
        {"@graph":[{"@type":"Service","name":"نظافت","areaServed":{"@type":"City","name":"خرم آباد"}}]}
        </script>
        <main>
          <a href='/pros/نمونه#clickSource=auction'>
            <span class='line-clamp-1'>نمونه</span><span>۳۷<!-- --> نظر</span>
            <span class='font-bold'>۴.۲</span><div><img src='/location-icon.hash.svg'>مرکز شهر</div>
          </a>
          <a href='/pros/نمونه#clickSource=auction'></a>
          <a href='/pros/نظر#clickSource=orderFeedbacks'><span class='line-clamp-1'>نظر</span></a>
        </main>
        """

    monkeypatch.setattr(server, "_fetch", fetch)
    result = asyncio.run(server.sj_find_specialists("نظافت", "خرم آباد"))
    assert result["city"] == "خرم آباد"
    assert result["count"] == 1
    specialist = result["specialists"][0]
    assert specialist["rating"] == 4.2
    assert specialist["review_count"] == 37
    assert specialist["service_area"] == "مرکز شهر"
    assert "#" not in specialist["profile_url"]


@pytest.mark.parametrize("service_slug", ["..", "/order/تهران", "a%2Fb", "https://example.com"])
def test_price_route_rejects_non_slug_inputs(service_slug):
    with pytest.raises(ValueError, match="service_slug"):
        asyncio.run(server.sj_get_service_prices(service_slug))


def test_price_history_returns_latest_observations_in_solar_hijri_order(monkeypatch):
    async def fetch(path):
        assert path == "/price/نظافت"
        return """
        <script type='application/ld+json'>
        {"@type":"Dataset","name":"متوسط قیمت ۸ ساعت نظافت","variableMeasured":[
          {"@type":"Observation","observationDate":"1405/پاییز","variableMeasured":"قیمت","value":2367806},
          {"@type":"Observation","observationDate":"۱۴۰۵/بهار","variableMeasured":"قیمت","value":1914247},
          {"@type":"Observation","observationDate":"۱۴۰۵/زمستان","variableMeasured":"قیمت","value":false},
          {"@type":"Observation","observationDate":"۱۴۰۴/زمستان","variableMeasured":"قیمت","value":1632805}
        ]}
        </script>
        <meta name="last-modified" content="11/28/2026">
        """

    monkeypatch.setattr(server, "_fetch", fetch)
    result = asyncio.run(server.sj_get_price_history("نظافت", limit=2))
    assert result["status"] == "published"
    assert result["series_name"] == "متوسط قیمت ۸ ساعت نظافت"
    assert result["calendar"] == "solar_hijri"
    assert result["currency"] == "toman"
    assert result["source_updated_at"] == "2026-11-28"
    assert result["observations"] == [
        {"period": "1405/بهار", "price_toman": 1914247},
        {"period": "1405/پاییز", "price_toman": 2367806},
    ]


def test_service_price_without_chart_reports_no_public_history(monkeypatch):
    async def fetch(path):
        return "<main><h1>قیمت امروز نظافت</h1></main>"

    monkeypatch.setattr(server, "_fetch", fetch)
    result = asyncio.run(server.sj_get_price_history("نظافت"))
    assert result["status"] == "no_public_history"
    assert result["observations"] == []


def test_neighborhoods_searches_aliases_and_filters_listing_links(monkeypatch):
    async def fetch(path, *, params):
        assert path == "/reborn-api/exp/api/hoods/v1/getHoods"
        assert params == {"zoneSlug": "تهران", "serviceSlug": "نظافت"}
        return """
        {"hoods":[
          {"name":"تهرانسر","tags":["پاساژ آبی"],"action":{
            "_TAG":"OrderNListingPageUrl","url":"/order/n/تهران/نظافت/abc"
          }},
          {"name":"شادآباد","tags":["بازار آهن"],"action":{
            "_TAG":"NearMe","center":{"lat":35.0,"lng":51.0}
          }},
          {"name":"تهرانسر غربی","action":{
            "_TAG":"OrderNListingPageUrl","url":"https://other.example/order/n/تهران/نظافت/abc"
          }}
        ]}
        """

    monkeypatch.setattr(server, "_fetch", fetch)
    result = asyncio.run(server.sj_list_neighborhoods("نظافت", "تهران", query="پاساژ ابي"))
    assert result["available_count"] == 3
    assert result["count"] == 1
    assert result["neighborhoods"] == [{"name": "تهرانسر", "listing_url": server._url("/order/n/تهران/نظافت/abc")}]
    all_results = asyncio.run(server.sj_list_neighborhoods("نظافت", "تهران"))
    assert all_results["neighborhoods"][1:] == [
        {"name": "شادآباد", "listing_url": None},
        {"name": "تهرانسر غربی", "listing_url": None},
    ]


def test_empty_neighborhoods_are_reported_without_inferring_coverage(monkeypatch):
    async def fetch(path, *, params):
        return '{"hoods":[]}'

    monkeypatch.setattr(server, "_fetch", fetch)
    result = asyncio.run(server.sj_list_neighborhoods("نظافت", "مشهد"))
    assert result["available_count"] == result["count"] == 0
    assert result["neighborhoods"] == []
