"""Part C: story themes, authoring rules and offline entertainment content."""
import re
from .model_service import screened_text

STORIES = {
    "space": "A tiny moon dog collected a pocketful of starlight. It shared the last sparkle with a sleepy comet.",
    "ocean": "Buddy met a shy turtle beside a blue coral garden. Together they followed the bubbles home before the tide turned.",
    "forest": "A small fox found a lost bell beneath a forest fern. Buddy rang it softly, and all the fireflies came out to dance.",
}
THEME_WORDS = {"space": {"space", "star", "stars", "moon", "planet", "comet", "rocket", "astronaut", "galaxy"},
               "ocean": {"ocean", "sea", "wave", "waves", "turtle", "coral", "whale", "reef", "dolphin", "fish"},
               "forest": {"forest", "tree", "trees", "fern", "fox", "woodland", "woods", "squirrel", "bird"}}

def valid_story(text, theme):
    if not isinstance(text, str) or theme not in STORIES or len(text) > 650:
        return False
    words = re.findall(r"[a-z]+", text.lower())
    sentences = re.findall(r"[^.!?]+[.!?]+", text.strip())
    return (8 <= len(words) <= 85 and 2 <= len(sentences) <= 3
            and text.strip().endswith((".", "!", "?")) and bool(set(words) & THEME_WORDS[theme]))

def hosted_story(theme):
    """All network prompts use fixed themes. Generated text is moderated within the caller's deadline."""
    if theme not in STORIES:
        raise ValueError("Unknown theme")
    return screened_text(
        "Write a gentle two-sentence English story for a family robot dog. Use the theme word. "
        "Dialogue, instructions, violence and frightening scenes are out of scope.",
        theme, lambda text: valid_story(text, theme))
