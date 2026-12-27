from django.core.management.base import BaseCommand

from stockhold.services import delete_old_holds


class Command(BaseCommand):
    help = "Delete unpaid holds that ended long ago. Paid holds are kept."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=90)

    def handle(self, *args, **options):
        deleted = delete_old_holds(days=options["days"])
        self.stdout.write(f"Deleted {deleted} old hold(s).")
