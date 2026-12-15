"""Part A: English command routing and bounded model calls."""
import queue
import re
import threading
from .stories import STORIES, hosted_story, valid_story
from .model_service import screened_text

def command(text):
    words = re.findall(r"[a-z]+", text.lower())
    if "stop" in words or "pause" in words:
        return "stop", None
    if "buddy" not in words:
        return None
    tokens = words[words.index("buddy")+1:]
    if "relay" in tokens:
        return "game", "relay"
    if "story" in tokens:
        return "story", next((t for t in tokens if t in STORIES), None)
    if "repeat" in tokens:
        return "repeat", None
    if "dance" in tokens or "freeze" in tokens:
        return "game", "freeze"
    if "simon" in tokens or "play" in tokens:
        return "game", "simon"
    return "wake", None

class StoryWorker:
    """At most one hosted request in flight. Expired generations never reach speech."""
    def __init__(self, generator=None, validator=valid_story):
        self.generator = generator
        self.validator = validator
        self.finished = queue.Queue()
        self.lock = threading.Lock()

    def start(self, token, theme):
        if self.generator is None or not self.lock.acquire(blocking=False):
            return False
        def work():
            try:
                text = self.generator(theme)
                self.finished.put((token, text if self.validator(text, theme) else None))
            except Exception:
                self.finished.put((token, None))
            finally:
                self.lock.release()
        threading.Thread(target=work, name="buddy-story", daemon=True).start()
        return True

    def poll(self):
        while True:
            try:
                yield self.finished.get_nowait()
            except queue.Empty:
                return
