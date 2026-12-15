def run(event):
    # One decision snapshot in a simulator. It has no hardware or serial interface.
    if event['action'] == 'stop':
        return 'stop'
    fresh = event['range_age_ms'] <= 150 and event['heartbeat_age_ms'] <= 300
    request_ok = event['permit_fresh'] and event['new_seq'] and (event['action'] in ('forward_pulse', 'left', 'right') and event.get('turn_held',False))
    clear = event['range_cm'] is not None and event['range_cm'] > 30
    if event['armed'] and not event['estop'] and fresh and request_ok and clear:
        return 'would_pulse'
    return 'stop'
