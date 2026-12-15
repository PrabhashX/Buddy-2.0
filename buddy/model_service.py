"""Part A: shared hosted text transport and response screening."""
import os

def screened_text(instructions, content, accepts):
    """Complete one fixed-format request, then check the format and moderate the response."""
    from openai import OpenAI
    client = OpenAI(max_retries=0, timeout=3.8)
    try:
        response = client.responses.create(
            model=os.environ.get("BUDDY_STORY_MODEL", "gpt-4.1-mini"),
            instructions=instructions, input=content, max_output_tokens=125, store=False,
        )
        story = " ".join((response.output_text or "").split())
        if not accepts(story):
            raise ValueError("Story format")
        moderation = client.moderations.create(model="omni-moderation-latest", input=story)
        if not moderation.results or moderation.results[0].flagged:
            raise ValueError("Story screening")
        return story
    finally:
        client.close()
