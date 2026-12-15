"""Turn a visitor's private three-pose sequence into a story for a second visitor."""
import re

from .voice import StoryWorker
from .model_service import screened_text

OBJECTS = {"thumb": "lantern", "victory": "rabbit", "fist": "pebble"}
NAMES = {"thumb": "thumbs-up", "victory": "V sign", "fist": "closed fist"}
SCENES = {
    "thumb": ("At dusk I lit a lantern.", "A lantern swung above the forest path.",
              "A lantern showed me the way home."),
    "victory": ("At the gate I met a rabbit.", "A rabbit hopped along the trail.",
                "A rabbit waited for me at home."),
    "fist": ("Beside the gate I picked up a pebble.", "I found a striped pebble beside the path.",
             "At the river I skipped a pebble."),
}
WORDS = re.compile(r"[a-z]+")
CLUE_WORDS = set(OBJECTS.values())


def story_lines(text, code):
    """Each sentence must carry exactly its designated clue, in order."""
    if not isinstance(text, str) or len(text) > 360 or len(code) != 3 or any(x not in OBJECTS for x in code):
        return ()
    lines = tuple(p.strip() for p in re.findall(r"[^.!?]+[.!?]", text.strip()))
    if len(lines) != 3 or " ".join(lines) != " ".join(text.split()):
        return ()
    for line, symbol in zip(lines, code):
        words = WORDS.findall(line.lower())
        if not 3 <= len(words) <= 18 or [w for w in words if w in CLUE_WORDS] != [OBJECTS[symbol]]:
            return ()
        if set(words) & {"hand","hands","thumb","thumbs","fist","fists","gesture","gestures","victory","sign","v"}:
            return ()
    return lines


def valid_relay(text, code):
    return bool(story_lines(text, code))


def hosted_relay(code):
    if len(code) != 3 or any(symbol not in OBJECTS for symbol in code):
        raise ValueError("Expected three approved symbols")
    return screened_text(
        "Tell a gentle first-person adventure as Buddy the dog. Write exactly three short English "
        "sentences. In sentence i use object i from the input exactly once, with its exact singular "
        "spelling. Use no other listed objects in that sentence. Repeated objects are intentional. "
        "The story must mention no gestures, hands, instructions or scary content.",
        ", ".join(OBJECTS[s] for s in code), lambda text: valid_relay(text, code))


class StoryRelay:
    def __init__(self, worker=None, hint="targeted"):
        if hint not in ("targeted", "full", "targeted-first", "full-first"):
            raise ValueError("BUDDY_RELAY_HINT must be targeted, full, targeted-first or full-first")
        self.worker = worker or StoryWorker()
        self.order = self.hint = hint
        self.round_id = 0
        self.token = 0
        self.clear()

    def clear(self):
        self.token += 1
        self.phase = ""
        self.code = []
        self.answer = []
        self.lines = ()
        self.source = "local"
        self.pending_until = None
        self.release_ready = False
        self.since = 0.0
        self.attempt = 0
        self.solved = False

    def stage(self, name, now):
        self.phase, self.since, self.release_ready = name, now, False

    def start(self, now):
        self.clear()
        self.round_id += 1
        if self.order.endswith("-first"):
            first = self.order.split("-")[0]
            self.hint = first if self.round_id % 2 else ("full" if first == "targeted" else "targeted")
        self.stage("teach", now)
        return [("prompt", "Player one, choose three signs in secret. Lower your hand between signs.")]

    def listen(self, now):
        self.pending_until = None
        self.stage("listen", now)
        return [("prompt", " ".join(self.lines))]

    def next(self, now):
        if self.phase == "review":
            self.stage("handover", now)
            self.lines = tuple(SCENES[s][i] for i,s in enumerate(self.code))
            if self.worker.start(self.token, tuple(self.code)):
                self.pending_until = now + 4.0
            return [("text", "Secret hidden. Pass BUDDY to player two, then choose Hear the story.")]
        if self.phase == "handover":
            if self.pending_until is None or now >= self.pending_until:
                return self.listen(now)
            self.stage("waiting", now)
            return [("text", "Making your story…")]
        if self.phase in ("listen", "hint"):
            self.attempt += 1
            self.answer = []
            self.stage("guess", now)
            return [("prompt", "Your turn. Give the three signs in the order you heard.")]
        if self.phase == "finished":
            return self.start(now)
        return []

    def tick(self, now):
        for token, text in self.worker.poll():
            if token != self.token or self.pending_until is None:
                continue
            if now < self.pending_until and self.phase in ("waiting","handover"):
                candidate = story_lines(text, self.code)
                if candidate:
                    self.lines, self.source = candidate, "hosted"
            self.pending_until = None
        if self.pending_until is not None and now >= self.pending_until:
            self.pending_until = None
        if self.phase == "waiting" and self.pending_until is None:
            return self.listen(now)
        return []

    def camera(self, symbol, captured, now):
        if self.phase not in ("teach", "guess") or captured < self.since or not 0 <= now-captured <= .4:
            return []
        if symbol == "release":
            self.release_ready = True
        elif symbol in OBJECTS and self.release_ready:
            self.release_ready = False
            return self.pick(symbol, now)
        return []

    def pick(self, symbol, now):
        if symbol not in OBJECTS or self.phase not in ("teach", "guess"):
            return []
        teaching = self.phase == "teach"
        slots = self.code if teaching else self.answer
        slots.append(symbol)
        if len(slots) < 3:
            return [("text", f"Recorded {len(slots)} of 3. Choose the next sign.")]
        if teaching:
            self.stage("review", now)
            sequence = " / ".join(NAMES[x] for x in self.code)
            return [("text", "Player one, check your secret: " + sequence + ". Hide it when ready, or restart.")]
        matches = [a == b for a,b in zip(self.answer,self.code)]
        self.solved = all(matches)
        result = {"round_id": self.round_id, "attempt": self.attempt, "correct": self.solved,
                  "matching_slots": sum(matches), "hint_mode": self.hint, "story_source": self.source,
                  "answer_seconds": round(max(0.0, now-self.since), 3)}
        if self.solved or self.attempt == 2:
            self.stage("finished", now)
            msg = ("Secret delivered! You got all three signs." if self.solved else
                   "That was the last try. The secret was " + ", ".join(NAMES[s] for s in self.code) + ".")
        else:
            self.stage("hint", now)
            slot = matches.index(False)
            msg = ("Listen again. " + " ".join(self.lines) if self.hint == "full" else
                   f"Listen to clue {slot+1} again. " + self.lines[slot])
        return [("relay_attempt", result), ("prompt", msg)]

    def status(self):
        labels = {"review":"Hide my signs", "handover":"Hear the story", "listen":"Enter my answer",
                  "hint":"Try again", "finished":"New secret"}
        return {"phase": self.phase, "next": labels.get(self.phase, ""),
                "source":self.source, "solved":self.solved, "attempt":self.attempt}
