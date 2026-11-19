import json
from django.core.management.base import BaseCommand
from workspace.schema import SCHEMA


class Command(BaseCommand):
    help = 'Print the Stage 1 OpenAPI specification'
    def handle(self,*args,**options):
        self.stdout.write(json.dumps(SCHEMA,indent=2))
