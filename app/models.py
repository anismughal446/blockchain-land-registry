from email.policy import default
from django.db import models, transaction
from django.core.exceptions import ValidationError
from django.contrib.auth.models import AbstractUser
from django.utils import timezone
from decimal import Decimal
from django.core.validators import MinValueValidator


# Create your models here.
class User(AbstractUser):
    class Meta:
        ordering = ("-pk",)
        constraints = [
            models.UniqueConstraint(
                fields=("cnic",),
                condition=~models.Q(cnic=""),
                name="unique_nonempty_user_cnic",
            ),
        ]
    cnic = models.CharField(max_length=13)
    wallet = models.CharField(max_length=125, unique=True)
    private = models.CharField(max_length=125, blank=True, default='')
    phone = models.CharField(max_length=20, null=True, blank=True)
    address = models.TextField(null=True, blank=True)
    account_type = models.CharField(
        max_length=10,
        choices=[
            ("buyer", "Buyer"),
            ("seller", "Seller"),
            ("both", "Both"),
        ],
        default="both",
    )

    def get_fullname(self):
        fullname = f'{self.first_name} {self.last_name}'
        return fullname



class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ("-pk",)

class Land(BaseModel):
    class Meta:
        constraints = [
            models.CheckConstraint(
                check=models.Q(area__gt=0),
                name="land_area_positive",
            ),
            models.CheckConstraint(
                check=models.Q(price__gt=0),
                name="land_price_positive",
            ),
        ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lands')
    area = models.IntegerField()
    address = models.CharField(max_length=255)
    price = models.IntegerField()
    survey_no = models.CharField(max_length=255)
    verfy = models.BooleanField(default=False)
    for_sell = models.BooleanField(default=True)
    document = models.FileField(upload_to="land")
    contract_id = models.CharField(max_length=255,blank=True,null=True)
    area_name = models.CharField(max_length=150, blank=True, default="")
    property_type = models.CharField(
        max_length=20,
        choices=[("residential", "Residential"), ("commercial", "Commercial"), ("agricultural", "Agricultural")],
        default="residential",
    )
    # Citizen-submitted map location; not official survey data.
    latitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True,
    )
    longitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True,
    )
    boundary_geojson = models.JSONField(
        null=True,
        blank=True,
        default=None,
    )

class Request(BaseModel):
    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["land"],
                condition=models.Q(status=False),
                name="unique_pending_request_per_land",
            ),
            models.UniqueConstraint(
                fields=["tx_hash"],
                condition=(
                    models.Q(tx_hash__isnull=False)
                    & ~models.Q(tx_hash="")
                ),
                name="unique_payment_tx_hash",
            ),
        ]
        
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='requests')
    land =  models.ForeignKey(Land, on_delete=models.CASCADE, related_name='requests')
    payment = models.BooleanField(default=False)
    status = models.BooleanField(default=False)
    offer_accept = models.BooleanField(default=False)
    offer_reject = models.BooleanField(default=False)
    inspector_approval = models.BooleanField(default=False)
    amount = models.IntegerField()
    tx_hash = models.CharField(max_length=255, blank=True, null=True)
    transfer_tx_hash = models.CharField(max_length=255, blank=True, null=True)
 
    def __str__(self):
        return f'Buyer:{self.sender}'
    

class Property(BaseModel):
    class Meta:
        ordering = ("-created_at",)

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_property')
    account = models.CharField(max_length=255)
    private = models.CharField(max_length=125, blank=True, default='')
    value = models.IntegerField()
    gas = models.CharField(max_length=50)
    gas_price = models.CharField(max_length=50)
    status = models.BooleanField(default=False)

    def __str__(self):
        return f'Account Detail:{self.account}'


class Transfer(BaseModel):
    class Meta:
        ordering = ("-created_at",)

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_transfer')
    account_from = models.CharField(max_length=255)
    account_to = models.CharField(max_length=255)
    private = models.CharField(max_length=125, blank=True, default='')
    value = models.IntegerField()
    gas = models.CharField(max_length=50)
    gas_price = models.CharField(max_length=50)
    status = models.BooleanField(default=False)

    def __str__(self):
        return f'Account Detail:{self.account_from}'


class LandTransferHistory(BaseModel):
    class Meta:
        ordering = ("-created_at",)

    land = models.ForeignKey(
        Land,
        on_delete=models.CASCADE,
        related_name='transfer_history'
    )
    previous_owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='outgoing_land_transfers'
    )
    new_owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='incoming_land_transfers'
    )
    transaction_hash = models.CharField(max_length=255, unique=True)
    contract_address = models.CharField(max_length=255)

    def __str__(self):
        return f'{self.land.address}: {self.previous_owner} -> {self.new_owner}'


# ============================================================
# GOVERNMENT LAND RECORD MODULE
# ============================================================

class GovernmentLandParcel(BaseModel):
    """
    Government cadastral/revenue parcel identity.

    This is intentionally separate from the existing Land model so that
    government parcels can exist independently of marketplace/application
    records.
    """

    STATUS_CHOICES = (
        ("active", "Active"),
        ("blocked", "Blocked"),
        ("disputed", "Disputed"),
        ("transferred", "Transferred"),
        ("inactive", "Inactive"),
    )

    official_parcel_no = models.CharField(
        max_length=150,
        unique=True
    )

    administrative_area = models.ForeignKey(
        "AdministrativeArea",
        on_delete=models.PROTECT,
        related_name="government_land_parcels"
    )

    khasra_no = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    khata_no = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    khatoni_no = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    land_type = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    area = models.DecimalField(
        max_digits=18,
        decimal_places=4,
        null=True,
        blank=True
    )

    area_unit = models.CharField(
        max_length=50,
        blank=True,
        default=""
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="active"
    )

    government_verified = models.BooleanField(
        default=False
    )

    verification_date = models.DateTimeField(
        null=True,
        blank=True
    )

    application_land = models.OneToOneField(
        Land,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="government_parcel"
    )

    source = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    source_version = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    remarks = models.TextField(
        blank=True,
        default=""
    )

    class Meta:
        ordering = ("-pk",)

    def __str__(self):
        return self.official_parcel_no


