from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from apps.licensing import buyer, documentation

urlpatterns = [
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
