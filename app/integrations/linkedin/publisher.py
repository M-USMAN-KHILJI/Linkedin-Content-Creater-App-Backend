import httpx

LINKEDIN_API_VERSION = "202601"
LINKEDIN_REST_BASE = "https://api.linkedin.com/rest"


class LinkedInPublishError(Exception):
    pass


def _headers(access_token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {access_token}",
        "LinkedIn-Version": LINKEDIN_API_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }


async def _upload_image(client: httpx.AsyncClient, access_token: str, person_urn: str, image_bytes: bytes) -> str:
    init_resp = await client.post(
        f"{LINKEDIN_REST_BASE}/images?action=initializeUpload",
        headers=_headers(access_token),
        json={"initializeUploadRequest": {"owner": person_urn}},
    )
    if init_resp.status_code not in (200, 201):
        raise LinkedInPublishError(f"Failed to initialize LinkedIn image upload: {init_resp.text}")

    init_data = init_resp.json()["value"]
    upload_url = init_data["uploadUrl"]
    image_urn = init_data["image"]

    upload_resp = await client.put(
        upload_url,
        headers={"Authorization": f"Bearer {access_token}"},
        content=image_bytes,
    )
    if upload_resp.status_code not in (200, 201):
        raise LinkedInPublishError(f"Failed to upload image bytes to LinkedIn: {upload_resp.text}")

    return image_urn


async def publish_post(
    access_token: str,
    person_urn: str,
    commentary: str,
    image_bytes: bytes | None = None,
) -> str:
    """Publish a text (optionally with one image) post to LinkedIn on the
    member's behalf and return LinkedIn's post URN."""
    async with httpx.AsyncClient(timeout=60.0) as client:
        content = None
        if image_bytes is not None:
            image_urn = await _upload_image(client, access_token, person_urn, image_bytes)
            content = {"media": {"id": image_urn}}

        body = {
            "author": person_urn,
            "commentary": commentary,
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        if content:
            body["content"] = content

        post_resp = await client.post(
            f"{LINKEDIN_REST_BASE}/posts",
            headers=_headers(access_token),
            json=body,
        )
        if post_resp.status_code not in (200, 201):
            raise LinkedInPublishError(f"LinkedIn rejected the post: {post_resp.text}")

        post_urn = post_resp.headers.get("x-restli-id") or post_resp.headers.get("x-linkedin-id")
        if not post_urn:
            raise LinkedInPublishError("LinkedIn did not return a post id")
        return post_urn