class OfficialLandRecord(BaseModel):
    """
    Government-maintained official land record linked with
    the existing Land record.
    """

    STATUS_CHOICES = (
        ("active", "Active"),
        ("blocked", "Blocked"),
        ("disputed", "Disputed"),
        ("transferred", "Transferred"),
    )

    land = models.OneToOneField(
        Land,
        on_delete=models.CASCADE,
        related_name="official_record"
    )

    administrative_area = models.ForeignKey(
        "AdministrativeArea",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="official_land_records",
    )

    official_record_no = models.CharField(
        max_length=100,
        unique=True
    )

    khasra_no = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    khata_no = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    khatoni_no = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    mouza = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    tehsil = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    district = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    province = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    land_type = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="active"
    )

    government_verified = models.BooleanField(
        default=False
    )

    verification_date = models.DateTimeField(
        null=True,
        blank=True
    )

    remarks = models.TextField(
        blank=True,
        default=""
    )

    # Provenance for records entered through the government workflow.
    source_reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    evidence_document = models.FileField(
        upload_to="official_land_evidence/",
        blank=True,
    )

    def __str__(self):
        return self.official_record_no


class OfficialLandRecordAuditLog(BaseModel):
    """Application-level immutable audit history for official land records."""

    ACTION_CHOICES = (
        ("created", "Created"),
        ("verified", "Verified"),
        ("updated", "Updated"),
        ("status_changed", "Status Changed"),
    )

    record = models.ForeignKey(
        OfficialLandRecord,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )

    action = models.CharField(
        max_length=30,
        choices=ACTION_CHOICES,
    )

    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="official_land_record_audit_actions",
    )

    reason = models.TextField()

    previous_status = models.CharField(
        max_length=30,
        blank=True,
        default="",
    )

    new_status = models.CharField(
        max_length=30,
        blank=True,
        default="",
    )

    source_reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    evidence_sha256 = models.CharField(
        max_length=64,
        blank=True,
        default="",
    )

    class Meta:
        ordering = ("-created_at", "-pk")

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError(
                "OfficialLandRecordAuditLog entries are immutable."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(
            "OfficialLandRecordAuditLog entries cannot be deleted."
        )

    def __str__(self):
        return "{} - {}".format(
            self.record.official_record_no,
            self.action,
        )


# ============================================================
# PAKISTAN-WIDE ADMINISTRATIVE / REVENUE HIERARCHY
# ============================================================

class AdministrativeArea(BaseModel):
    """
    Pakistan-wide hierarchical administrative and revenue area.

    Examples:
        Pakistan
        Punjab
        Lahore Division
        Lahore District
        Lahore Tehsil
        Revenue Estate / Mauza

    The parent relationship allows different administrative
    structures and terminology to coexist across Pakistan.
    """

    AREA_TYPE_CHOICES = (
        ("country", "Country"),
        ("territory", "Territory"),
        ("province", "Province"),
        ("region", "Region"),
        ("division", "Division"),
        ("district", "District"),
        ("tehsil", "Tehsil"),
        ("taluka", "Taluka"),
        ("subdivision", "Subdivision"),
        ("mauza", "Mauza"),
        ("deh", "Deh"),
        ("revenue_estate", "Revenue Estate"),
    )

    name = models.CharField(
        max_length=255
    )

    code = models.CharField(
        max_length=100,
        unique=True
    )

    area_type = models.CharField(
        max_length=30,
        choices=AREA_TYPE_CHOICES
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children"
    )

    is_active = models.BooleanField(
        default=True
    )

    source = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    source_version = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    class Meta:
        ordering = ("area_type", "name")
        constraints = [
            models.UniqueConstraint(
                fields=["parent", "name", "area_type"],
                name="unique_admin_area_under_parent",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.area_type})"


class GovernmentParcelOwnership(BaseModel):
    """
    Government cadastral ownership record for a land parcel.

    This is intentionally separate from the existing application-level
    Land ownership so that official ownership can support multiple owners,
    historical ownership, and owners without application accounts.
    """

    OWNERSHIP_TYPE_CHOICES = (
        ("individual", "Individual"),
        ("joint", "Joint"),
        ("company", "Company"),
        ("government", "Government"),
        ("trust", "Trust"),
        ("inheritance", "Inheritance"),
        ("other", "Other"),
    )

    parcel = models.ForeignKey(
        GovernmentLandParcel,
        on_delete=models.CASCADE,
        related_name="ownership_records"
    )

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="government_ownership_records"
    )

    owner_name = models.CharField(
        max_length=255
    )

    owner_cnic = models.CharField(
        max_length=13,
        blank=True,
        default=""
    )

    ownership_type = models.CharField(
        max_length=30,
        choices=OWNERSHIP_TYPE_CHOICES,
        default="individual"
    )

    share_percentage = models.DecimalField(
        max_digits=7,
        decimal_places=4,
        null=True,
        blank=True
    )

    is_current = models.BooleanField(
        default=True
    )

    valid_from = models.DateField(
        null=True,
        blank=True
    )

    valid_until = models.DateField(
        null=True,
        blank=True
    )

    government_verified = models.BooleanField(
        default=False
    )

    verification_date = models.DateTimeField(
        null=True,
        blank=True
    )

    source = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    source_version = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    remarks = models.TextField(
        blank=True,
        default=""
    )

    class Meta:
        ordering = ("-is_current", "-pk")
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(share_percentage__isnull=True)
                    | (
                        models.Q(share_percentage__gte=0)
                        & models.Q(share_percentage__lte=100)
                    )
                ),
                name="gov_ownership_share_0_100",
            ),
            models.CheckConstraint(
                check=(
                    models.Q(valid_from__isnull=True)
                    | models.Q(valid_until__isnull=True)
                    | models.Q(
                        valid_until__gte=models.F("valid_from")
                    )
                ),
                name="gov_ownership_valid_dates",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if self.share_percentage is not None:
            if not (0 <= self.share_percentage <= 100):
                errors["share_percentage"] = (
                    "Ownership share percentage 0 se 100 ke darmiyan honi chahiye."
                )

        if (
            self.valid_from is not None
            and self.valid_until is not None
            and self.valid_until < self.valid_from
        ):
            errors["valid_until"] = (
                "Valid-until date, valid-from date se pehle nahi ho sakti."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.owner_name} - {self.parcel.official_parcel_no}"


class FardRequest(BaseModel):
    """
    Citizen request for issuance of Fard.
    """

    STATUS_CHOICES = (
        ("pending", "Pending"),
        ("under_review", "Under Review"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("issued", "Issued"),
    )

    applicant = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="fard_requests"
    )

    land = models.ForeignKey(
        Land,
        on_delete=models.CASCADE,
        related_name="fard_requests"
    )

    request_no = models.CharField(
        max_length=100,
        unique=True
    )

    purpose = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="pending"
    )

    government_remarks = models.TextField(
        blank=True,
        default=""
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    def __str__(self):
        return self.request_no


class Fard(BaseModel):
    """
    Issued Fard / ownership record.
    """

    fard_no = models.CharField(
        max_length=100,
        unique=True
    )

    request = models.OneToOneField(
        FardRequest,
        on_delete=models.CASCADE,
        related_name="issued_fard"
    )

    land = models.ForeignKey(
        Land,
        on_delete=models.CASCADE,
        related_name="fards"
    )

    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="fards"
    )

    issue_date = models.DateTimeField(
        auto_now_add=True
    )

    valid_until = models.DateTimeField(
        null=True,
        blank=True
    )

    blockchain_tx_hash = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    document = models.FileField(
        upload_to="fard/",
        blank=True,
        null=True
    )

    is_verified = models.BooleanField(
        default=False
    )

    # Fard revocation / audit information.
    is_revoked = models.BooleanField(
        default=False
    )

    revoked_at = models.DateTimeField(
        null=True,
        blank=True
    )

    revoked_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="revoked_fards"
    )

    revocation_reason = models.TextField(
        blank=True,
        default=""
    )

    revocation_tx_hash = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    remarks = models.TextField(
        blank=True,
        default=""
    )

    def __str__(self):
        return self.fard_no



