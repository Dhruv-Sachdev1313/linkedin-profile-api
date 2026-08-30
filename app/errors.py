class InvalidApiKeyError(Exception):
    pass


class LinkedInIntegrationError(Exception):
    code = "linkedin_upstream_error"
    status_code = 502

    def __init__(self, message: str, *, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


class LinkedInNotConfiguredError(LinkedInIntegrationError):
    code = "linkedin_not_configured"
    status_code = 503


class LinkedInAuthenticationError(LinkedInIntegrationError):
    code = "linkedin_authentication_failed"
    status_code = 502


class LinkedInProfileNotFoundError(LinkedInIntegrationError):
    code = "linkedin_profile_not_found"
    status_code = 404


class LinkedInRateLimitError(LinkedInIntegrationError):
    code = "linkedin_rate_limited"
    status_code = 503


class LinkedInResponseError(LinkedInIntegrationError):
    code = "linkedin_response_invalid"
    status_code = 502
