from . import stories

def run(event):
    if "intent" in event:
        return stories.run(event)
    if "secret" in event:
        if event["answer"] == event["secret"]:
            return "delivered"
        if event["mode"] == "full":
            return "repeat_all"
        position = next(i for i, pair in enumerate(zip(event["secret"],event["answer"])) if pair[0] != pair[1])
        return "repeat_clue_" + str(position + 1)
    # A round opens in response to a local game prompt. Stop is always immediate.
    outputs = []
    turn_open = False
    released = True
    for token in event['sequence']:
        if token == 'open_turn':
            turn_open = True
        elif token == 'none':
            released = True
        elif token == 'open_palm':
            outputs.append('stop')
            turn_open = False
            released = False
        elif token == 'thumb_up':
            if turn_open and released:
                outputs.append('reward')
                turn_open = False
            released = False
    return outputs
