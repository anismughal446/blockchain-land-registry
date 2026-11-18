from django.contrib import admin
from app import models

# Register your models here.
admin.site.register(models.User)


@admin.register(models.Land)
class LandAdmin(admin.ModelAdmin):
    list_display = ('id','user',"survey_no", 'verfy', 'for_sell', 'contract_id')

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.verfy:
            return (
                "user",
                "area",
                "address",
                "price",
                "survey_no",
                "verfy",
                "for_sell",
                "document",
                "contract_id",
            )
        return ()

    def has_delete_permission(self, request, obj=None):
        if obj and obj.verfy:
            return False
        return super().has_delete_permission(request, obj)
    # fieldsets = (
    #         (None, {
    #             'fields': ('user', 'account', 'private_key')
    #         }),
    #         ('Detail', {
    #             'fields': ('value', 'gas', 'gas_price', 'status')
    #         }),
    #     )

admin.site.register(models.Transfer)
admin.site.register(models.Request)
# admin.site.register(models.Land)



# ============================================================
# GOVERNMENT LAND RECORD ADMIN
# ============================================================

@admin.register(models.OfficialLandRecord)
class OfficialLandRecordAdmin(admin.ModelAdmin):
    list_display = (
        "official_record_no",
        "land",
        "khasra_no",
        "khata_no",
        "district",
        "status",
        "government_verified",
    )

    list_filter = (
        "status",
        "government_verified",
        "province",
        "district",
    )

    search_fields = (
        "official_record_no",
        "khasra_no",
        "khata_no",
        "khatoni_no",
        "mouza",
        "district",
        "land__address",
        "land__survey_no",
        "land__user__username",
        "land__user__cnic",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.FardRequest)
class FardRequestAdmin(admin.ModelAdmin):
    list_display = (
        "request_no",
        "applicant",
        "land",
        "purpose",
        "status",
        "created_at",
        "reviewed_at",
    )

    list_filter = (
        "status",
        "created_at",
    )

    search_fields = (
        "request_no",
        "applicant__username",
        "applicant__cnic",
        "land__address",
        "land__survey_no",
    )


@admin.register(models.Fard)
class FardAdmin(admin.ModelAdmin):
    list_display = (
        "fard_no",
        "owner",
        "land",
        "issue_date",
        "is_verified",
    )

    list_filter = (
        "is_verified",
        "issue_date",
    )

    search_fields = (
        "fard_no",
        "owner__username",
        "owner__cnic",
        "land__address",
        "land__survey_no",
    )

# ============================================================
# FARD AUDIT LOG - READ ONLY
# ============================================================

