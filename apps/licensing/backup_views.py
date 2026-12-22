from django import forms
from django.contrib import messages
from django.core.serializers.base import DeserializationError, SerializationError
from django.db import DatabaseError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from .backups import LIMIT, backup_counts, export_backup, inspect_backup, restore_backup
from .exceptions import LicenseError
from .licence_mail import deliver_licence
from .models import LicenceEmailDelivery
from .portal import author_only


class ImportForm(forms.Form):
    backup = forms.FileField(label="Database backup (.json.gz)")
    confirmation = forms.CharField(
        required=False, label="Type RESTORE to import into this clean setup"
    )

    def clean_backup(self):
        value = self.cleaned_data["backup"]
        if value.size > LIMIT:
            raise forms.ValidationError("Backup exceeds 50 MB.")
        return value


@author_only
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def database_backup(request):
    form = ImportForm(request.POST or None, request.FILES or None)
    counts = None
    restored = False
    if request.method == "POST":
        if request.POST.get("action") == "export":
            try:
                data = export_backup()
            except (ValueError, DatabaseError, SerializationError, LicenseError):
                form.add_error(
                    None,
                    "Export failed. Verify author keys, database connectivity and backup size.",
                )
            else:
                response = HttpResponse(data, content_type="application/gzip")
                stamp = timezone.now().strftime("%Y%m%dT%H%M%SZ")
                response["Content-Disposition"] = (
                    f'attachment; filename="animorax-licence-db-{stamp}.json.gz"'
                )
                return response
        elif form.is_valid():
            raw = form.cleaned_data["backup"].read()
            try:
                if request.POST.get("action") == "restore":
                    if form.cleaned_data["confirmation"] != "RESTORE":
                        raise ValueError("Type RESTORE to confirm this import.")
                    counts = restore_backup(raw)
                    # Imported credentials/sessions replace the bootstrap account.
                    request.session.flush()
                    restored = True
                else:
                    counts = backup_counts(inspect_backup(raw))
            except ValueError as error:
                form.add_error(None, str(error))
            except (DatabaseError, DeserializationError, LicenseError):
                form.add_error(
                    None,
                    "Restore failed. No imported changes were committed. Check database/schema compatibility.",
                )
    return render(
        request,
        "licensing/database_backup.html",
        {"form": form, "counts": counts, "restored": restored},
    )


@author_only
@require_POST
def retry_licence_email(request, purchase_id):
    delivery = get_object_or_404(LicenceEmailDelivery, purchase_id=purchase_id)
    accepted = deliver_licence(delivery.pk)
    messages.success(
        request, "Licence email accepted by the mail provider."
    ) if accepted else messages.error(
        request,
        "Email was not sent. Check SMTP configuration; the licence remains saved.",
    )
    return redirect("licensing-portal:mail-status", purchase_id=purchase_id)


@author_only
@require_http_methods(["GET"])
def licence_mail_status(request, purchase_id):
    delivery = get_object_or_404(
        LicenceEmailDelivery.objects.select_related("purchase"), purchase_id=purchase_id
    )
    return render(request, "licensing/mail_status.html", {"delivery": delivery})
