import time
import psutil
from django.views.decorators.http import require_GET
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.models import Group
from django.db import connection
from django.db.models import Count
from django.views.generic import TemplateView

from app import models


class SystemMonitoringDashboard(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "monitoring/system_dashboard.html"

    def test_func(self):
        return self.request.user.is_superuser

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        try:
            connection.ensure_connection()
            context["database_status"] = "Connected"
            context["database_ok"] = True
        except Exception:
            context["database_status"] = "Unavailable"
            context["database_ok"] = False

        context["total_users"] = models.User.objects.count()
        context["active_users"] = models.User.objects.filter(is_active=True).count()
        context["inactive_users"] = models.User.objects.filter(is_active=False).count()
        context["superusers"] = models.User.objects.filter(is_superuser=True).count()
        context["role_groups"] = Group.objects.annotate(
            user_count=Count("user")
        ).order_by("name")

        context["government_assignments"] = models.GovernmentStaffAssignment.objects.filter(
            is_active=True
        ).count()
        context["bank_assignments"] = models.BankOfficerAssignment.objects.filter(
            is_active=True
        ).count()

        context["total_land"] = models.Land.objects.count()
        context["verified_land"] = models.Land.objects.filter(verfy=True).count()
        context["unverified_land"] = models.Land.objects.filter(verfy=False).count()
        context["transfer_history"] = models.LandTransferHistory.objects.count()
        context["official_records"] = models.OfficialLandRecord.objects.count()
        context["verified_official_records"] = models.OfficialLandRecord.objects.filter(
            government_verified=True
        ).count()
        context["government_parcels"] = models.GovernmentLandParcel.objects.count()
        context["verified_parcels"] = models.GovernmentLandParcel.objects.filter(
            government_verified=True
        ).count()
        context["current_ownerships"] = models.GovernmentParcelOwnership.objects.filter(
            is_current=True
        ).count()

        context["workflow_total"] = models.GovernmentWorkflowCase.objects.count()
        context["workflow_pending"] = models.GovernmentWorkflowCase.objects.filter(
            status="in_review"
        ).count()
        context["workflow_approved"] = models.GovernmentWorkflowCase.objects.filter(
            status="approved"
        ).count()
        context["workflow_rejected"] = models.GovernmentWorkflowCase.objects.filter(
            status="rejected"
        ).count()
        context["workflow_returned"] = models.GovernmentWorkflowCase.objects.filter(
            status="returned"
        ).count()
        context["workflow_events"] = models.GovernmentWorkflowEvent.objects.count()

        context["fard_requests"] = models.FardRequest.objects.count()
        context["fard_pending"] = models.FardRequest.objects.filter(status="pending").count()
        context["fard_under_review"] = models.FardRequest.objects.filter(
            status="under_review"
        ).count()
        context["fards_issued"] = models.Fard.objects.count()
        context["fards_verified"] = models.Fard.objects.filter(is_verified=True).count()
        context["fards_revoked"] = models.Fard.objects.filter(is_revoked=True).count()
        context["fard_audit_logs"] = models.FardAuditLog.objects.count()

        context["court_cases"] = models.LandCourtCase.objects.count()
        context["court_legal_holds"] = models.LandCourtCase.objects.filter(
            legal_hold=True
        ).count()
        context["court_orders"] = models.LandCourtOrder.objects.count()
        context["unverified_court_orders"] = models.LandCourtOrder.objects.filter(
            is_verified=False
        ).count()
        context["court_audit_logs"] = models.LandCourtOrderAuditLog.objects.count()

        context["tax_assessments"] = models.TaxAssessment.objects.count()
        context["tax_paid"] = models.TaxAssessment.objects.filter(paid=True).count()
        context["tax_unpaid"] = models.TaxAssessment.objects.filter(paid=False).count()
        context["mortgages_active"] = models.Mortgage.objects.filter(
            status="active"
        ).count()
        context["mortgages_released"] = models.Mortgage.objects.filter(
            status="released"
        ).count()
        context["fbr_clearances"] = models.FbrClearance.objects.count()
        context["fbr_flagged"] = models.FbrClearance.objects.filter(
            status="flagged"
        ).count()
        context["fbr_clear"] = models.FbrClearance.objects.filter(status="clear").count()

        context["reconciliation_total"] = (
            models.BlockchainReconciliationIncident.objects.count()
        )
        context["reconciliation_pending"] = (
            models.BlockchainReconciliationIncident.objects.filter(status="pending").count()
        )
        context["reconciliation_review"] = (
            models.BlockchainReconciliationIncident.objects.filter(
                status="under_review"
            ).count()
        )
        context["reconciliation_resolved"] = (
            models.BlockchainReconciliationIncident.objects.filter(status="resolved").count()
        )
        context["reconciliation_rejected"] = (
            models.BlockchainReconciliationIncident.objects.filter(status="rejected").count()
        )
        context["reconciliation_events"] = (
            models.BlockchainReconciliationEvent.objects.count()
        )

        context["recent_workflow_events"] = (
            models.GovernmentWorkflowEvent.objects.select_related(
                "actor", "workflow"
            ).order_by("-created_at")[:8]
        )
        context["recent_reconciliation_events"] = (
            models.BlockchainReconciliationEvent.objects.select_related(
                "actor", "incident"
            ).order_by("-created_at")[:8]
        )
        context["recent_fard_audits"] = (
            models.FardAuditLog.objects.select_related(
                "performed_by", "fard"
            ).order_by("-created_at")[:8]
        )
        context["recent_court_audits"] = (
            models.LandCourtOrderAuditLog.objects.select_related(
                "performed_by", "court_order"
            ).order_by("-created_at")[:8]
        )

        # Central alerts: all records remain visible, including resolved
        # and dismissed alerts, so System Admin has a complete operational view.
        context["central_alert_total"] = models.CentralAlert.objects.count()
        context["central_alert_open"] = models.CentralAlert.objects.filter(
            status="open"
        ).count()
        context["central_alert_review"] = models.CentralAlert.objects.filter(
            status="under_review"
        ).count()
        context["central_alert_resolved"] = models.CentralAlert.objects.filter(
            status="resolved"
        ).count()
        context["central_alert_dismissed"] = models.CentralAlert.objects.filter(
            status="dismissed"
        ).count()
        context["central_alert_high"] = models.CentralAlert.objects.filter(
            severity__in=("high", "critical"),
            status__in=("open", "under_review"),
        ).count()
        context["central_alerts"] = (
            models.CentralAlert.objects.select_related(
                "land", "assigned_to", "created_by", "handled_by"
            ).order_by("-created_at", "-pk")
        )
        context["recent_central_alert_events"] = (
            models.CentralAlertEvent.objects.select_related(
                "alert", "actor"
            ).order_by("-created_at", "-pk")[:20]
        )

        context["blockchain_status"] = "Not checked"
        context["blockchain_note"] = (
            "Live blockchain RPC monitoring is not configured yet. "
            "Reconciliation figures represent application database records."
        )

        return context


@login_required
@require_GET
def system_metrics_api(request):
    """Return live, read-only host and database metrics for System Admin."""
    if not request.user.is_superuser:
        return JsonResponse({"error": "Forbidden"}, status=403)

    try:
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        network = psutil.net_io_counters()

        try:
            connection.ensure_connection()
            database_status = "Connected"
        except Exception:
            database_status = "Unavailable"

        payload = {
            "timestamp": time.time(),
            "cpu_percent": psutil.cpu_percent(interval=0.1),
            "cpu_count": psutil.cpu_count() or 0,
            "memory": {
                "percent": memory.percent,
                "used": memory.used,
                "total": memory.total,
                "available": memory.available,
            },
            "disk": {
                "percent": disk.percent,
                "used": disk.used,
                "total": disk.total,
                "free": disk.free,
            },
            "network": {
                "bytes_sent": network.bytes_sent,
                "bytes_recv": network.bytes_recv,
            },
            "uptime_seconds": max(0, int(time.time() - psutil.boot_time())),
            "database_status": database_status,
        }
        return JsonResponse(payload)

    except Exception:
        return JsonResponse(
            {"error": "System metrics are temporarily unavailable."},
            status=503,
        )