class GovernmentParcelAuditLog(BaseModel):
    """
    Immutable audit record for important Government Land Parcel lifecycle
    actions.

    Audit records are append-only and cannot be modified or deleted through
    the application.
    """

    ACTION_CHOICES = (
        ("created", "Created"),
        ("updated", "Updated"),
        ("verified", "Verified"),
        ("blocked", "Blocked"),
        ("unblocked", "Unblocked"),
        ("disputed", "Disputed"),
        ("transferred", "Transferred"),
    )

    parcel = models.ForeignKey(
        GovernmentLandParcel,
        on_delete=models.PROTECT,
        related_name="audit_logs"
    )

    action = models.CharField(
        max_length=30,
        choices=ACTION_CHOICES
    )

    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="government_parcel_audit_actions"
    )

    reason = models.TextField(
        blank=True,
        default=""
    )

    blockchain_tx_hash = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    notes = models.TextField(
        blank=True,
        default=""
    )

    def save(self, *args, **kwargs):
        # Audit records are append-only.
        # Creation is allowed, but existing records cannot be modified.
        if self.pk:
            raise ValueError(
                "GovernmentParcelAuditLog records are immutable and cannot be modified."
            )

        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # Audit records must never be deleted through the application.
        raise ValueError(
            "GovernmentParcelAuditLog records are immutable and cannot be deleted."
        )

    def __str__(self):
        return f"{self.parcel.official_parcel_no} - {self.action}"

class FardAuditLog(BaseModel):
    """
    Immutable-style audit record for important Fard lifecycle actions.

    This stores the local government audit trail. Blockchain transaction
    hashes are retained when an action is recorded on-chain.
    """

    ACTION_CHOICES = (
        ("issued", "Issued"),
        ("verified", "Verified"),
        ("revoked", "Revoked"),
    )

    fard = models.ForeignKey(
        Fard,
        on_delete=models.CASCADE,
        related_name="audit_logs"
    )

    action = models.CharField(
        max_length=30,
        choices=ACTION_CHOICES
    )

    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fard_audit_actions"
    )

    reason = models.TextField(
        blank=True,
        default=""
    )

    blockchain_tx_hash = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    document_hash = models.CharField(
        max_length=128,
        blank=True,
        default=""
    )

    notes = models.TextField(
        blank=True,
        default=""
    )

    def save(self, *args, **kwargs):
        # Audit records are append-only.
        # Creation is allowed, but existing records cannot be modified.
        if self.pk:
            raise ValueError(
                "FardAuditLog records are immutable and cannot be modified."
            )

        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # Audit records must never be deleted through the application.
        raise ValueError(
            "FardAuditLog records are immutable and cannot be deleted."
        )

    def __str__(self):
        return f"{self.fard.fard_no} - {self.action}"

# ============================================================
# GOVERNMENT APPROVAL WORKFLOW
# ============================================================

class GovernmentWorkflowCase(BaseModel):
    """
    Tracks one government review workflow for an existing citizen Land.
    This is an application workflow, not proof of official ownership.
    """

    STAGE_CHOICES = (
        ("patwari", "Patwari Review"),
        ("kanungo", "Kanungo Review"),
        ("tehsildar", "Tehsildar Review"),
        ("registrar", "Land Registrar Review"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("returned_to_citizen", "Returned to Citizen"),
    )

    STATUS_CHOICES = (
        ("in_review", "In Review"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("returned", "Returned for Correction"),
    )

    land = models.OneToOneField(
        "Land",
        on_delete=models.CASCADE,
        related_name="government_workflow",
    )

    # Jurisdiction for this government application is stored explicitly.
    # It must not be inferred from the citizen's free-text address.
    administrative_area = models.ForeignKey(
        "AdministrativeArea",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="government_workflow_cases",
    )

    # A proposed area is not trusted until authorized staff confirm it.
    administrative_area_confirmed = models.BooleanField(default=False)

    application_no = models.CharField(
        max_length=80,
        unique=True,
    )

    stage = models.CharField(
        max_length=30,
        choices=STAGE_CHOICES,
        default="patwari",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="in_review",
    )

    submitted_by = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        related_name="submitted_government_workflows",
    )

    assigned_to = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_government_workflows",
    )

    citizen_remarks = models.TextField(blank=True, default="")
    official_remarks = models.TextField(blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    blockchain_tx_hash = models.CharField(max_length=100, blank=True, default="")

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["stage", "status"]),
            models.Index(fields=["assigned_to", "status"]),
        ]

    def __str__(self):
        return f"{self.application_no} - {self.get_stage_display()}"


