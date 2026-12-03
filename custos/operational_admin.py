from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError, PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from . import models as m, operational_services as ops
from .admin import SemExclusao, ImutavelAdmin, TarifaAdmin
from .services import autorizar, registrar


@admin.register(m.CategoriaCusto)
class CategoriaAdmin(SemExclusao):
    list_display = ("codigo", "nome", "grupo", "superior", "ativo")
    list_filter = ("grupo", "ativo")
    search_fields = ("nome", "codigo")


@admin.register(m.EquipeCusto)
class EquipeAdmin(SemExclusao):
    search_fields = ("nome",)
    filter_horizontal = ("colaboradores",)


@admin.register(m.PerfilApontamento)
class PerfilAdmin(SemExclusao):
    list_display = ("usuario", "colaborador")
    autocomplete_fields = ("usuario", "colaborador")


class ComponenteInline(admin.TabularInline):
    model = m.ComponenteTarifa
    extra = 0


TarifaAdmin.inlines = (ComponenteInline,)


@admin.action(description="Atualizar custo do período a partir dos componentes")
def consolidar_tarifa(modeladmin, request, queryset):
    autorizar(request.user)
    if not request.user.has_perm("custos.visualizar_salarios"):
        raise PermissionDenied
    for tarifa in queryset:
        total = sum((c.valor for c in tarifa.componentes.all()), m.ZERO)
        if not tarifa.componentes.exists():
            modeladmin.message_user(request, "Cadastre os componentes antes de consolidar.", messages.ERROR)
            continue
        tarifa.custo_periodo = total
        tarifa.save()
        modeladmin.message_user(request, f"{tarifa}: custo consolidado.", messages.SUCCESS)


TarifaAdmin.actions = (consolidar_tarifa,)


@admin.register(m.EventoEconomico)
class EventoEconomicoAdmin(SemExclusao):
    list_display = ("chave", "descricao", "metodo", "conta_pagar")
    search_fields = ("chave", "descricao")
    autocomplete_fields = ("conta_pagar", "documento_compra", "nota_fiscal")


class ParticipanteInline(admin.TabularInline):
    model = m.ParticipanteAtividade
    fields = ("colaborador",)
    extra = 1

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "colaborador" and not request.user.has_perm("custos.gerenciar_custos"):
            kwargs["queryset"] = m.PerfilApontamento.objects.filter(usuario=request.user).values_list("colaborador_id", flat=True)
            from gestao.models import Colaborador
            kwargs["queryset"] = Colaborador.objects.filter(pk__in=kwargs["queryset"])
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.estado != "nova")

    def has_add_permission(self, request, obj=None):
        return not (obj and obj.estado != "nova")

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.estado != "nova")


