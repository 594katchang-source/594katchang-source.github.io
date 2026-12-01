import json
import sys
sys.stdout.reconfigure(encoding='utf-8')

d = json.load(open(r'work\2026-12-01-november-marketing-performance-report\output\november_2026_gsc_raw_data.json', encoding='utf-8'))

print("=== Daily (impressions > 0) ===")
for r in d['nov_daily']:
    if r['impressions'] > 0:
        print(f"{r['keys'][0]} | c={r['clicks']} i={r['impressions']} ctr={r['ctr']*100:.1f}% pos={r['position']:.2f}")

print("\n=== Date + Page ===")
for r in sorted(d['nov_date_page'], key=lambda x: x['keys'][0]):
    page = r['keys'][1].replace('https://594katchang-source.github.io', '') or '/'
    print(f"{r['keys'][0]} | {page} | c={r['clicks']} i={r['impressions']} pos={r['position']:.2f}")
