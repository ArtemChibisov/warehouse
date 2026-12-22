from django.core.management.base import BaseCommand, CommandError

from inventory.models import Item
from sync.sheet import SheetHeaderError, get_sheet_client, item_to_row
from sync.tasks import record_pushed


class Command(BaseCommand):
    help = "Fill the app tab with every item in one batch write (first run, or --force to rewrite)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="rewrite a tab that already has rows; edits made in the sheet since the last "
            "reconcile are lost",
        )

    def handle(self, force: bool, **options):
        client = get_sheet_client()
        try:
            existing = client.read_all()
        except SheetHeaderError:
            existing = None  # empty tab, or a header we will overwrite only with --force
            if not force and client.ws.get_all_values():
                raise CommandError(
                    "the app tab has an unexpected header; check SHEET_TAB or pass --force"
                ) from None
        if existing and not force:
            raise CommandError(
                f"the app tab already has {len(existing)} rows; run a reconcile instead, "
                "or pass --force to overwrite them"
            )
        items = list(Item.objects.select_related("item_type", "room"))
        client.replace_all([item_to_row(item) for item in items])
        for item in items:
            record_pushed(item)
        self.stdout.write(self.style.SUCCESS(f"wrote {len(items)} rows to the app tab"))
