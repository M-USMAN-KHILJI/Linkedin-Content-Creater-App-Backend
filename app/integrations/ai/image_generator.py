import urllib.parse

import httpx


class ImageGenerationError(Exception):
    pass


async def generate_post_image(image_prompt: str, retries: int = 2) -> bytes:
    """Generate an image via Pollinations' free, keyless text-to-image endpoint
    and return raw JPEG bytes."""
    encoded_prompt = urllib.parse.quote(image_prompt[:2000])
    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"

    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                response = await client.get(
                    url,
                    params={
                        "width": 1024,
                        "height": 1024,
                        "nologo": "true",
                        # A changing seed avoids Pollinations serving a cached
                        # image for the same prompt text across retries/posts.
                        "seed": attempt,
                    },
                )
                response.raise_for_status()

            content_type = response.headers.get("content-type", "")
            if not content_type.startswith("image/"):
                last_error = ImageGenerationError(
                    f"Pollinations did not return an image (content-type={content_type!r})"
                )
                continue

            return response.content
        except httpx.HTTPError as exc:
            last_error = ImageGenerationError(f"Pollinations request failed: {exc}")
            continue

    raise last_error or ImageGenerationError("Image generation failed for an unknown reason")