@admin.register(models.FardAuditLog)
class FardAuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "fard",
        "action",
        "performed_by",
        "created_at",
        "blockchain_tx_hash",
    )

    list_filter = (
        "action",
        "created_at",
    )

    search_fields = (
        "fard__fard_no",
        "performed_by__username",
        "blockchain_tx_hash",
        "document_hash",
        "reason",
    )

    readonly_fields = (
        "fard",
        "action",
        "performed_by",
        "reason",
        "blockchain_tx_hash",
        "document_hash",
        "notes",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False



@admin.register(models.GovernmentLandParcel)
class GovernmentLandParcelAdmin(admin.ModelAdmin):
    list_display = (
        "official_parcel_no",
        "administrative_area",
        "khasra_no",
        "khata_no",
        "khatoni_no",
        "status",
        "government_verified",
    )

    list_filter = (
        "status",
        "government_verified",
        "administrative_area__area_type",
    )

    search_fields = (
        "official_parcel_no",
        "khasra_no",
        "khata_no",
        "khatoni_no",
        "administrative_area__name",
        "administrative_area__code",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.GovernmentParcelOwnership)
class GovernmentParcelOwnershipAdmin(admin.ModelAdmin):
    list_display = (
        "parcel",
        "owner_name",
        "owner_cnic",
        "ownership_type",
        "share_percentage",
        "is_current",
        "government_verified",
    )

    list_filter = (
        "ownership_type",
        "is_current",
        "government_verified",
    )

    search_fields = (
        "parcel__official_parcel_no",
        "parcel__khasra_no",
        "parcel__khata_no",
        "owner_name",
        "owner_cnic",
        "user__username",
        "user__cnic",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.GovernmentParcelAuditLog)
class GovernmentParcelAuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "parcel",
        "action",
        "performed_by",
        "created_at",
        "blockchain_tx_hash",
    )

    list_filter = ("action", "created_at")

    search_fields = (
        "parcel__official_parcel_no",
        "parcel__khasra_no",
        "performed_by__username",
        "blockchain_tx_hash",
        "reason",
    )

    readonly_fields = (
        "parcel",
        "action",
        "performed_by",
        "reason",
        "blockchain_tx_hash",
        "notes",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(models.OfficialLandRecordAuditLog)
class OfficialLandRecordAuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "record",
        "action",
        "performed_by",
        "created_at",
        "source_reference",
    )

    list_filter = ("action", "created_at")

    search_fields = (
        "record__official_record_no",
        "performed_by__username",
        "source_reference",
        "reason",
    )

    readonly_fields = (
        "record",
        "action",
        "performed_by",
        "reason",
        "previous_status",
        "new_status",
        "source_reference",
        "evidence_sha256",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False



# ---- FBR tax module (mock) ----
from app.models import ValuationRate, TaxRateConfig, TaxAssessment


@admin.register(ValuationRate)
class ValuationRateAdmin(admin.ModelAdmin):
    list_display = ("city", "area_name", "property_type", "rate_per_marla", "effective_from", "is_active")
    list_filter = ("city", "property_type", "is_active")
    search_fields = ("area_name",)


@admin.register(TaxRateConfig)
class TaxRateConfigAdmin(admin.ModelAdmin):
    list_display = ("name", "stamp_duty_pct", "cvt_pct", "seller_advance_tax_pct",
                    "buyer_advance_tax_pct", "effective_from", "is_active")


@admin.register(TaxAssessment)
class TaxAssessmentAdmin(admin.ModelAdmin):
    list_display = ("psid", "request", "assessed_value", "total_seller_tax",
                    "total_buyer_tax", "undervalued", "paid")
    list_filter = ("undervalued", "paid")
    readonly_fields = tuple(field.name for field in models.TaxAssessment._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False




@admin.register(models.FbrClearanceAuditLog)
class FbrClearanceAuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "land",
        "action",
        "performed_by",
        "previous_status",
        "new_status",
        "previous_dues_amount",
        "new_dues_amount",
        "created_at",
    )
    list_filter = ("action", "created_at")
    search_fields = (
        "land__survey_no",
        "performed_by__username",
        "previous_reviewed_by_username",
        "new_reviewed_by_username",
        "reason",
    )
    readonly_fields = tuple(
        field.name for field in models.FbrClearanceAuditLog._meta.fields
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(models.TaxAssessmentAuditLog)
class TaxAssessmentAuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "assessment", "action", "performed_by", "psid_snapshot",
        "previous_paid", "new_paid", "created_at",
    )
    list_filter = ("action", "created_at")
    search_fields = (
        "psid_snapshot", "assessment__psid",
        "performed_by__username", "reason",
    )
    readonly_fields = tuple(
        field.name for field in models.TaxAssessmentAuditLog._meta.fields
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ============================================================
@admin.register(models.MortgageAuditLog)
class MortgageAuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "mortgage",
        "land",
        "action",
        "bank_name_snapshot",
        "performed_by",
        "previous_status",
        "new_status",
        "blockchain_action",
        "blockchain_result",
        "created_at",
    )
    list_filter = (
        "action",
        "blockchain_action",
        "blockchain_result",
        "created_at",
    )
    search_fields = (
        "land__survey_no",
        "bank_name_snapshot",
        "performed_by__username",
        "noc_number_snapshot",
        "reason",
    )
    readonly_fields = tuple(
        field.name for field in models.MortgageAuditLog._meta.fields
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# BANK OFFICER ASSIGNMENTS
# ============================================================

@admin.register(models.BankOfficerAssignment)
class BankOfficerAssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "bank_name",
        "is_active",
        "assigned_by",
        "assigned_at",
    )
    list_filter = ("bank_name", "is_active")
    search_fields = ("user__username", "user__cnic", "bank_name")
    readonly_fields = ("assigned_at",)

    def save_model(self, request, obj, form, change):
        if not change and not obj.assigned_by_id:
            obj.assigned_by = request.user
        super().save_model(request, obj, form, change)
