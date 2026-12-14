"""Remote actuator control is deliberately disabled in foundation."""
def status():
    return {'enabled': False, 'reason': 'Kontrol lokal saja sampai pengaman dan protokol command/ack diuji'}
