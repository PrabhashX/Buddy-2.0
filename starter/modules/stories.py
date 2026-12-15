def run(event):
    # Synthetic service response, measured from a story request on the local clock.
    if event['intent'] == 'stop':
        return 'stop'
    timely = event['online'] and event['delay_ms'] <= 4000
    if timely and event['valid_story']:
        return 'generated_story'
    return 'local_story'
