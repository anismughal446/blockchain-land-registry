import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from app.models import AdministrativeArea


class Command(BaseCommand):
    help = "Load a versioned Pakistan administrative hierarchy from JSON."

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            required=True,
            help="Path to the administrative hierarchy JSON file.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        file_path = Path(options["file"]).expanduser()

        if not file_path.is_file():
            raise CommandError(
                f"Administrative data file not found: {file_path}"
            )

        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandError(
                f"Invalid JSON: {exc}"
            ) from exc

        source = data.get("source", "").strip()
        source_version = data.get("source_version", "").strip()
        areas = data.get("areas")

        if not source:
            raise CommandError("JSON field 'source' is required.")

        if not source_version:
            raise CommandError(
                "JSON field 'source_version' is required."
            )

        if not isinstance(areas, list):
            raise CommandError(
                "JSON field 'areas' must be a list."
            )

        objects = {}
        created = 0
        updated = 0

        for index, item in enumerate(areas, start=1):
            if not isinstance(item, dict):
                raise CommandError(
                    f"Area #{index} must be an object."
                )

            required = ("name", "code", "area_type")

            for field in required:
                if not str(item.get(field, "")).strip():
                    raise CommandError(
                        f"Area #{index} is missing '{field}'."
                    )

            name = item["name"].strip()
            code = item["code"].strip()
            area_type = item["area_type"].strip()
            parent_code = str(
                item.get("parent_code", "")
            ).strip()

            parent = None

            if parent_code:
                parent = objects.get(parent_code)

                if parent is None:
                    try:
                        parent = AdministrativeArea.objects.get(
                            code=parent_code
                        )
                    except AdministrativeArea.DoesNotExist:
                        raise CommandError(
                            f"Parent '{parent_code}' for "
                            f"'{code}' was not found."
                        )

            obj, was_created = (
                AdministrativeArea.objects.update_or_create(
                    code=code,
                    defaults={
                        "name": name,
                        "area_type": area_type,
                        "parent": parent,
                        "is_active": item.get(
                            "is_active",
                            True,
                        ),
                        "source": source,
                        "source_version": source_version,
                    },
                )
            )

            objects[code] = obj

            if was_created:
                created += 1
            else:
                updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                "Administrative hierarchy loaded successfully. "
                f"Created: {created}, Updated: {updated}, "
                f"Total processed: {len(areas)}"
            )
        )
