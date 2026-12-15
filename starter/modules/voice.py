def run(event):
    if event.get("stop"):
        return "stop"
    if not event["wake"] or event["playback"] or event["relay"]:
        return "stay"
    votes = event["windows"]
    if len(votes) == 3 and len(set(votes)) == 1 and votes[-1] in ("left", "right"):
        return "request_" + votes[-1]
    return "stay"
