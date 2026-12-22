from django.conf import settings
from django.core.checks import Error, register


@register()
def protected_sheet_check(app_configs, **kwargs):
    """Fail `manage.py check` (and so the deploy) when the app points at a protected spreadsheet."""
    if settings.GOOGLE_SHEET_ID and settings.GOOGLE_SHEET_ID in settings.GOOGLE_SHEET_PROTECTED_IDS:
        return [
            Error(
                "GOOGLE_SHEET_ID is a protected spreadsheet (GOOGLE_SHEET_PROTECTED_IDS).",
                hint="Point GOOGLE_SHEET_ID at the working copy (D-20).",
                id="sync.E001",
            )
        ]
    return []
