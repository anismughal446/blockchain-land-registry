# KP Government Land Record Import Specification

## Purpose

This specification defines the minimum fields required to import
authorized Khyber Pakhtunkhwa government land-record data.

No synthetic or fabricated parcel records may be imported.

## Administrative hierarchy

province
division
district
tehsil
taluka
subdivision
mauza
deh
revenue_estate

At least the source's actual administrative level must be provided.

## Parcel identity

official_parcel_no
khasra_no
khata_no
khatoni_no

At least one authoritative parcel identifier must be available.

## Land information

land_type
area
area_unit
status

## Ownership

owner_name
owner_identifier
ownership_type
share_percentage

Owner identifiers must only be imported when legally authorized
and supplied by the official source.

## Source provenance

source
source_version
source_record_id

Every imported record must retain its source provenance.

## Required validation

1. Administrative location must resolve to AdministrativeArea.
2. Parcel identifier must not create an unintended duplicate.
3. Area must be numeric and non-negative.
4. Ownership share must be between 0 and 100 when supplied.
5. Source and source_version must be present.
6. Invalid records must be rejected before database import.
7. Existing records must never be silently overwritten.
8. Every successful parcel creation must create GovernmentParcelAuditLog.
9. Import operations must be transaction-safe.
10. No data may be fabricated from aggregate statistics.

## Expected pipeline

Official authorized source
        |
        v
data/land-records/kp/raw/
        |
        v
Validation
        |
        v
data/land-records/kp/validated/
        |
        v
GovernmentLandParcel
        |
        +--> GovernmentParcelOwnership
        |
        +--> GovernmentParcelAuditLog
        |
        v
Fard / Transfer / Blockchain workflows

## Current status

Administrative hierarchy available:
Pakistan -> Province -> Division -> District

Lower administrative levels:
Not yet imported.

Government parcel records:
0

Government ownership records:
0

Therefore no KP parcel import should be performed until an
authorized parcel-level source is obtained.
