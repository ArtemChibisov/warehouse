from datetime import datetime
from pathlib import Path

import openpyxl
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from inventory.importers import apply_import, parse_workbook


class Command(BaseCommand):
    help = "Import rooms and items from an xlsx export of the customer's 2026 tabs."

    def add_arguments(self, parser):
        parser.add_argument("xlsx", type=Path, help="path to the xlsx export")
        parser.add_argument("--dry-run", action="store_true", help="parse and roll back")
        parser.add_argument(
            "--report",
            type=Path,
            help="report file (default: import-reports/import_2026-<time>.txt, git-ignored)",
        )

    def handle(self, xlsx: Path, dry_run: bool, report: Path | None, **options):
        if not xlsx.is_file():
            raise CommandError(f"file not found: {xlsx}")
        workbook = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
        try:
            result = apply_import(parse_workbook(workbook), dry_run=dry_run)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        finally:
            workbook.close()

        if report is None:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            report = Path(settings.BASE_DIR) / "import-reports" / f"import_2026-{stamp}.txt"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(result.report(), encoding="utf-8")

        summary = result.report().split("\n\n", 1)[0]
        prefix = "DRY RUN, nothing saved\n" if dry_run else ""
        self.stdout.write(self.style.SUCCESS(f"{prefix}{summary}\nreport: {report}"))
