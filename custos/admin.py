from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.html import format_html
from . import models as m, services
from .forms import AcaoJustificada


class SemExclusao(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(m.OperacaoEconomica)
class OperacaoAdmin(SemExclusao):
    list_display = ("titulo", "cliente", "modalidade", "etapa", "situacao", "painel")
    list_filter = ("situacao", "modalidade", "etapa", "local_execucao", "centro")
    search_fields = ("titulo", "cliente__nome_empresa", "proposta__codigo", "oportunidade__titulo")
    autocomplete_fields = ("cliente", "proposta", "oportunidade", "prospecto", "responsavel")
    readonly_fields = ("situacao", "criado_em", "encerrado_em", "painel")
    change_list_template = "admin/custos/operacao_list.html"

    @admin.display(description="Rentabilidade")
    def painel(self, obj):
        if not obj or not obj.pk:
            return "Salve a operação para abrir o painel."
        return format_html('<a href="{}">Custos e rentabilidade →</a>', reverse("custos:operacao", args=[obj.pk]))

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.situacao == "encerrada":
            return tuple(f.name for f in self.model._meta.fields) + ("painel",)
        return super().get_readonly_fields(request, obj)

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.situacao == "encerrada") and super().has_change_permission(request, obj)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        services.registrar(obj, "edicao" if change else "criacao", "Cadastro da operação econômica.", request.user,
                           {"campos": form.changed_data})


@admin.register(m.Lancamento)
class LancamentoAdmin(SemExclusao):
    list_display = ("descricao", "operacao", "competencia", "natureza", "cenario", "categoria", "valor", "sentido", "estado")
    list_filter = ("estado", "cenario", "natureza", "categoria", "etapa", "comportamento", "origem")
    search_fields = ("descricao", "operacao__titulo", "operacao__cliente__nome_empresa", "referencia_documental")
    autocomplete_fields = ("operacao", "ordem_servico", "equipamento", "visita", "produto", "tarifa", "manutencao")
    readonly_fields = ("valor", "estado", "sentido", "origem", "chave_origem", "estorno_de", "vinculo_financeiro",
                       "memoria_snapshot", "criado_por", "confirmado_por", "criado_em", "confirmado_em")
    action_form = AcaoJustificada
    actions = ("confirmar_selecionados", "estornar_selecionados", "realizar_selecionados", "autorizar_historico")
    fieldsets = (
        ("Operação e classificação", {"fields": ("operacao", "descricao", "competencia", "etapa", "natureza", "cenario",
                                                "categoria", "categoria_detalhe", "comportamento", "centro",
                                                "apropriacao", "area", "recorrente", "terceirizado", "evento_economico")}),
        ("Apontamento / atividade / deslocamento", {"fields": ("tarifa", "quantidade", "valor_unitario", "adicional", "valor",
            "memoria", "referencia_documental"),
            "description": "Previsto = custo ainda a incorrer. Horas, km, diárias ou materiais usam uma tarifa. "
                           "Não lance novamente uma despesa já importada do financeiro ou incluída em tarifa/rateio."}),
        ("Vínculos operacionais", {"fields": ("ordem_servico", "equipamento", "visita", "produto", "manutencao", "colaborador")}),
        ("Rastreabilidade", {"fields": readonly_fields[1:], "classes": ("collapse",)}),
    )

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.estado == "confirmado":
            return tuple(f.name for f in self.model._meta.fields)
        return super().get_readonly_fields(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.has_perm("custos.gerenciar_custos"):
            actions.pop("confirmar_selecionados", None)
            actions.pop("estornar_selecionados", None)
            actions.pop("realizar_selecionados", None)
            actions.pop("autorizar_historico", None)
        return actions

    def save_model(self, request, obj, form, change):
        if not change:
            obj.criado_por = request.user
        super().save_model(request, obj, form, change)
        services.registrar(obj.operacao, "rascunho", obj.descricao, request.user,
                           {"lancamento": str(obj.pk), "campos": form.changed_data})

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.estado == "confirmado") and super().has_change_permission(request, obj)

    @admin.action(description="Realizar custo previsto/comprometido (justifique)")
    def realizar_selecionados(self, request, queryset):
        self._executar(request, queryset, lambda pk: services.realizar_custo(pk, request.user, request.POST.get("motivo", "")))

    @admin.action(description="Autorizar valor/hora informado para atividade sem tarifa (justifique)")
    def autorizar_historico(self, request, queryset):
        self._executar(request, queryset, lambda pk: services.autorizar_valor_historico(pk, request.user, request.POST.get("motivo", "")))

    @admin.action(description="Confirmar lançamentos selecionados")
    def confirmar_selecionados(self, request, queryset):
        self._executar(request, queryset, lambda pk: services.confirmar(pk, request.user))

    @admin.action(description="Estornar selecionados (preencha a justificativa)")
    def estornar_selecionados(self, request, queryset):
        self._executar(request, queryset, lambda pk: services.estornar(pk, request.user, request.POST.get("motivo", "")))

    def _executar(self, request, queryset, func):
        for obj in queryset:
            try:
                func(obj.pk)
            except ValidationError as exc:
                self.message_user(request, f"{obj}: {'; '.join(exc.messages)}", messages.ERROR)
            else:
                self.message_user(request, f"{obj}: processado.", messages.SUCCESS)


class ImutavelAdmin(SemExclusao):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(f.name for f in self.model._meta.fields)