class ManualForm(forms.Form):
    inicio = forms.DateTimeField(label="Início", widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    fim = forms.DateTimeField(label="Fim", widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    motivo = forms.CharField(label="Justificativa", widget=forms.Textarea)


@admin.register(m.Atividade)
class AtividadeAdmin(SemExclusao):
    list_display = ("descricao", "operacao", "tipo", "estado", "segundos", "controle")
    list_filter = ("estado", "tipo")
    search_fields = ("descricao", "operacao__titulo")
    inlines = (ParticipanteInline,)
    readonly_fields = ("estado", "segundos", "criado_por", "criado_em", "finalizado_em", "controle")

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs if request.user.has_perm("custos.gerenciar_custos") else qs.filter(criado_por=request.user)

    def has_module_permission(self, request):
        return request.user.has_perm("custos.registrar_atividade") or super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("custos.gerenciar_custos") or (
            request.user.has_perm("custos.registrar_atividade") and (obj is None or obj.criado_por_id == request.user.pk))

    def has_add_permission(self, request):
        return request.user.has_perm("custos.registrar_atividade") or request.user.has_perm("custos.gerenciar_custos")

    def has_change_permission(self, request, obj=None):
        return self.has_view_permission(request, obj) and (obj is None or obj.estado == "nova")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.estado != "nova":
            return tuple(f.name for f in self.model._meta.fields) + ("controle",)
        return self.readonly_fields

    def save_model(self, request, obj, form, change):
        if not change:
            obj.criado_por = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description="Cronômetro")
    def controle(self, obj):
        if not obj or not obj.pk:
            return "Salve a atividade e os participantes."
        return format_html('<a href="{}">Abrir apontamento / cronômetro</a>', reverse("admin:custos_atividade_controle", args=[obj.pk]))

    def get_urls(self):
        return [path("<int:pk>/controle/", self.admin_site.admin_view(self.controlar),
                     name="custos_atividade_controle")] + super().get_urls()

    def controlar(self, request, pk):
        a = get_object_or_404(self.get_queryset(request), pk=pk)
        ops.permitir_atividade(a, request.user)
        form = ManualForm()
        if request.method == "POST":
            try:
                acao = request.POST.get("acao", "")
                if acao == "manual":
                    form = ManualForm(request.POST)
                    if form.is_valid():
                        ops.apontamento_manual(a.pk, request.user, **form.cleaned_data)
                        return redirect("admin:custos_atividade_controle", pk=pk)
                else:
                    ops.controlar_atividade(a.pk, request.user, acao)
                    return redirect("admin:custos_atividade_controle", pk=pk)
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
        return TemplateResponse(request, "custos/atividade.html", {
            **self.admin_site.each_context(request), "title": "Apontamento de atividade",
            "atividade": a, "participantes": a.participantes.select_related("colaborador"),
            "intervalos": a.intervalos.order_by("inicio"), "manual_form": form})


class DestinoViagemInline(admin.TabularInline):
    model = m.DestinoDeslocamento
    extra = 1
    autocomplete_fields = ("operacao", "ordem_servico", "visita")

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.aplicado_em)

    def has_add_permission(self, request, obj=None):
        return not (obj and obj.aplicado_em)

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.aplicado_em)


@admin.register(m.Deslocamento)
class DeslocamentoAdmin(SemExclusao):
    list_display = ("descricao", "data", "veiculo", "distancia", "modalidade", "aplicado_em")
    list_filter = ("modalidade", "data", "veiculo")
    inlines = (DestinoViagemInline,)
    readonly_fields = ("aplicado_em", "snapshot", "rateio")
    actions = ("apropriar",)
    filter_horizontal = ("passageiros",)

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.aplicado_em) and super().has_change_permission(request, obj)

    def get_actions(self, request):
        return super().get_actions(request) if request.user.has_perm("custos.gerenciar_custos") else {}

    @admin.action(description="Apropriar uma única viagem e distribuir entre destinos")
    def apropriar(self, request, queryset):
        for d in queryset:
            try:
                ops.apropriar_deslocamento(d.pk, request.user)
                self.message_user(request, "Viagem apropriada.", messages.SUCCESS)
            except ValidationError as exc:
                self.message_user(request, "; ".join(exc.messages), messages.ERROR)


@admin.register(m.ConsumoMaterial)
class ConsumoAdmin(SemExclusao):
    list_display = ("produto", "operacao", "data", "quantidade", "custo_unitario", "finalidade", "lancamento")
    list_filter = ("finalidade", "criterio")
    readonly_fields = ("lancamento",)
    autocomplete_fields = ("operacao", "produto", "fornecedor", "evento_economico", "ordem_servico", "equipamento")
    actions = ("apropriar",)

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.lancamento_id) and super().has_change_permission(request, obj)

    def get_actions(self, request):
        return super().get_actions(request) if request.user.has_perm("custos.gerenciar_custos") else {}

    @admin.action(description="Apropriar materiais selecionados")
    def apropriar(self, request, queryset):
        for item in queryset:
            try:
                ops.apropriar_material(item.pk, request.user)
                self.message_user(request, "Material apropriado.", messages.SUCCESS)
            except ValidationError as exc:
                self.message_user(request, "; ".join(exc.messages), messages.ERROR)


@admin.register(m.FechamentoEconomico)
class FechamentoAdmin(ImutavelAdmin):
    list_display = ("operacao", "criado_em", "usuario")


@admin.register(m.VinculoOrdemServico)
class VinculoOSAdmin(SemExclusao):
    list_display = ("operacao", "ordem_servico")
    autocomplete_fields = ("operacao", "ordem_servico")

