"""Hardware -> telemetry contract; no ML labels inferred here."""
import math
import time


def number(value):
    return value if type(value) in (float, int) and math.isfinite(value) else None


def in_range(value, lower, upper):
    n = number(value)
    return n is not None and lower <= n <= upper


def normalize_hardware(raw, session_id, timestamp=None):
    if not isinstance(raw, dict):
        raise ValueError('JSON ESP32 harus berupa object')
    h, l = number(raw.get('level_hulu')), number(raw.get('level_hilir'))
    qi, qo = number(raw.get('q_in')), number(raw.get('q_out'))
    duty, gate = number(raw.get('pompa_pct')), number(raw.get('pintu_pct'))
    valid = (in_range(h, 0, 135) and in_range(l, 0, 135)
             and in_range(qi, 0, 30) and in_range(qo, 0, 30)
             and in_range(duty, 0, 100))
    data = dict(timestamp=int(time.time()*1000) if timestamp is None else timestamp,
                sessionId=session_id, inletLpm=qi, outletLpm=qo,
                upstreamCm=h/10 if h is not None else None,
                downstreamCm=l/10 if l is not None else None,
                rawLevelHuluMm=h, rawLevelHilirMm=l, pumpDutyPct=duty,
                gateOpenPct=gate, sensorValid=valid, floatImplemented=False,
                hardwareMode=str(raw.get('mode', 'UNKNOWN'))[:32],
                hardwareCondition=str(raw.get('kondisi', 'UNKNOWN'))[:32],
                uptimeSec=number(raw.get('uptime_s')), wifiRssi=number(raw.get('rssi')),
                literIn=number(raw.get('liter_in')), literOut=number(raw.get('liter_out')),
                source='esp32-via-gateway')
    # Unknown pump state is absent, never assumed OFF. Firebase drops null values.
    if in_range(duty, 0, 100):
        data['pumpOn'] = duty > 0
    return {k:v for k,v in data.items() if v is not None}


def telemetry_status(data, now=None, stale_ms=30000):
    if not isinstance(data, dict):
        return 'missing'
    ts = data.get('timestamp')
    now = int(time.time()*1000) if now is None else now
    if not in_range(ts, 1, now+60000):
        return 'invalid'
    if now-ts > stale_ms:
        return 'stale'
    if data.get('sensorValid') is not True or type(data.get('pumpOn')) is not bool:
        return 'invalid'
    if not all(in_range(data.get(k),0,m) for k,m in [('inletLpm',30),('outletLpm',30),('upstreamCm',13.5),('downstreamCm',13.5)]):
        return 'invalid'
    return 'valid'
