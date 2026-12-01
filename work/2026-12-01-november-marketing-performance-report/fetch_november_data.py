import os
import sys
import json
from datetime import datetime
import truststore
truststore.inject_into_ssl()

import certifi
sys.stdout.reconfigure(encoding='utf-8')
os.environ['SSL_CERT_FILE'] = certifi.where()
os.environ['REQUESTS_CA_BUNDLE'] = certifi.where()

from google.oauth2 import service_account
from googleapiclient.discovery import build
import httplib2
import google_auth_httplib2
import ssl

BASE_DIR = r"d:\@Codex\594katchang-source.github.io-main"
CREDENTIALS_FILE = os.path.join(BASE_DIR, "gsc-credentials.json")
SCOPES = ['https://www.googleapis.com/auth/webmasters.readonly']
SITE_URL = "https://594katchang-source.github.io/"

def get_service():
    creds = service_account.Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
    ctx = ssl.create_default_context()
    http = httplib2.Http()
    http.ssl_context = ctx
    authed_http = google_auth_httplib2.AuthorizedHttp(creds, http=http)
    return build('searchconsole', 'v1', http=authed_http)

def query_gsc(service, body):
    return service.searchanalytics().query(siteUrl=SITE_URL, body=body).execute().get('rows', [])

def main():
    service = get_service()
    
    # 1. Probe available dates
    probe = query_gsc(service, {
        'startDate': '2026-05-01',
        'endDate': '2026-12-01',
        'dimensions': ['date'],
        'rowLimit': 500
    })
    if not probe:
        print("[ERROR] No date rows returned!")
        return

    first_date = probe[0]['keys'][0]
    latest_date = probe[-1]['keys'][0]
    print(f"Total date points: {len(probe)} ({first_date} ~ {latest_date})")

    # 2. Monthly totals
    sep_total = (query_gsc(service, {'startDate': '2026-09-01', 'endDate': '2026-09-30'}) or [{}])[0]
    oct_total = (query_gsc(service, {'startDate': '2026-10-01', 'endDate': '2026-10-31'}) or [{}])[0]
    
    nov_end = min('2026-11-30', latest_date)
    nov_total = (query_gsc(service, {'startDate': '2026-11-01', 'endDate': nov_end}) or [{}])[0]
    all_time_total = (query_gsc(service, {'startDate': first_date, 'endDate': latest_date}) or [{}])[0]

    # Split Nov before/after Nov 12 deployment
    nov_pre = (query_gsc(service, {'startDate': '2026-11-01', 'endDate': '2026-11-12'}) or [{}])[0]
    nov_post = {}
    if nov_end >= '2026-11-13':
        nov_post = (query_gsc(service, {'startDate': '2026-11-13', 'endDate': nov_end}) or [{}])[0]

    # 3. November breakdowns
    nov_daily = query_gsc(service, {'startDate': '2026-11-01', 'endDate': nov_end, 'dimensions': ['date'], 'rowLimit': 100})
    nov_pages = query_gsc(service, {'startDate': '2026-11-01', 'endDate': nov_end, 'dimensions': ['page'], 'rowLimit': 200})
    nov_queries = query_gsc(service, {'startDate': '2026-11-01', 'endDate': nov_end, 'dimensions': ['query'], 'rowLimit': 200})
    nov_page_query = query_gsc(service, {'startDate': '2026-11-01', 'endDate': nov_end, 'dimensions': ['page', 'query'], 'rowLimit': 200})
    nov_devices = query_gsc(service, {'startDate': '2026-11-01', 'endDate': nov_end, 'dimensions': ['device']})
    nov_countries = query_gsc(service, {'startDate': '2026-11-01', 'endDate': nov_end, 'dimensions': ['country'], 'rowLimit': 50})
    nov_date_page = query_gsc(service, {'startDate': '2026-11-01', 'endDate': nov_end, 'dimensions': ['date', 'page'], 'rowLimit': 500})

    # All-time queries & pages
    all_pages = query_gsc(service, {'startDate': first_date, 'endDate': latest_date, 'dimensions': ['page'], 'rowLimit': 200})
    all_queries = query_gsc(service, {'startDate': first_date, 'endDate': latest_date, 'dimensions': ['query'], 'rowLimit': 200})

    def fmt(r):
        return f"Clicks={r.get('clicks',0)}, Imp={r.get('impressions',0)}, CTR={r.get('ctr',0)*100:.2f}%, Pos={r.get('position',0):.2f}"

    print(f"\n=== Monthly Totals ===")
    print(f"Sep 2026: {fmt(sep_total)}")
    print(f"Oct 2026: {fmt(oct_total)}")
    print(f"Nov 2026 (11/01~{nov_end}): {fmt(nov_total)}")
    print(f"  - Pre-deploy (11/01~11/12): {fmt(nov_pre)}")
    print(f"  - Post-deploy (11/13~{nov_end}): {fmt(nov_post)}")
    print(f"All-time ({first_date}~{latest_date}): {fmt(all_time_total)}")

    print(f"\n=== November Pages ({len(nov_pages)}) ===")
    for p in nov_pages:
        print(f"  {p['keys'][0]} | {fmt(p)}")

    print(f"\n=== November Queries ({len(nov_queries)}) ===")
    for q in nov_queries:
        print(f"  {q['keys'][0]} | {fmt(q)}")

    print(f"\n=== November Devices ===")
    for d in nov_devices:
        print(f"  {d['keys'][0]} | {fmt(d)}")

    print(f"\n=== November Countries ===")
    for c in nov_countries:
        print(f"  {c['keys'][0]} | {fmt(c)}")

    raw_data = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'first_date': first_date,
        'latest_date': latest_date,
        'nov_end': nov_end,
        'sep_total': sep_total,
        'oct_total': oct_total,
        'nov_total': nov_total,
        'nov_pre': nov_pre,
        'nov_post': nov_post,
        'all_time_total': all_time_total,
        'nov_daily': nov_daily,
        'nov_pages': nov_pages,
        'nov_queries': nov_queries,
        'nov_page_query': nov_page_query,
        'nov_devices': nov_devices,
        'nov_countries': nov_countries,
        'nov_date_page': nov_date_page,
        'all_pages': all_pages,
        'all_queries': all_queries
    }

    out_path = os.path.join(BASE_DIR, "work", "2026-12-01-november-marketing-performance-report", "output", "november_2026_gsc_raw_data.json")
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(raw_data, f, ensure_ascii=False, indent=2)
    print(f"\n[OK] Saved raw data to {out_path}")

if __name__ == '__main__':
    main()
