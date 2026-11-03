import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from app.models import AdministrativeArea


REQUIRED_COLUMNS = {
    "province",
    "division",
    "district",
    "official_parcel_no",
}

OPTIONAL_COLUMNS = {
    "tehsil",
    "taluka",
    "subdivision",
    "mauza",
    "deh",
    "revenue_estate",
    "khasra_no",
    "khata_no",
    "khatoni_no",
    "land_type",
    "area",
    "area_unit",
    "status",
    "owner_name",
    "owner_identifier",
    "ownership_type",
    "share_percentage",
    "source",
    "source_version",
    "source_record_id",
}


class Command(BaseCommand):
    help = (
        "Validate an authorized KP land-record CSV without "
        "writing anything to the database."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            required=True,
            help="Path to the authorized KP land-record CSV.",
        )

    def handle(self, *args, **options):
        file_path = Path(options["file"]).expanduser()

        if not file_path.is_file():
            raise CommandError(
                f"Source file does not exist: {file_path}"
            )

        if file_path.suffix.lower() != ".csv":
            raise CommandError(
                "Only CSV input is supported by this validator."
            )

        with file_path.open(
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as fh:
            reader = csv.DictReader(fh)

            if not reader.fieldnames:
                raise CommandError("CSV has no header row.")

            columns = {
                column.strip()
                for column in reader.fieldnames
                if column
            }

            missing = REQUIRED_COLUMNS - columns

            if missing:
                raise CommandError(
                    "Missing required columns: "
                    + ", ".join(sorted(missing))
                )

            unknown = columns - REQUIRED_COLUMNS - OPTIONAL_COLUMNS

            self.stdout.write(
                self.style.SUCCESS(
                    f"CSV columns accepted: {len(columns)}"
                )
            )

            if unknown:
                self.stdout.write(
                    self.style.WARNING(
                        "Additional source columns detected: "
                        + ", ".join(sorted(unknown))
                    )
                )

            total = 0
            valid = 0
            invalid = 0
            duplicate_parcels = set()
            seen_parcels = set()

            errors = []

            for line_number, row in enumerate(reader, start=2):
                total += 1
                row_errors = []

                parcel_no = (
                    row.get("official_parcel_no") or ""
                ).strip()

                if not parcel_no:
                    row_errors.append(
                        "official_parcel_no is empty"
                    )
                elif parcel_no in seen_parcels:
                    duplicate_parcels.add(parcel_no)
                    row_errors.append(
                        "duplicate official_parcel_no in source"
                    )
                else:
                    seen_parcels.add(parcel_no)

                province = (
                    row.get("province") or ""
                ).strip()

                division = (
                    row.get("division") or ""
                ).strip()

                district = (
                    row.get("district") or ""
                ).strip()

                if not province:
                    row_errors.append("province is empty")

                if not division:
                    row_errors.append("division is empty")

                if not district:
                    row_errors.append("district is empty")

                province_obj = None
                division_obj = None
                district_obj = None

                if province:
                    province_obj = (
                        AdministrativeArea.objects
                        .filter(
                            area_type="province",
                            name__iexact=province,
                        )
                        .first()
                    )

                    if province_obj is None:
                        row_errors.append(
                            f"province not found: {province}"
                        )

                if division:
                    if province_obj is None:
                        row_errors.append(
                            f"division cannot be validated because "
                            f"province is invalid: {division}"
                        )
                    else:
                        division_obj = (
                            AdministrativeArea.objects
                            .filter(
                                area_type="division",
                                name__iexact=division,
                                parent=province_obj,
                            )
                            .first()
                        )

                        if division_obj is None:
                            row_errors.append(
                                f"division not found under province "
                                f"'{province}': {division}"
                            )

                if district:
                    if division_obj is None:
                        row_errors.append(
                            f"district cannot be validated because "
                            f"division is invalid: {district}"
                        )
                    else:
                        district_obj = (
                            AdministrativeArea.objects
                            .filter(
                                area_type="district",
                                name__iexact=district,
                                parent=division_obj,
                            )
                            .first()
                        )

                        if district_obj is None:
                            row_errors.append(
                                f"district not found under division "
                                f"'{division}': {district}"
                            )

                area_value = (row.get("area") or "").strip()

                if area_value:
                    try:
                        area = Decimal(area_value)

                        if area < 0:
                            row_errors.append(
                                "area cannot be negative"
                            )

                    except InvalidOperation:
                        row_errors.append(
                            f"invalid area: {area_value}"
                        )

                share_value = (
                    row.get("share_percentage") or ""
                ).strip()

                if share_value:
                    try:
                        share = Decimal(share_value)

                        if share < 0 or share > 100:
                            row_errors.append(
                                "share_percentage must be between 0 and 100"
                            )

                    except InvalidOperation:
                        row_errors.append(
                            f"invalid share_percentage: {share_value}"
                        )

                if row_errors:
                    invalid += 1

                    errors.append(
                        (line_number, row_errors)
                    )
                else:
                    valid += 1

            self.stdout.write("")
            self.stdout.write("=" * 70)
            self.stdout.write("KP LAND RECORD VALIDATION — DRY RUN")
            self.stdout.write("=" * 70)
            self.stdout.write(f"Source file : {file_path}")
            self.stdout.write(f"Total rows  : {total}")
            self.stdout.write(
                self.style.SUCCESS(f"Valid rows  : {valid}")
            )
            self.stdout.write(
                self.style.ERROR(f"Invalid rows: {invalid}")
            )
            self.stdout.write(
                f"Duplicates  : {len(duplicate_parcels)}"
            )

            if errors:
                self.stdout.write("")
                self.stdout.write("Validation errors:")

                for line_number, row_errors in errors[:50]:
                    self.stdout.write(
                        f"  Line {line_number}: "
                        + "; ".join(row_errors)
                    )

                if len(errors) > 50:
                    self.stdout.write(
                        f"  ... {len(errors) - 50} additional invalid rows"
                    )

            self.stdout.write("")
            self.stdout.write(
                self.style.WARNING(
                    "DRY RUN ONLY: no database records were created or modified."
                )
            )
