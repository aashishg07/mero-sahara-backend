from django.urls import path

from siteinfo.adapter.views.site_info_viewsets import SiteInfoViewSet

urlpatterns = [
    path(
        "",
        SiteInfoViewSet.as_view({"get": "public_info", "patch": "update_info"}),
        name="site-info",
    ),
    path(
        "logo/",
        SiteInfoViewSet.as_view({"post": "upload_logo"}),
        name="site-info-logo",
    ),
    path(
        "assets/",
        SiteInfoViewSet.as_view({"post": "upload_asset"}),
        name="site-info-assets",
    ),
]