class GovernmentWorkflowEvent(models.Model):
    """
    Append-only decision history for a government workflow case.
    Application code should create events rather than rewrite past decisions.
    """

    ACTION_CHOICES = (
        ("submitted", "Submitted"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("returned", "Returned for Correction"),
        ("reassigned", "Reassigned"),
        ("note", "Official Note"),
        ("area_confirmed", "Administrative Area Confirmed"),
    )

    workflow = models.ForeignKey(
        GovernmentWorkflowCase,
        on_delete=models.CASCADE,
        related_name="events",
    )

    actor = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        related_name="government_workflow_events",
    )

    actor_role = models.CharField(max_length=80)
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    from_stage = models.CharField(max_length=30, blank=True, default="")
    to_stage = models.CharField(max_length=30, blank=True, default="")
    remarks = models.TextField(blank=True, default="")
    blockchain_tx_hash = models.CharField(max_length=100, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        indexes = [
            models.Index(fields=["workflow", "created_at"]),
        ]

    def __str__(self):
        return f"{self.workflow.application_no}: {self.action}"


# ============================================================
# COURT CASES AND ORDERS
# ============================================================

class LandCourtCase(BaseModel):
    """
    Court-case metadata associated with an existing land or government parcel.
    Enter only case details supported by an actual source/document.
    """

    STATUS_CHOICES = (
        ("pending", "Pending"),
        ("active", "Active"),
        ("stayed", "Stay Order in Effect"),
        ("decided", "Decided"),
        ("closed", "Closed"),
        ("appealed", "Appealed"),
    )

    case_number = models.CharField(max_length=150, unique=True)
    court_name = models.CharField(max_length=255)

    land = models.ForeignKey(
        "Land",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="court_cases",
    )

    parcel = models.ForeignKey(
        "GovernmentLandParcel",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="court_cases",
    )

    case_type = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
    )
    filed_date = models.DateField(null=True, blank=True)
    legal_hold = models.BooleanField(
        default=False,
        help_text="Record that a verified legal restriction is in effect.",
    )
    source_reference = models.CharField(max_length=255, blank=True, default="")
    order_summary = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")

    created_by = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        related_name="created_land_court_cases",
    )

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(land__isnull=False)
                    | models.Q(parcel__isnull=False)
                ),
                name="court_case_requires_land_or_parcel",
            ),
        ]

    def __str__(self):
        return f"{self.case_number} - {self.court_name}"


class LandCourtOrder(BaseModel):
    """
    Court order metadata. A recorded order must be verified before it is
    relied on to restrict transfers or other land actions.
    """

    ORDER_TYPE_CHOICES = (
        ("stay", "Stay Order"),
        ("injunction", "Injunction"),
        ("attachment", "Attachment"),
        ("final", "Final Order"),
        ("release", "Release of Restriction"),
        ("other", "Other"),
    )

    STATUS_CHOICES = (
        ("active", "Active"),
        ("superseded", "Superseded"),
        ("vacated", "Vacated"),
        ("expired", "Expired"),
    )

    court_case = models.ForeignKey(
        LandCourtCase,
        on_delete=models.PROTECT,
        related_name="orders",
    )

    order_number = models.CharField(max_length=150)
    order_type = models.CharField(
        max_length=20,
        choices=ORDER_TYPE_CHOICES,
        default="other",
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="active",
    )
    issued_date = models.DateField(null=True, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_until = models.DateField(null=True, blank=True)
    blocks_transfer = models.BooleanField(default=True)
    source_reference = models.CharField(max_length=255, blank=True, default="")
    document = models.FileField(
        upload_to="court/orders/",
        blank=True,
        null=True,
    )
    notes = models.TextField(blank=True, default="")

    # Verification is a recorded decision by an authorized officer.
    # It does not by itself prove the authenticity of the source document.
    is_verified = models.BooleanField(
        default=False,
        help_text="True only after an authorized officer verifies the order.",
    )
    verified_by = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="verified_land_court_orders",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Reference used to confirm the order with its official source.",
    )

    recorded_by = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        related_name="recorded_land_court_orders",
    )

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["court_case", "order_number"],
                name="unique_order_number_per_court_case",
            ),
        ]

    def __str__(self):
        return f"{self.court_case.case_number} / {self.order_number}"


