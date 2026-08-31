# Tross LinkedIn Profile API

A hosted FastAPI service that accepts a LinkedIn profile URL and returns normalized profile
data. The LinkedIn integration makes authenticated HTTP requests directly to LinkedIn's
private Flagship React Server Component (RSC) endpoints. It does **not** use Playwright,
Selenium, a browser, or a browser automation service.

The request contract was reverse engineered from a signed-in Chrome Network capture on
31 August 2026 and verified against a live LinkedIn profile. A legacy Voyager `profileView`
transport remains available as an optional fallback.

## What the API returns

- Name, headline, location, and About text
- Profile images
- Experience and education
- Skills and endorsement counts when exposed
- Certifications and languages
- Stable snake_case JSON even when LinkedIn's upstream entity layout varies

## Architecture

```text
POST /v1/linkedin/profile
        |
        v
strict LinkedIn URL parser  (input is never fetched; prevents SSRF)
        |
        v
bounded-concurrency service + short TTL cache
        |
        v
POST linkedin.com/flagship-web/in/<identifier>/
        |
        v
parse the streamed React Flight records and discover lazy profile components
        |
        v
POST linkedin.com/flagship-web/rsc-action/actions/component
        |
        v
Flagship RSC normalizer -> stable public response schema
```

The service uses LinkedIn session cookies (`li_at` and `JSESSIONID`) rather than storing a
username and password. Secrets are read from environment variables only.

The initial profile response advertises the currently valid lazy-component request bodies.
The client discovers and replays the About, experience, education, skills, certifications,
and language components rather than hard-coding profile-specific payloads.

React Flight records are stored out of display order, so the parser retains their hexadecimal
record IDs, resolves lazy record references, and walks the rendered component tree. This also
preserves LinkedIn's nested company/role structure for profiles with multiple positions at the
same employer.

## Local setup

Requirements: Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
uv sync
uv run uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for Swagger UI or check:

```bash
curl http://127.0.0.1:8000/health
```

### Configure a LinkedIn session

Use your own LinkedIn account and keep these values local:

1. Sign in to LinkedIn normally.
2. Open Developer Tools -> Application (or Storage) -> Cookies -> `https://www.linkedin.com`.
3. Copy the values of `li_at` and `JSESSIONID` into `.env`.
4. In Developer Tools -> Network, open a LinkedIn API request and copy its `User-Agent`
   request header into `LINKEDIN_USER_AGENT`.
5. Keep `LINKEDIN_TRANSPORT=flagship` and restart the API.

Do not paste cookie values into chat, commit them, put them in a HAR checked into Git, or
include them in deployment logs. A session cookie grants access to your account until it
expires or is revoked.

## API

### `POST /v1/linkedin/profile`

If `API_KEY` is set, include the same value in `X-API-Key`.

```bash
curl -X POST http://127.0.0.1:8000/v1/linkedin/profile \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: replace-with-your-api-key' \
  -d '{"profile_url":"https://www.linkedin.com/in/ada-lovelace/"}'
```

Example response (fields with no upstream data are `null` or empty arrays):

```json
{
  "data": {
    "linkedin_url": "https://www.linkedin.com/in/ada-lovelace/",
    "public_identifier": "ada-lovelace",
    "linkedin_urn": "urn:li:fsd_profile:...",
    "first_name": "Ada",
    "last_name": "Lovelace",
    "full_name": "Ada Lovelace",
    "headline": "Mathematician and computing pioneer",
    "location": "London, United Kingdom",
    "about": "I work on analytical engines.",
    "profile_images": [],
    "experience": [],
    "education": [],
    "skills": [],
    "certifications": [],
    "languages": [],
    "fetched_at": "2026-08-30T18:30:00Z"
  },
  "meta": {
    "request_id": "f8a6af5e-06fb-4ee2-80bc-37e339838f70",
    "cached": false
  }
}
```

### `GET /health`

Returns process health and whether all LinkedIn session settings are present. It never
returns secret values and does not make a LinkedIn request.

## Capturing the current LinkedIn request contract

The `private/` directory and all `*.har` files are gitignored. Save a HAR only there, then
produce a redacted request inventory:

```bash
uv run python scripts/summarize_har.py private/linkedin-profile.har
```

The summarizer understands both Flagship RSC and Voyager traffic. It outputs request methods,
paths, query parameters, top-level body keys, header **names**, response types, and status
codes. It never prints cookie or header values. Delete the raw HAR after the endpoint mapping
has been implemented and tested.

## Tests and linting

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

The tests cover URL/SSRF validation, Flagship component discovery and direct replay, legacy
Voyager replay, RSC/JSON normalization of every requested profile section, upstream error
mapping, API-key protection, and health reporting.

## Deployment

The included `Dockerfile` runs as a non-root user. Deploy it to a container host that provides
HTTPS, then configure `LINKEDIN_LI_AT`, `LINKEDIN_JSESSIONID`, `LINKEDIN_USER_AGENT`, and a
strong `API_KEY` in the host's secret manager. Never bake them into the image.

`LINKEDIN_APPLICATION_INSTANCE`, `LINKEDIN_APPLICATION_VERSION`, and
`LINKEDIN_WEB_CLIENT_VERSION` are build identifiers, not secrets. Their captured defaults are
included in `.env.example` and may need refreshing after a LinkedIn frontend deployment.

Recommended production safeguards:

- Keep `LINKEDIN_MAX_CONCURRENCY` low (the default is 2).
- Apply an edge rate limit in the hosting provider.
- Share the API key only with the reviewers.
- Rotate/revoke the LinkedIn session immediately after evaluation.
- Keep response caching enabled to reduce repeated LinkedIn traffic.

## Known limitations

- Private LinkedIn endpoints, RSC schemas, and frontend build identifiers are unsupported and
  can change without notice; a new Network capture may be required after a LinkedIn rollout.
- Session cookies expire and can be invalidated by LinkedIn security checks.
- LinkedIn may omit sections based on viewer permissions, relationship level, profile privacy,
  or regional policy.
- In-memory caching is per process and intentionally short-lived.
- A cloud hosting IP may receive different anti-abuse treatment from a residential browser
session. The API surfaces authentication and rate-limit failures without retry storms.

This project is intended for the hiring challenge and small-volume evaluation using the
operator's own LinkedIn account. Use it in accordance with applicable law and account terms.
