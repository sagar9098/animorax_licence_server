from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from django.views.generic import RedirectView

from apps.licensing import buyer, documentation

urlpatterns = [
    path("documents", RedirectView.as_view(pattern_name="documentation", permanent=False)),
    path("documents/", RedirectView.as_view(pattern_name="documentation", permanent=False)),
    path("documentation-animorax", documentation.guide, name="documentation"),
    path("documentation-animorax/", documentation.guide, name="documentation-slash"),
    path("documentation-animorax/<slug:page>", documentation.guide, name="documentation-page"),
    path("documentation-animorax/<slug:page>/", documentation.guide),
    path("", buyer.verify_purchase, name="buyer-verify"),
    path("verify/", buyer.verify_purchase, name="buyer-verify-alias"),
    path("licensing/", include("apps.licensing.portal_urls")),
    path("api/v1/licences/", include("apps.licensing.urls")),
    path("api/v1/admin/licensing/", include("apps.licensing.admin_urls")),
    path("admin/", admin.site.urls),
    path("health/", lambda request: JsonResponse({"status": "ok"}), name="health"),
]