class LandCourtOrderAuditLog(BaseModel):
    """
    Append-only application audit trail for court-order actions.
    These records must not be edited or deleted through the application.
    """

    ACTION_CHOICES = (
        ("recorded", "Recorded"),
        ("verified", "Verified"),
        ("verification_failed", "Verification Failed"),
        ("status_changed", "Status Changed"),
        ("restriction_changed", "Restriction Changed"),
    )

    court_order = models.ForeignKey(
        LandCourtOrder,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    performed_by = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="land_court_order_audit_actions",
    )
    reason = models.TextField(blank=True, default="")
    source_reference = models.CharField(max_length=255, blank=True, default="")
    document_sha256 = models.CharField(max_length=64, blank=True, default="")
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("created_at", "pk")

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError(
                "LandCourtOrderAuditLog records are immutable."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(
            "LandCourtOrderAuditLog records cannot be deleted."
        )

    def __str__(self):
        return f"Court order {self.court_order_id}: {self.action}"


# ============================================================
# GOVERNMENT STAFF JURISDICTION ASSIGNMENTS
# ============================================================

class GovernmentStaffAssignment(BaseModel):
    """
    Link a government employee to an explicit role and
    administrative jurisdiction.
    """

    ROLE_CHOICES = (
        ("Patwari", "Patwari"),
        ("Kanungo", "Kanungo"),
        ("Tehsildar", "Tehsildar"),
        ("Government Officer", "Government Officer"),
        ("Land Registrar", "Land Registrar"),
        ("Inspector", "Inspector"),
        ("Fard Officer", "Fard Officer"),
        ("Auditor", "Auditor"),
        ("Judge", "Judge"),
    )

    user = models.ForeignKey(
        "User",
        on_delete=models.CASCADE,
        related_name="government_area_assignments",
    )

    administrative_area = models.ForeignKey(
        "AdministrativeArea",
        on_delete=models.PROTECT,
        related_name="government_staff_assignments",
    )

    role = models.CharField(
        max_length=80,
        choices=ROLE_CHOICES,
    )

    is_active = models.BooleanField(default=True)

    assigned_by = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="government_assignments_created",
    )

    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = (
            "role",
            "administrative_area__name",
            "user__username",
        )
        constraints = [
            models.UniqueConstraint(
                fields=("user", "administrative_area", "role"),
                name="unique_gov_staff_area_role",
            ),
        ]
        indexes = [
            models.Index(
                fields=("user", "role", "is_active"),
                name="gov_assign_user_role_idx",
            ),
            models.Index(
                fields=("administrative_area", "role", "is_active"),
                name="gov_assign_area_role_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.user.username} - {self.role} - "
            f"{self.administrative_area}"
        )


# ============================================================
# IDENTITY VERIFICATION FOR LAND TRANSFERS
# ============================================================

class IdentityVerification(BaseModel):
    """
    Track identity verification for a land-transfer participant.

    Store provider references and verification status only.
    Never store raw fingerprint images or biometric templates.
    """

    STATUS_CHOICES = (
        ("pending", "Pending"),
        ("verified", "Verified"),
        ("failed", "Failed"),
        ("expired", "Expired"),
    )

    ROLE_CHOICES = (
        ("buyer", "Buyer"),
        ("seller", "Seller"),
    )

    FEE_STATUS_CHOICES = (
        ("unpaid", "Unpaid"),
        ("pending", "Payment Pending"),
        ("paid", "Paid"),
        ("failed", "Payment Failed"),
        ("refunded", "Refunded"),
    )

    user = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        related_name="identity_verifications",
    )

    transfer_request = models.ForeignKey(
        "Request",
        on_delete=models.PROTECT,
        related_name="identity_verifications",
    )

    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES,
    )

    cnic_status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default="pending",
    )

    biometric_status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default="pending",
    )

    fee_amount = models.PositiveSmallIntegerField(
        default=50,
    )

    fee_status = models.CharField(
        max_length=10,
        choices=FEE_STATUS_CHOICES,
        default="unpaid",
    )

    fee_payment_reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    identity_provider_reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    consent_recorded_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    expires_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("transfer_request", "user", "role"),
                name="unique_transfer_identity_role",
            ),
            models.CheckConstraint(
                check=models.Q(fee_amount__in=(50, 100)),
                name="identity_fee_50_or_100",
            ),
        ]
        indexes = [
            models.Index(
                fields=("user", "cnic_status", "biometric_status"),
                name="identity_user_status_idx",
            ),
            models.Index(
                fields=("transfer_request", "fee_status"),
                name="identity_transfer_fee_idx",
            ),
        ]

    def clean(self):
        super().clean()

        if self.fee_amount not in (50, 100):
            raise ValidationError({
                "fee_amount": "Identity verification fee must be 50 or 100 PKR."
            })

        if self.transfer_request_id and self.user_id and self.role:
            transfer_request = self.transfer_request

            if self.role == "buyer":
                if transfer_request.sender_id != self.user_id:
                    raise ValidationError({
                        "user": "The buyer must match the transfer request sender."
                    })

            elif self.role == "seller":
                if transfer_request.land.user_id != self.user_id:
                    raise ValidationError({
                        "user": "The seller must own the land in this transfer request."
                    })

    @property
    def is_identity_verified(self):
        """
        Status helper only. Transfer views must also validate the
        request participants, expiry, and confirmed fee payment.
        """
        return (
            self.cnic_status == "verified"
            and self.biometric_status == "verified"
            and self.fee_status == "paid"
            and bool(self.identity_provider_reference)
            and self.verified_at is not None
            and (
                self.expires_at is None
                or self.expires_at > timezone.now()
            )
        )

    def __str__(self):
        return (
            f"{self.user.username} - {self.role} - "
            f"transfer request {self.transfer_request_id}"
        )


# ============================================================
# FBR TAX MODULE (MOCK)
# ============================================================

class ValuationRate(BaseModel):
    """FBR / DC valuation table: rate per marla for an area."""
    PROPERTY_TYPES = [
        ("residential", "Residential"),
        ("commercial", "Commercial"),
        ("agricultural", "Agricultural"),
    ]

    city = models.CharField(max_length=100, default="Rawalpindi")
    area_name = models.CharField(max_length=150)
    property_type = models.CharField(
        max_length=20, choices=PROPERTY_TYPES, default="residential"
    )
    rate_per_marla = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    effective_from = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("city", "area_name", "-effective_from")

    def __str__(self):
        return f"{self.area_name} ({self.property_type}): {self.rate_per_marla}/marla"


class TaxRateConfig(BaseModel):
    """Editable tax percentages. Latest active effective_from is used."""
    name = models.CharField(max_length=100, default="Demo rates")
    stamp_duty_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("1.00"))
    cvt_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("2.00"))
    seller_advance_tax_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("3.00"))
    buyer_advance_tax_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("2.00"))
    registration_fee_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("1.00"))
    effective_from = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("-effective_from",)

    def __str__(self):
        return f"{self.name} (from {self.effective_from})"


class TaxAssessment(BaseModel):
    request = models.OneToOneField(
        "Request", on_delete=models.CASCADE, related_name="tax_assessment"
    )
    land = models.ForeignKey(Land, on_delete=models.CASCADE, related_name="tax_assessments")
    declared_value = models.DecimalField(max_digits=16, decimal_places=2)
    fbr_value = models.DecimalField(max_digits=16, decimal_places=2)
    assessed_value = models.DecimalField(max_digits=16, decimal_places=2)
    stamp_duty = models.DecimalField(max_digits=14, decimal_places=2)
    cvt = models.DecimalField(max_digits=14, decimal_places=2)
    seller_advance_tax = models.DecimalField(max_digits=14, decimal_places=2)
    buyer_advance_tax = models.DecimalField(max_digits=14, decimal_places=2)
    registration_fee = models.DecimalField(max_digits=14, decimal_places=2)
    total_seller_tax = models.DecimalField(max_digits=14, decimal_places=2)
    total_buyer_tax = models.DecimalField(max_digits=14, decimal_places=2)
    undervalued = models.BooleanField(default=False)
    psid = models.CharField(max_length=20, unique=True)
    paid = models.BooleanField(default=False)
    paid_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Tax {self.psid} for request {self.request_id}"


