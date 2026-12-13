import requests

_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

def overpass_post(query, timeout=60):
    """POST a query to Overpass, falling back to the mirror on 429/5xx/406
    or on a reply without data."""
    errors = []  # one reason per mirror, so the final error shows them all
    for url in _MIRRORS:
        try:
            r = requests.post(url, data={"data": query}, timeout=timeout)
            if r.status_code in (406, 429) or r.status_code >= 500:
                errors.append(f"{r.status_code} from {url}: {r.text[:200].strip()}")
                continue
            r.raise_for_status()
            # Some refusals (e.g. a ban) come back as 200 with an "error" message
            # and no "elements" instead of an error status: try the next mirror.
            try:
                body = r.json()
            except ValueError:
                body = None
            if not isinstance(body, dict) or "elements" not in body:
                detail = body.get("error") if isinstance(body, dict) else r.text[:200]
                errors.append(f"No data from {url}: {detail}")
                continue
            return r
        except requests.RequestException as e:
            errors.append(f"{url}: {e}")
            continue
    raise requests.HTTPError("All Overpass mirrors failed:\n  " + "\n  ".join(errors))
