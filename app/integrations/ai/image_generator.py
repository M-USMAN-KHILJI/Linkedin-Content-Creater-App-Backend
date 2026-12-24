import asyncio
import urllib.parse

import httpx

from app.core.api_keys import get_api_key


class ImageGenerationError(Exception):
    pass


async def generate_post_image(image_prompt: str, retries: int = 3) -> bytes:
    """Generate an image via Pollinations' authenticated gateway and return
    raw JPEG bytes. Secret (sk_) keys are server-side and not subject to the
    rate limits of the old free, keyless endpoint."""
    api_key = get_api_key("pollinations")
    if not api_key:
        raise ImageGenerationError("POLLINATIONS_API_KEY is not configured")

    encoded_prompt = urllib.parse.quote(image_prompt[:2000])
    url = f"https://gen.pollinations.ai/image/{encoded_prompt}"
    headers = {"Authorization": f"Bearer {api_key}"}

    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=120) as client:
        for attempt in range(retries):
            try:
                response = await client.get(
                    url,
                    headers=headers,
                    params={
                        "width": 1024,
                        "height": 1024,
                        "nologo": "true",
                        "model": "flux",
                        # A changing seed avoids a cached image being served
                        # for the same prompt text across retries/posts.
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
            except httpx.HTTPStatusError as exc:
                last_error = ImageGenerationError(
                    f"Pollinations request failed ({exc.response.status_code}): {exc.response.text}"
                )
                if exc.response.status_code in (429, 500, 502, 503) and attempt < retries - 1:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                break
            except httpx.HTTPError as exc:
                last_error = ImageGenerationError(f"Pollinations request failed: {exc}")
                continue

    raise last_error or ImageGenerationError("Image generation failed for an unknown reason")