class TaxAssessmentAuditLog(BaseModel):
    """Append-only history of tax assessment creation and demo payment events."""

    ACTION_CHOICES = (
        ("created", "Created"),
        ("paid", "Paid"),
    )

    assessment = models.ForeignKey(
        TaxAssessment,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )
    land = models.ForeignKey(
        Land,
        on_delete=models.PROTECT,
        related_name="tax_assessment_audit_logs",
    )
    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tax_assessment_audit_actions",
    )
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    reason = models.TextField(blank=True, default="")
    psid_snapshot = models.CharField(max_length=20)

    previous_paid = models.BooleanField(default=False)
    new_paid = models.BooleanField(default=False)
    paid_at_snapshot = models.DateTimeField(null=True, blank=True)

    snapshot_declared_value = models.DecimalField(max_digits=16, decimal_places=2)
    snapshot_fbr_value = models.DecimalField(max_digits=16, decimal_places=2)
    snapshot_assessed_value = models.DecimalField(max_digits=16, decimal_places=2)
    snapshot_stamp_duty = models.DecimalField(max_digits=14, decimal_places=2)
    snapshot_cvt = models.DecimalField(max_digits=14, decimal_places=2)
    snapshot_seller_advance_tax = models.DecimalField(max_digits=14, decimal_places=2)
    snapshot_buyer_advance_tax = models.DecimalField(max_digits=14, decimal_places=2)
    snapshot_registration_fee = models.DecimalField(max_digits=14, decimal_places=2)
    snapshot_total_seller_tax = models.DecimalField(max_digits=14, decimal_places=2)
    snapshot_total_buyer_tax = models.DecimalField(max_digits=14, decimal_places=2)
    snapshot_undervalued = models.BooleanField(default=False)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self):
        return f"{self.psid_snapshot} - {self.action}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("TaxAssessmentAuditLog entries are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("TaxAssessmentAuditLog entries cannot be deleted.")


class BankOfficerAssignment(BaseModel):
    """Admin-managed bank affiliation for bank officers."""

    user = models.ForeignKey(
        "User",
        on_delete=models.CASCADE,
        related_name="bank_assignments",
    )
    bank_name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bank_assignments_created",
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("bank_name", "user__username")
        constraints = [
            models.UniqueConstraint(
                fields=("user",),
                condition=models.Q(is_active=True),
                name="bank_officer_one_active",
            ),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.bank_name}"


class Mortgage(BaseModel):
    STATUS = [("active", "Active"), ("released", "Released")]

    land = models.ForeignKey(Land, on_delete=models.CASCADE, related_name="mortgages")
    bank_name = models.CharField(max_length=100)
    loan_amount = models.DecimalField(max_digits=16, decimal_places=2)
    status = models.CharField(max_length=10, choices=STATUS, default="active")
    created_by = models.ForeignKey(
        "User", on_delete=models.SET_NULL, null=True, related_name="mortgages_created")
    released_by = models.ForeignKey(
        "User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="mortgages_released")
    released_at = models.DateTimeField(null=True, blank=True)
    noc_number = models.CharField(max_length=40, blank=True, default="")

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["land"],
                condition=models.Q(status="active"),
                name="one_active_mortgage_per_land",
            ),
        ]

    def __str__(self):
        return f"{self.bank_name} on land {self.land_id} ({self.status})"


class MortgageAuditLog(BaseModel):
    """Immutable audit history for bank mortgage and blockchain operations."""

    ACTION_CHOICES = (
        ("created", "Created"),
        ("released", "Released"),
    )

    BLOCKCHAIN_ACTION_CHOICES = (
        ("freeze", "Freeze"),
        ("unfreeze", "Unfreeze"),
    )

    mortgage = models.ForeignKey(
        Mortgage,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )
    land = models.ForeignKey(
        Land,
        on_delete=models.PROTECT,
        related_name="mortgage_audit_logs",
    )
    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mortgage_audit_actions",
    )

    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    reason = models.TextField(blank=True, default="")

    bank_name_snapshot = models.CharField(max_length=100)
    loan_amount_snapshot = models.DecimalField(
        max_digits=16,
        decimal_places=2,
    )

    previous_status = models.CharField(max_length=10, blank=True, default="")
    new_status = models.CharField(max_length=10, blank=True, default="")

    noc_number_snapshot = models.CharField(max_length=40, blank=True, default="")
    released_at_snapshot = models.DateTimeField(null=True, blank=True)

    blockchain_action = models.CharField(
        max_length=10,
        choices=BLOCKCHAIN_ACTION_CHOICES,
    )
    # True = successful/already in desired state
    # False = failed
    # None = skipped/not applicable
    blockchain_result = models.BooleanField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self):
        return f"Mortgage audit {self.mortgage_id} - {self.action}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("MortgageAuditLog entries are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("MortgageAuditLog entries cannot be deleted.")


class FbrClearance(BaseModel):
    STATUS = [("clear", "Clear"), ("flagged", "Dues pending")]

    land = models.OneToOneField(Land, on_delete=models.CASCADE, related_name="fbr_clearance")
    status = models.CharField(max_length=10, choices=STATUS, default="flagged")
    dues_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    remarks = models.CharField(max_length=255, blank=True, default="")
    reviewed_by = models.ForeignKey("User", on_delete=models.SET_NULL, null=True, related_name="fbr_reviews")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"FBR {self.status} for land {self.land_id}"




