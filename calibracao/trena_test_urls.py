from django.contrib import admin
from django.urls import path
from calibracao.trena_admin import registrar_admin_experimental
from core.urls import urlpatterns as core_urlpatterns

registrar_admin_experimental()
urlpatterns = [path("admin/", admin.site.urls)] + [p for p in core_urlpatterns if str(p.pattern) != "admin/"]
