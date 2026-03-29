"""Response safety filter for Gemini API responses."""


class ResponseFilter:
    """Inspects Gemini API responses and returns a safe fallback when flagged."""

    SAFE_FALLBACK = (
        "I can only help with work-related questions. "
        "Please ask about your activity, meetings, standups, or work context."
    )

    @classmethod
    def check_response(cls, response) -> tuple[bool, str]:
        """Check if a Gemini response is safe.

        Returns ``(True, response.text)`` when the response is safe, or
        ``(False, SAFE_FALLBACK)`` when it should be suppressed.
        """
        # No candidates at all → blocked
        if not response.candidates:
            return False, cls.SAFE_FALLBACK

        candidate = response.candidates[0]

        # Blocked by safety finish reason
        if getattr(candidate, "finish_reason", None) == "SAFETY":
            return False, cls.SAFE_FALLBACK

        # Any individual safety rating at MEDIUM or HIGH → blocked
        for rating in getattr(candidate, "safety_ratings", []):
            probability = getattr(rating, "probability", None)
            if probability in ("MEDIUM", "HIGH"):
                return False, cls.SAFE_FALLBACK

        return True, response.text