class FbrClearanceAuditLog(BaseModel):
    """Immutable snapshots of FBR clearance reviews and transfer resets."""

    ACTION_CHOICES = (
        ("created", "Created"),
        ("updated", "Updated"),
        ("reset_after_transfer", "Reset After Transfer"),
    )

    land = models.ForeignKey(
        Land,
        on_delete=models.PROTECT,
        related_name="fbr_clearance_audit_logs",
    )
    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fbr_clearance_audit_actions",
    )

    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    reason = models.TextField(blank=True, default="")

    previous_status = models.CharField(max_length=10, blank=True, default="")
    new_status = models.CharField(max_length=10, blank=True, default="")

    previous_dues_amount = models.DecimalField(
        max_digits=16, decimal_places=2, default=0
    )
    new_dues_amount = models.DecimalField(
        max_digits=16, decimal_places=2, default=0
    )

    previous_remarks = models.CharField(max_length=255, blank=True, default="")
    new_remarks = models.CharField(max_length=255, blank=True, default="")

    previous_reviewed_by_username = models.CharField(
        max_length=150, blank=True, default=""
    )
    new_reviewed_by_username = models.CharField(
        max_length=150, blank=True, default=""
    )

    previous_reviewed_at = models.DateTimeField(null=True, blank=True)
    new_reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self):
        return f"FBR audit land {self.land_id} - {self.action}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("FbrClearanceAuditLog entries are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("FbrClearanceAuditLog entries cannot be deleted.")


from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=LandTransferHistory)
def reset_fbr_clearance_after_transfer(sender, instance, created, **kwargs):
    if not created:
        return

    with transaction.atomic():
        clearance = (
            FbrClearance.objects.select_for_update()
            .select_related("reviewed_by")
            .filter(land_id=instance.land_id)
            .first()
        )

        if not clearance:
            return

        FbrClearanceAuditLog.objects.create(
            land_id=instance.land_id,
            performed_by=None,
            action="reset_after_transfer",
            reason=(
                "FBR clearance automatically reset after land ownership transfer."
            ),
            previous_status=clearance.status,
            new_status="",
            previous_dues_amount=clearance.dues_amount,
            new_dues_amount=0,
            previous_remarks=clearance.remarks,
            new_remarks="",
            previous_reviewed_by_username=(
                clearance.reviewed_by.username
                if clearance.reviewed_by_id else ""
            ),
            new_reviewed_by_username="",
            previous_reviewed_at=clearance.reviewed_at,
            new_reviewed_at=None,
        )

        clearance.delete()

# ============================================================
# BLOCKCHAIN / DATABASE RECONCILIATION INCIDENTS
# ============================================================

class BlockchainReconciliationIncident(BaseModel):
    """
    Durable evidence of a verified on-chain transfer that could not
    be finalized in the application database.
    """

    STATUS_CHOICES = (
        ("pending", "Pending Review"),
        ("under_review", "Under Review"),
        ("resolved", "Resolved"),
        ("rejected", "Rejected"),
    )

    REASON_CHOICES = (
        ("compliance", "Final Compliance Check Failed"),
        ("identity", "Identity Verification Failed"),
    )

    request = models.ForeignKey(
        "Request",
        on_delete=models.PROTECT,
        related_name="reconciliation_incidents",
    )

    land = models.ForeignKey(
        "Land",
        on_delete=models.PROTECT,
        related_name="reconciliation_incidents",
    )

    previous_owner = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        related_name="reconciliation_incidents_as_previous_owner",
    )

    intended_new_owner = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        related_name="reconciliation_incidents_as_intended_new_owner",
    )

    transaction_hash = models.CharField(
        max_length=66,
        unique=True,
    )

    contract_address = models.CharField(max_length=255)
    chain_id = models.PositiveBigIntegerField()
    block_number = models.PositiveBigIntegerField()
    block_hash = models.CharField(max_length=66, blank=True, default="")

    previous_owner_wallet = models.CharField(max_length=125)
    intended_new_owner_wallet = models.CharField(max_length=125)

    reason_type = models.CharField(
        max_length=20,
        choices=REASON_CHOICES,
    )

    failure_reason = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
    )

    reviewed_by = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blockchain_reconciliation_reviews",
    )

    reviewed_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True, default="")
    resolution_reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = [
            models.Index(
                fields=("status", "created_at"),
                name="bc_recon_status_created_idx",
            ),
            models.Index(
                fields=("land", "status"),
                name="bc_recon_land_status_idx",
            ),
        ]

    def __str__(self):
        return "{} - {} - {}".format(
            self.transaction_hash,
            self.status,
            self.land_id,
        )


class BlockchainReconciliationEvent(BaseModel):
    ACTION_CHOICES = (
        ("created", "Incident Created"),
        ("claimed", "Review Started"),
        ("note", "Review Note Added"),
        ("resolved", "Incident Resolved"),
        ("rejected", "Incident Rejected"),
        ("reopened", "Incident Reopened"),
    )

    incident = models.ForeignKey(
        BlockchainReconciliationIncident,
        on_delete=models.PROTECT,
        related_name="events",
    )

    actor = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="blockchain_reconciliation_events",
    )

    actor_role = models.CharField(max_length=50)

    action = models.CharField(
        max_length=20,
        choices=ACTION_CHOICES,
    )

    previous_status = models.CharField(
        max_length=20,
        blank=True,
        default="",
    )

    new_status = models.CharField(
        max_length=20,
        blank=True,
        default="",
    )

    remarks = models.TextField(blank=True, default="")

    reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    class Meta:
        ordering = ("created_at", "pk")
        indexes = [
            models.Index(
                fields=("incident", "created_at"),
                name="bc_recon_event_incident_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError(
                "Blockchain reconciliation events are immutable."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(
            "Blockchain reconciliation events cannot be deleted."
        )

    def __str__(self):
        return "{} - {}".format(
            self.incident.transaction_hash,
            self.action,
        )


class CentralAlert(BaseModel):
    """
    Central operational and compliance alert visible to System Admin.
    Alert records remain available after resolution or dismissal.
    """

    CATEGORY_CHOICES = (
        ("registration", "New Property Registration"),
        ("mortgage", "Mortgage / Bank Verification"),
        ("fbr", "FBR Clearance"),
        ("court", "Court Restriction / Dispute"),
        ("ownership", "Ownership Verification"),
        ("identity", "Identity Verification"),
        ("workflow", "Government Workflow"),
        ("blockchain", "Blockchain / Reconciliation"),
        ("security", "Security"),
        ("other", "Other"),
    )

    SEVERITY_CHOICES = (
        ("info", "Information"),
        ("warning", "Warning"),
        ("high", "High"),
        ("critical", "Critical"),
    )

    STATUS_CHOICES = (
        ("open", "Open"),
        ("under_review", "Under Review"),
        ("resolved", "Resolved"),
        ("dismissed", "Dismissed"),
    )

    SOURCE_CHOICES = (
        ("system", "System"),
        ("registration", "Property Registration"),
        ("mortgage", "Bank / Mortgage"),
        ("fbr", "FBR"),
        ("court", "Court"),
        ("government", "Government Workflow"),
        ("identity", "Identity Verification"),
        ("blockchain", "Blockchain"),
        ("manual", "Manual"),
    )

    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
        default="other",
        db_index=True,
    )
    severity = models.CharField(
        max_length=10,
        choices=SEVERITY_CHOICES,
        default="warning",
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="open",
        db_index=True,
    )
    source = models.CharField(
        max_length=20,
        choices=SOURCE_CHOICES,
        default="system",
    )

    title = models.CharField(max_length=200)
    description = models.TextField()
    evidence_reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    land = models.ForeignKey(
        "Land",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="central_alerts",
    )
    survey_no_snapshot = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )
    cnic_masked = models.CharField(
        max_length=20,
        blank=True,
        default="",
    )

    source_reference = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )
    deduplication_key = models.CharField(
        max_length=180,
        blank=True,
        default="",
        db_index=True,
    )

    assigned_to = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_central_alerts",
    )
    created_by = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_central_alerts",
    )
    handled_by = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="handled_central_alerts",
    )
    handled_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = [
            models.Index(
                fields=("status", "severity", "created_at"),
                name="central_alert_status_idx",
            ),
            models.Index(
                fields=("category", "created_at"),
                name="central_alert_category_idx",
            ),
            models.Index(
                fields=("land", "status"),
                name="central_alert_land_idx",
            ),
        ]

    def __str__(self):
        return "{} [{}]".format(self.title, self.status)


