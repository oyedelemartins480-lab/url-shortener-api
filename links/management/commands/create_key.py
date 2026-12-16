from django.core.management.base import BaseCommand

from links.models import ApiKey


class Command(BaseCommand):
    help = "Make an API key. It is shown once."

    def add_arguments(self, parser):
        parser.add_argument("name")

    def handle(self, name, **options):
        self.stdout.write(ApiKey.issue(name)[1])
