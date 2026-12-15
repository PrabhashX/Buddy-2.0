def run(event):
    # These scores are synthetic cue strengths, not probabilities of emotion.
    if not event['opt_in'] or not event['one_face']:
        return 'idle'
    smile, surprise = event['smile'], event['surprise_pose']
    if max(smile, surprise) < 0.65 or abs(smile - surprise) < 0.15:
        return 'idle'
    return 'happy' if smile > surprise else 'curious'