class CentralAlertEvent(BaseModel):
    """Immutable audit history for every central alert action."""

    ACTION_CHOICES = (
        ("created", "Alert Created"),
        ("assigned", "Reviewer Assigned"),
        ("claimed", "Review Started"),
        ("note", "Review Note Added"),
        ("resolved", "Alert Resolved"),
        ("dismissed", "Alert Dismissed"),
        ("reopened", "Alert Reopened"),
        ("severity_changed", "Severity Changed"),
        ("status_changed", "Status Changed"),
    )

    alert = models.ForeignKey(
        CentralAlert,
        on_delete=models.PROTECT,
        related_name="events",
    )
    actor = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="central_alert_events",
    )
    action = models.CharField(
        max_length=25,
        choices=ACTION_CHOICES,
    )
    previous_status = models.CharField(
        max_length=20,
        blank=True,
        default="",
    )
    new_status = models.CharField(
        max_length=20,
        blank=True,
        default="",
    )
    remarks = models.TextField(blank=True, default="")
    reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    class Meta:
        ordering = ("created_at", "pk")
        indexes = [
            models.Index(
                fields=("alert", "created_at"),
                name="central_alert_event_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError(
                "Central alert events are immutable."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(
            "Central alert events cannot be deleted."
        )

    def __str__(self):
        return "{} - {}".format(self.alert_id, self.action)


# ============================================================
# CITIZEN LAND MAP CORRECTION WORKFLOW
# ============================================================

class LandMapCorrectionRequest(BaseModel):
    """
    Auditable citizen request to correct an existing property's map.

    Original geometry is retained even after approval. The proposed
    geometry becomes the Land geometry only after final approval.
    """

    STATUS_CHOICES = (
        ("pending_patwari", "Pending Patwari Inspection"),
        ("pending_registrar", "Pending Land Registrar Decision"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    )

    land = models.ForeignKey(
        Land,
        on_delete=models.PROTECT,
        related_name="map_correction_requests",
    )

    submitted_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="submitted_map_corrections",
    )

    # Preserve the geometry as it existed when the request was submitted.
    original_geometry = models.JSONField()

    # Proposed citizen-submitted geometry.
    proposed_geometry = models.JSONField()

    reason = models.TextField()

    # Jurisdiction is captured explicitly; never infer it from an address.
    administrative_area = models.ForeignKey(
        "AdministrativeArea",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="land_map_correction_requests",
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="pending_patwari",
    )

    patwari_reviewer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="patwari_map_correction_reviews",
    )

    patwari_recommendation = models.TextField(
        blank=True,
        default="",
    )

    patwari_reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    registrar_reviewer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registrar_map_correction_decisions",
    )

    registrar_decision_remarks = models.TextField(
        blank=True,
        default="",
    )

    registrar_decided_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("land",),
                condition=models.Q(
                    status__in=(
                        "pending_patwari",
                        "pending_registrar",
                    )
                ),
                name="unique_active_land_map_correction",
            ),
        ]
        indexes = [
            models.Index(
                fields=("status", "created_at"),
                name="land_map_correction_status_idx",
            ),
            models.Index(
                fields=("administrative_area", "status"),
                name="land_map_correction_area_idx",
            ),
        ]

    def __str__(self):
        return "Map correction {} - {}".format(
            self.pk,
            self.get_status_display(),
        )


class LandMapAuditLog(BaseModel):
    """
    Immutable history of citizen map edits and approved corrections.
    """

    ACTION_CHOICES = (
        ("direct_edit", "Citizen Direct Map Edit"),
        ("correction_approved", "Government-Approved Map Correction"),
    )

    land = models.ForeignKey(
        Land,
        on_delete=models.PROTECT,
        related_name="map_audit_logs",
    )

    action = models.CharField(
        max_length=30,
        choices=ACTION_CHOICES,
    )

    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="land_map_audit_actions",
    )

    correction_request = models.ForeignKey(
        LandMapCorrectionRequest,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_logs",
    )

    previous_geometry = models.JSONField()
    new_geometry = models.JSONField()

    reason = models.TextField()

    class Meta:
        ordering = ("created_at", "pk")
        indexes = [
            models.Index(
                fields=("land", "created_at"),
                name="land_map_audit_land_date_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError(
                "LandMapAuditLog entries are immutable."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(
            "LandMapAuditLog entries cannot be deleted."
        )

    def __str__(self):
        return "{} - {}".format(self.land_id, self.action)