@admin.register(m.OrcamentoAprovado)
class OrcamentoAdmin(ImutavelAdmin):
    list_display = ("operacao", "revisao", "revisao_proposta", "receita", "custo", "criado_por", "criado_em")
    search_fields = ("operacao__titulo", "motivo")


@admin.register(m.EventoCusto)
class EventoAdmin(ImutavelAdmin):
    list_display = ("operacao", "acao", "usuario", "criado_em")
    search_fields = ("operacao__titulo", "descricao")
    list_filter = ("acao",)


@admin.register(m.TarifaRecurso)
class TarifaAdmin(SemExclusao):
    list_display = ("nome", "unidade", "custo_periodo", "capacidade", "valor_unitario", "inicio", "fim", "ativo")
    list_filter = ("unidade", "ativo")
    search_fields = ("nome", "colaborador__nome", "produto__nome", "veiculo__identificacao", "padrao__codigo")
    autocomplete_fields = ("colaborador", "produto", "padrao", "veiculo")
    readonly_fields = ("valor_unitario",)

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("custos.visualizar_salarios") and super().has_view_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm("custos.visualizar_salarios") and super().has_change_permission(request, obj)

    def has_add_permission(self, request):
        return request.user.has_perm("custos.visualizar_salarios") and super().has_add_permission(request)


@admin.register(m.CentroCusto)
class CentroAdmin(SemExclusao):
    list_display = ("codigo", "nome", "ativo")
    search_fields = ("codigo", "nome")


@admin.register(m.Veiculo)
class VeiculoAdmin(SemExclusao):
    list_display = ("identificacao", "descricao", "ativo")
    search_fields = ("identificacao", "descricao")


@admin.register(m.VinculoFinanceiro)
class VinculoAdmin(SemExclusao):
    list_display = ("operacao", "conta_pagar", "conta_receber", "competencia", "valor_liquidado_parcial", "sincronizado_em")
    autocomplete_fields = ("operacao", "conta_pagar", "conta_receber")
    readonly_fields = ("sincronizado_em",)
    search_fields = ("operacao__titulo", "justificativa")
    actions = ("sincronizar",)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.sincronizado_em:
            return self.readonly_fields + ("operacao", "conta_pagar", "conta_receber", "competencia", "categoria", "comportamento")
        return self.readonly_fields

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.has_perm("custos.gerenciar_custos"):
            actions.pop("sincronizar", None)
        return actions

    @admin.action(description="Sincronizar saldos das contas selecionadas")
    def sincronizar(self, request, queryset):
        for v in queryset:
            try:
                itens = services.sincronizar_financeiro(v.pk, request.user)
                self.message_user(request, f"{len(itens)} ajuste(s) gerado(s).", messages.SUCCESS)
            except ValidationError as exc:
                self.message_user(request, "; ".join(exc.messages), messages.ERROR)


class DestinoInline(admin.TabularInline):
    model = m.DestinoRateio
    extra = 1
    autocomplete_fields = ("operacao",)

    def has_add_permission(self, request, obj=None):
        return not (obj and obj.aplicado_em) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.aplicado_em) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.aplicado_em) and super().has_delete_permission(request, obj)


@admin.register(m.Rateio)
class RateioAdmin(SemExclusao):
    list_display = ("descricao", "centro", "competencia", "valor", "criterio", "aplicado_em")
    list_filter = ("criterio", "centro")
    inlines = (DestinoInline,)
    readonly_fields = ("snapshot", "aplicado_em")
    actions = ("aplicar", "estornar")
    action_form = AcaoJustificada

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.aplicado_em) and super().has_change_permission(request, obj)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.aplicado_em:
            return tuple(f.name for f in self.model._meta.fields)
        return self.readonly_fields

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.has_perm("custos.gerenciar_custos"):
            actions.pop("aplicar", None)
            actions.pop("estornar", None)
        return actions

    @admin.action(description="Aplicar rateios selecionados")
    def aplicar(self, request, queryset):
        for item in queryset:
            try:
                services.aplicar_rateio(item.pk, request.user)
                self.message_user(request, "Rateio aplicado; valores preservados em histórico.", messages.SUCCESS)
            except ValidationError as exc:
                self.message_user(request, "; ".join(exc.messages), messages.ERROR)

    @admin.action(description="Estornar todas as parcelas do rateio (justifique)")
    def estornar(self, request, queryset):
        for item in queryset:
            try:
                services.estornar_rateio(item.pk, request.user, request.POST.get("motivo", ""))
                self.message_user(request, "Parcelas estornadas; origem e histórico preservados.", messages.SUCCESS)
            except ValidationError as exc:
                self.message_user(request, "; ".join(exc.messages), messages.ERROR)


@admin.register(m.PoliticaPreco)
class PoliticaAdmin(SemExclusao):
    list_display = ("nome", "tributos", "comissao", "taxas", "margem", "ativo")
    search_fields = ("nome",)


@admin.register(m.SimulacaoPreco)
class SimulacaoAdmin(SemExclusao):
    list_display = ("descricao", "operacao", "produto", "custo_base", "criado_em")
    autocomplete_fields = ("operacao", "produto", "politica")
    readonly_fields = ("resultado", "criado_em")
    change_form_template = "admin/custos/simulacao_form.html"

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return tuple(f.name for f in self.model._meta.fields)
        return self.readonly_fields

    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)


from . import operational_admin  # noqa: E402,F401

