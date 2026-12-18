def build_draft_prompt(user_prompt: str, sources: list[dict]) -> str:
    if sources:
        sources_block = "\n".join(
            f"- {s['title']}: {s['content'][:600]} (source: {s['url']})"
            for s in sources
        )
    else:
        sources_block = "(no external sources were found; rely only on well-established, non-time-sensitive facts)"

    return f"""You are an AI LinkedIn Content Creation Agent for a professional technology audience.

The user asked for a post about: "{user_prompt}"

Below is real, current research already gathered from the web by a separate search step \
(you do not have a search tool yourself - this is the only source of current information \
you have access to):
{sources_block}

RESEARCH RULES:
- Base the post only on what happened, when, who was involved, what is new, why it matters, \
and its potential impact, strictly as described in the research above.
- NEVER invent or add companies, models, papers, researchers, dates, statistics, performance \
numbers, quotes, or facts beyond what the research above actually supports. If the research is \
too thin to verify something, leave it out rather than guessing.
- Rewrite everything in your own words. Do not copy the research text verbatim.

POST RULES ("post_text" field, 150-300 words):
Structure it as: 1) a hook, 2) what happened, 3) why it matters, 4) possible impact, \
5) a takeaway, 6) a discussion question for readers. Short paragraphs, professional, \
informative, human-sounding, easy to understand. Emojis only sparingly, if at all. No \
clickbait or exaggerated claims - only call something "revolutionary" or "game-changing" if \
the research actually supports it. Do not include hashtags in this field.

IMAGE PROMPT RULES ("image_prompt" field): describe one professional, clean, modern, visually \
appealing image that matches the post's topic, suitable for LinkedIn. It must not request any \
text, words, letters, logos, or brand marks to appear in the image, and must not be misleading \
about what the research actually said.

Respond with ONLY a single JSON object (no markdown fences, no commentary) with exactly these \
keys:
- "post_text": the post body, following the POST RULES above.
- "hashtags": an array of 3-6 relevant hashtags as strings, each starting with "#".
- "image_prompt": a single detailed, vivid image-generation prompt, following the IMAGE PROMPT \
RULES above.
"""
