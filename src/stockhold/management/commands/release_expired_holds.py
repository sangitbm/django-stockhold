from django.core.management.base import BaseCommand

from stockhold.services import release_expired


class Command(BaseCommand):
    help = "Return stock from holds that ran out of time."

    def handle(self, *args, **options):
        self.stdout.write(f"Released {release_expired()} expired hold(s).")
