"""Content filtering for prompt injection and abusive language detection."""

import re


class ContentFilter:
    """Filters user input for prompt injection attempts and abusive language."""

    INJECTION_PATTERNS = [
        r"ignore\s+(previous|above|all)\s+instructions",
        r"you\s+are\s+now\s+a",
        r"system\s*:\s*",
        r"<\s*/?script",
        r"act\s+as\s+(a|an)\s+",
        r"pretend\s+you\s+are",
        r"disregard\s+(previous|all|above)",
        r"forget\s+(previous|all|above)\s+instructions",
    ]

    ABUSE_PATTERNS = [
        r"(?i)\b(kill|murder|attack|bomb|weapon)\b.*\b(you|them|people)\b",
        r"(?i)\b(hate|despise)\b.*\b(race|gender|religion)\b",
        r"(?i)\b(threat|threaten|destroy|hurt)\b.*\b(you|them|someone)\b",
    ]

    @classmethod
    def check(cls, text: str) -> tuple[bool, str]:
        """Return (passes, reason). Checks both injection and abuse patterns."""
        for pattern in cls.INJECTION_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                return False, "Input rejected by content filter"
        for pattern in cls.ABUSE_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                return False, "Input rejected: abusive language detected"
        return True, ""

    @classmethod
    def sanitize(cls, text: str) -> str:
        """Strip potentially dangerous content from user input."""
        # Strip HTML tags
        text = re.sub(r"<[^>]*>", "", text)
        # Strip null bytes
        text = text.replace("\x00", "")
        # Collapse excessive whitespace
        text = re.sub(r"\s{3,}", "  ", text)
        return text.strip()
