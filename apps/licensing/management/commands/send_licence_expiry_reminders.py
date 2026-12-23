import json

from django.core.management.base import BaseCommand, CommandError

from apps.licensing.expiry_reminders import process_expiry_reminders


class Command(BaseCommand):
    help = (
        "Send due expiry reminders (30/25/20/15/10/5/1/0 days); no keys in job output."
    )

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=200)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 1000:
            raise CommandError("Use a limit between 1 and 1000.")
        self.stdout.write(
            json.dumps(
                process_expiry_reminders(
                    limit=options["limit"], dry_run=options["dry_run"]
                )
            )
        )
