from django.contrib import admin
from django.urls import path
from . import views

app_name = "custos"
urlpatterns = [
    path("", admin.site.admin_view(views.dashboard), name="dashboard"),
    path("relatorios/", admin.site.admin_view(views.relatorio), name="relatorio"),
    path("historico/", admin.site.admin_view(views.historico), name="historico"),
    path("conciliacao/", admin.site.admin_view(views.conciliacao), name="conciliacao"),
    path("operacao/<uuid:pk>/", admin.site.admin_view(views.operacao), name="operacao"),
]

