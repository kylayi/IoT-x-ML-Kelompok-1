"""Export bounded history to a new CSV, without changing Firebase or labels."""
import argparse
import csv
from datetime import datetime, timezone
from app.api_backend import config, firebase_client


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit', type=int, default=1000)
    args = parser.parse_args()
    if not 1 <= args.limit <= 20000:
        parser.error('limit 1–20000')
    rows = firebase_client.read('history', args.limit) or {}
    if not rows:
        print('History masih kosong'); return
    records = [dict(value, recordId=key) for key,value in rows.items()]
    records.sort(key=lambda x:x.get('timestamp',0))
    fields = ['recordId','timestamp','sessionId','inletLpm','outletLpm','upstreamCm','downstreamCm','sensorValid','pumpOn','hardwareMode','hardwareCondition']
    fields += sorted(set().union(*(r.keys() for r in records))-set(fields))
    out = config.ROOT / 'data/raw' / ('firebase-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.csv')
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('x', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader(); writer.writerows(records)
    print(f'{len(records)} catatan disimpan di {out}')


if __name__ == '__main__':
    main()
