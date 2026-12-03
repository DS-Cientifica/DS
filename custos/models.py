"""Controle gerencial em BRL. Cadastros comerciais e técnicos são referências."""
import uuid
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

ZERO = Decimal("0")
CENT = Decimal("0.01")


def dinheiro(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def monetario(label, **kwargs):
    return models.DecimalField(label, max_digits=16, decimal_places=2, default=ZERO,
                               validators=[MinValueValidator(ZERO)], **kwargs)


def referencia(model, label, **kwargs):
    return models.ForeignKey(model, verbose_name=label, on_delete=models.PROTECT,
                             null=True, blank=True, **kwargs)


class Validado(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class CentroCusto(Validado):
    codigo = models.CharField("Código", max_length=30, unique=True)
    nome = models.CharField("Nome", max_length=150)
    ativo = models.BooleanField("Ativo", default=True)
    superior = referencia("self", "Centro superior")
    responsavel = referencia(settings.AUTH_USER_MODEL, "Responsável")
    inicio = models.DateField("Vigência inicial", null=True, blank=True)
    fim = models.DateField("Vigência final", null=True, blank=True)

    class Meta:
        verbose_name = "Centro de custos"
        verbose_name_plural = "Centros de custos"
        ordering = ("codigo",)

    def __str__(self):
        return f"{self.codigo} — {self.nome}"

    def clean(self):
        atual, vistos = self.superior, {self.pk} if self.pk else set()
        while atual:
            if atual.pk in vistos:
                raise ValidationError("Hierarquia de centros contém um ciclo.")
            vistos.add(atual.pk)
            atual = atual.superior
        if self.inicio and self.fim and self.fim < self.inicio:
            raise ValidationError("Vigência inválida.")


ETAPAS = [
    ("prospeccao", "Prospecção"), ("levantamento", "Levantamento técnico"),
    ("negociacao", "Elaboração e negociação"), ("aprovacao", "Aprovação"),
    ("execucao", "Execução"), ("entrega", "Entrega e documentação"),
    ("faturamento", "Faturamento e recebimento"), ("garantia", "Pós-venda e garantia"),
    ("encerramento", "Encerramento econômico"),
]
MODALIDADES = [(v, n) for v, n in [
    ("calibracao", "Calibração"), ("preventiva", "Manutenção preventiva"),
    ("corretiva", "Manutenção corretiva"), ("qualificacao", "Qualificação"),
    ("comissionamento", "Comissionamento"), ("instalacao", "Instalação"),
    ("diagnostico", "Diagnóstico técnico"), ("treinamento", "Treinamento"),
    ("visita", "Visita técnica/comercial"), ("venda", "Venda de equipamentos, peças ou acessórios"),
    ("terceirizado", "Serviço terceirizado"), ("mista", "Operação mista"),
]]
CATEGORIAS = [
    ("comercial", "Comercial"), ("mao_obra", "Mão de obra"), ("logistica", "Logística"),
    ("material", "Materiais e insumos"), ("padrao", "Padrões e equipamentos"),
    ("terceiro", "Terceirização"), ("administrativo", "Administrativo"),
    ("tributo", "Tributos"), ("comissao", "Comissões"), ("financeiro", "Financeiro"),
    ("indireto", "Fixos e indiretos"), ("retrabalho", "Retrabalho"),
    ("garantia", "Garantia"), ("desconto", "Descontos e deduções"), ("outro", "Outros"),
]


class OperacaoEconomica(Validado):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    titulo = models.CharField("Título", max_length=200)
    cliente = referencia("clientes.Cliente", "Cliente")
    prospecto = referencia("comercial.ProspeccaoComercial", "Prospecção")
    oportunidade = referencia("comercial.CRMRegistro", "Oportunidade")
    proposta = models.OneToOneField("comercial.Proposta", verbose_name="Proposta",
                                   on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="operacao_economica")
    modalidade = models.CharField("Modalidade", max_length=30, choices=MODALIDADES, default="mista")
    local_execucao = models.CharField("Local", max_length=20, choices=[
        ("laboratorio", "Laboratório"), ("cliente", "Instalações do cliente"),
        ("terceiro", "Terceiro"), ("misto", "Misto")], default="laboratorio")
    etapa = models.CharField("Etapa", max_length=20, choices=ETAPAS, default="prospeccao")
    situacao = models.CharField("Situação", max_length=20, choices=[
        ("aberta", "Aberta"), ("perdida", "Proposta não aprovada"), ("encerrada", "Encerrada")],
        default="aberta", editable=False)
    centro = referencia("custos.CentroCusto", "Centro de custos")
    responsavel = referencia(settings.AUTH_USER_MODEL, "Responsável")
    observacoes = models.TextField("Observações", blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    encerrado_em = models.DateTimeField(null=True, editable=False)
    encerrado_operacional_em = models.DateTimeField("Encerramento operacional", null=True, blank=True)
    cliente_novo = models.BooleanField("Aquisição de novo cliente", default=False)
    atipica = models.BooleanField("Operação atípica para análise histórica", default=False)
    motivo_atipica = models.TextField("Justificativa da classificação atípica", blank=True)
    margem_minima = models.DecimalField("Margem mínima gerencial (%)", max_digits=5, decimal_places=2,
        default=0, validators=[MinValueValidator(0), MaxValueValidator(99)])
    limite_desvio = models.DecimalField("Alerta de desvio de custo (%)", max_digits=7, decimal_places=2,
        default=0, validators=[MinValueValidator(0)])

    class Meta:
        verbose_name = "Operação econômica"
        verbose_name_plural = "Operações econômicas"
        ordering = ("-criado_em",)
        permissions = [
            ("gerenciar_custos", "Confirmar lançamentos, integrar financeiro e aprovar orçamento"),
            ("encerrar_operacao", "Encerrar e reabrir operações econômicas"),
            ("exportar_custos", "Exportar relatórios financeiros"),
            ("visualizar_salarios", "Visualizar composição salarial"),
            ("fechar_com_excecao", "Encerrar com pendências justificadas"),
            ("aprovar_preco_excepcional", "Aprovar preço abaixo da margem mínima"),
        ]

    def __str__(self):
        return self.titulo

    def clean(self):
        if self.atipica and not self.motivo_atipica.strip():
            raise ValidationError({"motivo_atipica": "Justifique a classificação atípica."})
        for name in ("proposta", "oportunidade"):
            obj = getattr(self, name, None)
            if obj and obj.cliente_id != self.cliente_id:
                raise ValidationError({name: "O vínculo deve pertencer ao cliente da operação."})
        if self.proposta_id and self.oportunidade_id:
            crm_proposta = self.oportunidade.proposta_id
            if crm_proposta and crm_proposta != self.proposta_id:
                raise ValidationError({"oportunidade": "A oportunidade aponta para outra proposta."})
        if not self._state.adding:
            old = type(self).objects.get(pk=self.pk)
            if old.situacao == "encerrada":
                raise ValidationError("Reabra a operação antes de alterá-la.")
            if self.lancamentos.exists() or self.orcamentos.exists():
                for field in ("cliente_id", "proposta_id"):
                    if getattr(old, field) and getattr(self, field) != getattr(old, field):
                        raise ValidationError("Cliente e proposta com histórico não podem ser substituídos.")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if not self._state.adding:
                type(self).objects.select_for_update().get(pk=self.pk)
            return super().save(*args, **kwargs)


class Veiculo(Validado):
    identificacao = models.CharField("Placa / identificação", max_length=40, unique=True)
    descricao = models.CharField("Descrição", max_length=150)
    ativo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Veículo"
        verbose_name_plural = "Veículos"

    def __str__(self):
        return f"{self.identificacao} — {self.descricao}"


class TarifaRecurso(Validado):
    nome = models.CharField("Nome da tarifa / versão", max_length=150)
    colaborador = referencia("gestao.Colaborador", "Colaborador")
    veiculo = referencia("custos.Veiculo", "Veículo")
    padrao = referencia("calibracao.Padrao", "Padrão")
    produto = referencia("comercial.ProdutoServico", "Material, equipamento ou serviço")
    funcao = referencia("gestao.CargoFuncao", "Função")
    equipe = referencia("custos.EquipeCusto", "Equipe")
    apropriacao = models.CharField("Apropriação", max_length=15, default="direta",
        choices=[("direta", "Direta por utilização"), ("indireta", "Somente rateio indireto")])
    natureza_custo = models.CharField(max_length=15, default="incorrido",
        choices=[("incorrido", "Custo incorrido"), ("economico", "Custo econômico atribuído")])
    valor_aquisicao = monetario("Valor de aquisição")
    valor_residual = monetario("Valor residual")
    vida_util_meses = models.PositiveIntegerField("Vida útil (meses)", null=True, blank=True)
    data_aquisicao = models.DateField(null=True, blank=True)
    periodicidade_calibracao_meses = models.PositiveIntegerField(null=True, blank=True)
    horas_disponiveis = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True, validators=[MinValueValidator(0)])
    horas_comerciais = models.DecimalField(max_digits=12, decimal_places=4, default=0, validators=[MinValueValidator(0)])
    horas_administrativas = models.DecimalField(max_digits=12, decimal_places=4, default=0, validators=[MinValueValidator(0)])
    horas_improdutivas = models.DecimalField(max_digits=12, decimal_places=4, default=0, validators=[MinValueValidator(0)])
    unidade = models.CharField("Unidade de utilização", max_length=15, choices=[
        ("hora", "Hora"), ("km", "Quilômetro"), ("unidade", "Unidade"), ("dia", "Diária"), ("ciclo", "Ciclo")])
    custo_periodo = monetario("Custo do período (R$)",
        help_text="Custo integral: remuneração/encargos, depreciação, manutenção etc., conforme memória.")
    capacidade = models.DecimalField("Capacidade produtiva no período", max_digits=12,
        decimal_places=4, validators=[MinValueValidator(Decimal("0.0001"))])
    inicio = models.DateField("Vigente desde")
    fim = models.DateField("Vigente até", null=True, blank=True)
    memoria = models.TextField("Memória / origem dos custos")
    ativo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Tarifa de recurso"
        verbose_name_plural = "Custos de colaboradores, veículos, padrões e materiais"
        constraints = [models.CheckConstraint(condition=Q(capacidade__gt=0), name="custos_capacidade_positiva")]

    @property
    def valor_unitario(self):
        if not self.capacidade:
            return ZERO
        return (self.custo_periodo / self.capacidade).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)

    def clean(self):
        if sum(bool(getattr(self, f"{f}_id")) for f in ("colaborador", "veiculo", "padrao", "produto", "funcao", "equipe")) != 1:
            raise ValidationError("Escolha exatamente um recurso existente.")
        if self.valor_residual > self.valor_aquisicao:
            raise ValidationError("Valor residual maior que aquisição.")
        if self.horas_disponiveis is not None and self.unidade == "hora" and self.capacidade:
            if self.capacidade > self.horas_disponiveis:
                raise ValidationError("Capacidade produtiva maior que as horas disponíveis.")
        if self.fim and self.fim < self.inicio:
            raise ValidationError({"fim": "Fim anterior ao início."})
        if self.colaborador_id and self.unidade not in ("hora", "dia"):
            raise ValidationError({"unidade": "Colaborador: use hora ou diária."})

    def __str__(self):
        return self.nome


class Lancamento(Validado):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    operacao = models.ForeignKey(OperacaoEconomica, on_delete=models.PROTECT, related_name="lancamentos")
    descricao = models.CharField("Descrição", max_length=250)
    competencia = models.DateField("Competência / data do movimento", default=timezone.localdate)
    etapa = models.CharField("Etapa", max_length=20, choices=ETAPAS, default="execucao")
    natureza = models.CharField("Natureza", max_length=20, choices=[
        ("custo", "Custo por competência"), ("receita", "Receita por competência"),
        ("recebimento", "Recebimento em caixa"), ("pagamento", "Pagamento em caixa")], default="custo")
    cenario = models.CharField("Cenário", max_length=15, choices=[
        ("previsto", "Previsto"), ("comprometido", "Comprometido"),
        ("provisionado", "Provisionado"), ("realizado", "Realizado")], default="realizado")
    categoria = models.CharField("Categoria", max_length=20, choices=CATEGORIAS, default="outro")
    comportamento = models.CharField("Comportamento", max_length=15,
        choices=[("variavel", "Variável"), ("fixo", "Fixo"), ("semivariavel", "Semivariável")], default="variavel")
    categoria_detalhe = referencia("custos.CategoriaCusto", "Categoria / subcategoria")
    apropriacao = models.CharField(max_length=10, default="direto", choices=[("direto", "Direto"), ("indireto", "Indireto")])
    area = models.CharField(max_length=20, default="operacional", choices=[
        ("comercial", "Comercial"), ("operacional", "Operacional"), ("administrativo", "Administrativo"),
        ("financeiro", "Financeiro")])
    recorrente = models.BooleanField(default=False)
    terceirizado = models.BooleanField(default=False)
    colaborador = referencia("gestao.Colaborador", "Colaborador")
    evento_economico = referencia("custos.EventoEconomico", "Evento econômico de origem")
    centro = referencia("custos.CentroCusto", "Centro de custos")
    ordem_servico = referencia("calibracao.OrdemServico", "Ordem de serviço")
    equipamento = referencia("calibracao.Instrumento", "Equipamento do cliente")
    visita = referencia("planejamento.PlanejamentoServico", "Visita / agenda")
    produto = referencia("comercial.ProdutoServico", "Produto / serviço vendido")
    manutencao = referencia("manutencao.Manutencao", "Manutenção / relatório")
    tarifa = referencia("custos.TarifaRecurso", "Tarifa do recurso")
    quantidade = models.DecimalField("Quantidade / horas / km", max_digits=12, decimal_places=4,
        default=Decimal("1"), validators=[MinValueValidator(Decimal("0.0001"))])
    valor_unitario = models.DecimalField("Valor unitário (R$)", max_digits=16, decimal_places=6,
        default=ZERO, validators=[MinValueValidator(ZERO)],
        help_text="Quando houver tarifa, será calculado a partir dela no salvamento.")
    adicional = monetario("Adicionais (pedágio, estacionamento etc.)")
    valor = monetario("Valor total (R$)", editable=False)
    sentido = models.SmallIntegerField(default=1, editable=False)
    estado = models.CharField(max_length=15, default="rascunho", editable=False,
        choices=[("rascunho", "Rascunho"), ("confirmado", "Confirmado")])
    memoria = models.TextField("Memória de cálculo / evidência", blank=True)
    referencia_documental = models.CharField("Documento / comprovante / origem", max_length=250, blank=True)
    memoria_snapshot = models.JSONField(default=dict, blank=True, editable=False)
    origem = models.CharField(max_length=20, default="manual", editable=False)
    chave_origem = models.CharField(max_length=150, null=True, unique=True, editable=False)
    estorno_de = models.OneToOneField("self", on_delete=models.PROTECT, null=True,
        related_name="estorno", editable=False)
    vinculo_financeiro = referencia("custos.VinculoFinanceiro", "Vínculo financeiro", editable=False)
    criado_por = referencia(settings.AUTH_USER_MODEL, "Criado por", editable=False, related_name="+")
    confirmado_por = referencia(settings.AUTH_USER_MODEL, "Confirmado por", editable=False, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)
    confirmado_em = models.DateTimeField(null=True, editable=False)

    class Meta:
        verbose_name = "Lançamento / apontamento"
        verbose_name_plural = "Lançamentos, atividades e deslocamentos"
        ordering = ("-competencia", "-criado_em")
        indexes = [models.Index(fields=["operacao", "estado", "cenario"]),
                   models.Index(fields=["competencia", "natureza"])]
        constraints = [
            models.CheckConstraint(condition=Q(valor__gte=0), name="custos_valor_nao_negativo"),
            models.CheckConstraint(condition=Q(quantidade__gt=0), name="custos_quantidade_positiva"),
            models.CheckConstraint(condition=Q(sentido__in=[-1, 1]), name="custos_sentido_valido"),
            models.CheckConstraint(condition=Q(estado="rascunho") | Q(confirmado_em__isnull=False),
                                   name="custos_confirmacao_datada"),
        ]

    def clean(self):
        if not self.operacao_id:
            return
        op = self.operacao
        if self.categoria_detalhe_id and self.categoria_detalhe.grupo != self.categoria:
            raise ValidationError({"categoria_detalhe": "A subcategoria deve pertencer à categoria selecionada."})
        if op.situacao == "encerrada":
            raise ValidationError("Operação encerrada; reabra com justificativa.")
        for name in ("ordem_servico", "equipamento", "visita", "manutencao"):
            obj = getattr(self, name, None)
            if obj and getattr(obj, "cliente_id", None) != op.cliente_id:
                raise ValidationError({name: "O vínculo pertence a outro cliente."})
        for name in ("ordem_servico", "visita"):
            obj = getattr(self, name, None)
            if obj and obj.proposta_id and obj.proposta_id != op.proposta_id:
                raise ValidationError({name: "O vínculo pertence a outra proposta."})
        if self.visita_id and self.ordem_servico_id and self.visita.ordem_servico_id:
            if self.visita.ordem_servico_id != self.ordem_servico_id:
                raise ValidationError({"visita": "A visita pertence a outra OS."})
        if self.tarifa_id and self.competencia:
            tarifa = self.tarifa
            if tarifa.apropriacao != "direta":
                raise ValidationError({"tarifa": "Este recurso está configurado exclusivamente para rateio indireto."})
            if not tarifa.ativo or self.competencia < tarifa.inicio or (tarifa.fim and self.competencia > tarifa.fim):
                raise ValidationError({"tarifa": "Tarifa inativa ou fora da vigência."})
            if self.natureza != "custo":
                raise ValidationError({"tarifa": "Tarifas se aplicam somente a custos."})
        if self.cenario != "realizado" and self.natureza in ("recebimento", "pagamento"):
            raise ValidationError("Previsão usa custo ou receita; caixa registra movimentos realizados.")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self.operacao_id:
                # Serializa confirmação, encerramento, orçamento e apontamento.
                self.operacao = OperacaoEconomica.objects.select_for_update().get(pk=self.operacao_id)
            if not self._state.adding:
                old = type(self).objects.select_for_update().get(pk=self.pk)
                if old.estado == "confirmado":
                    raise ValidationError("Lançamento confirmado é imutável. Use estorno e novo lançamento.")
            if self.tarifa_id:
                tarifa = self.tarifa
                self.valor_unitario = tarifa.valor_unitario
                self.memoria_snapshot = {
                    "tarifa": str(tarifa.pk), "nome": tarifa.nome, "unidade": tarifa.unidade,
                    "valor_unitario": str(tarifa.valor_unitario), "quantidade": str(self.quantidade),
                }
            if self.evento_economico_id and self.origem == "manual":
                if self.evento_economico.metodo != "direto":
                    raise ValidationError("Origem configurada para outro método de apropriação.")
                self.chave_origem = f"direto:{self.evento_economico_id}"
            self.valor = dinheiro(Decimal(self.quantidade) * Decimal(self.valor_unitario) + Decimal(self.adicional))
            if self.origem == "atividade" and self.memoria_snapshot.get("segundos"):
                self.valor = dinheiro(Decimal(self.memoria_snapshot["segundos"]) * Decimal(self.valor_unitario) / 3600)
            return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.estado == "confirmado":
            raise ValidationError("Lançamento confirmado não pode ser excluído.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return self.descricao


class OrcamentoAprovado(Validado):
    operacao = models.ForeignKey(OperacaoEconomica, on_delete=models.PROTECT, related_name="orcamentos")
    revisao = models.PositiveIntegerField()
    revisao_proposta = models.CharField(max_length=20, blank=True)
    receita = monetario("Receita contratada (R$)")
    custo = monetario("Custo previsto total (R$)")
    snapshot = models.JSONField()
    motivo = models.TextField("Motivo / aprovação")
    criado_por = referencia(settings.AUTH_USER_MODEL, "Aprovado por", editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Orçamento aprovado"
        verbose_name_plural = "Orçamentos aprovados e revisões"
        constraints = [models.UniqueConstraint(fields=["operacao", "revisao"], name="custos_orcamento_revisao")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Orçamento aprovado é imutável. Crie uma revisão.")
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.operacao} — revisão {self.revisao}"


class EventoCusto(Validado):
    operacao = models.ForeignKey(OperacaoEconomica, on_delete=models.PROTECT, related_name="eventos")
    acao = models.CharField("Ação", max_length=40)
    descricao = models.TextField("Descrição / justificativa")
    usuario = referencia(settings.AUTH_USER_MODEL, "Usuário", editable=False)
    dados = models.JSONField(default=dict, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Evento de auditoria"
        verbose_name_plural = "Histórico de auditoria"
        ordering = ("-criado_em",)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Evento de auditoria é imutável.")
        return super().save(*args, **kwargs)


class VinculoFinanceiro(Validado):
    operacao = models.ForeignKey(OperacaoEconomica, on_delete=models.PROTECT, related_name="vinculos_financeiros")
    conta_pagar = models.OneToOneField("financeiro.ContaPagar", on_delete=models.PROTECT, null=True, blank=True)
    conta_receber = models.OneToOneField("financeiro.ContaReceber", on_delete=models.PROTECT, null=True, blank=True)
    competencia = models.DateField("Competência do custo / receita")
    categoria = models.CharField(max_length=20, choices=CATEGORIAS, default="outro")
    comportamento = models.CharField(max_length=10, choices=[("variavel", "Variável"), ("fixo", "Fixo/indireto")], default="variavel")
    reconhecer_competencia = models.BooleanField("Apropriar custo/receita por competência", default=True,
        help_text="Desmarque se já apropriado por consumo, atividade ou rateio; integra somente caixa.")
    evento_economico = referencia("custos.EventoEconomico", "Evento econômico")
    valor_liquidado_parcial = monetario("Liquidação parcial acumulada (R$)",
        help_text="Use apenas para conta ainda não quitada; o financeiro original não registra parciais.")
    data_liquidacao_parcial = models.DateField(null=True, blank=True)
    justificativa = models.TextField("Evidência / justificativa de vinculação")
    sincronizado_em = models.DateTimeField(null=True, editable=False)

    class Meta:
        verbose_name = "Vínculo financeiro"
        verbose_name_plural = "Integração de contas a pagar e receber"
        constraints = [models.CheckConstraint(condition=(
            Q(conta_pagar__isnull=False, conta_receber__isnull=True) |
            Q(conta_pagar__isnull=True, conta_receber__isnull=False)),
            name="custos_uma_conta_por_vinculo")]

    def clean(self):
        if bool(self.conta_pagar_id) == bool(self.conta_receber_id):
            raise ValidationError("Selecione exatamente uma conta.")
        if self.operacao_id and self.operacao.situacao == "encerrada":
            raise ValidationError("Reabra a operação antes de alterar vínculos financeiros.")
        conta = self.conta_pagar if self.conta_pagar_id else self.conta_receber
        if conta and self.valor_liquidado_parcial > conta.valor:
            raise ValidationError({"valor_liquidado_parcial": "Liquidação maior que o valor da conta."})
        if self.valor_liquidado_parcial and not self.data_liquidacao_parcial:
            raise ValidationError({"data_liquidacao_parcial": "Informe a data da liquidação parcial."})
        if self.conta_receber_id and self.operacao_id:
            if conta.cliente_id != self.operacao.cliente_id:
                raise ValidationError("Conta a receber de outro cliente.")
            if conta.proposta_id and conta.proposta_id != self.operacao.proposta_id:
                raise ValidationError("Conta a receber vinculada a outra proposta.")
        if self.pk:
            old = type(self).objects.filter(pk=self.pk).first()
            if old and old.sincronizado_em:
                for f in ("operacao_id", "conta_pagar_id", "conta_receber_id", "competencia", "categoria", "comportamento"):
                    if getattr(self, f) != getattr(old, f):
                        raise ValidationError("Vínculo já integrado: origem, classificação e competência são imutáveis.")

    def __str__(self):
        return f"{self.operacao} — {self.conta_pagar or self.conta_receber}"


class Rateio(Validado):
    descricao = models.CharField("Descrição / período", max_length=200)
    centro = models.ForeignKey(CentroCusto, on_delete=models.PROTECT)
    competencia = models.DateField("Competência")
    valor = monetario("Custo fixo/indireto total (R$)")
    criterio = models.CharField(max_length=15, choices=[
        ("manual", "Pesos informados"), ("horas", "Horas confirmadas"),
        ("receita", "Receita contratada"), ("igual", "Partes iguais")], default="manual")
    memoria = models.TextField("Origem do custo e justificativa do critério")
    evento_economico = referencia("custos.EventoEconomico", "Evento econômico")
    capacidade_planejada = models.DecimalField("Base planejada (opcional)", max_digits=16, decimal_places=4,
        null=True, blank=True, validators=[MinValueValidator(Decimal("0.0001"))],
        help_text="Quando superior à utilização, a diferença permanece não apropriada.")
    aplicado_em = models.DateTimeField(null=True, editable=False)
    snapshot = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        verbose_name = "Rateio de custo fixo"
        verbose_name_plural = "Custos fixos, indiretos e critérios de rateio"
        constraints = [models.UniqueConstraint(fields=["evento_economico"],
            condition=Q(evento_economico__isnull=False), name="custos_rateio_origem_unica")]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk, aplicado_em__isnull=False).exists():
            raise ValidationError("Rateio aplicado é imutável.")
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.descricao


class DestinoRateio(Validado):
    rateio = models.ForeignKey(Rateio, on_delete=models.CASCADE, related_name="destinos")
    operacao = models.ForeignKey(OperacaoEconomica, on_delete=models.PROTECT)
    peso = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal("1"),
                               validators=[MinValueValidator(Decimal("0.0001"))])
    ordem_servico = referencia("calibracao.OrdemServico", "OS")
    equipamento = referencia("calibracao.Instrumento", "Equipamento")
    visita = referencia("planejamento.PlanejamentoServico", "Visita")
    produto = referencia("comercial.ProdutoServico", "Produto / serviço")

    class Meta:
        verbose_name = "Destino do rateio"
        verbose_name_plural = "Destinos do rateio"

    def clean(self):
        if self.rateio_id and Rateio.objects.filter(pk=self.rateio_id, aplicado_em__isnull=False).exists():
            raise ValidationError("Rateio aplicado é imutável.")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            Rateio.objects.select_for_update().get(pk=self.rateio_id)
            return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            Rateio.objects.select_for_update().get(pk=self.rateio_id)
            self.clean()
            return super().delete(*args, **kwargs)


class PoliticaPreco(Validado):
    nome = models.CharField("Nome / versão", max_length=150, unique=True)
    tributos = models.DecimalField("Tributos sobre venda (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(99)])
    comissao = models.DecimalField("Comissão sobre venda (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(99)])
    taxas = models.DecimalField("Taxas sobre venda (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(99)])
    margem = models.DecimalField("Margem desejada sobre venda (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(99)])
    justificativa = models.TextField("Premissas, regime tributário e responsável pela validação")
    ativo = models.BooleanField(default=True)
    margem_minima = models.DecimalField("Margem mínima (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(99)])
    base_comissao = models.CharField("Base da comissão", max_length=15, default="bruta",
        choices=[("bruta", "Receita bruta"), ("liquida", "Receita após tributos")])
    base_taxas = models.CharField("Base das taxas", max_length=15, default="bruta",
        choices=[("bruta", "Receita bruta"), ("liquida", "Receita após tributos")])

    class Meta:
        verbose_name = "Política de preço"
        verbose_name_plural = "Configurações de precificação"

    def clean(self):
        if all(getattr(self, f) is not None for f in ("tributos", "comissao", "taxas", "margem")):
            if sum(getattr(self, f) for f in ("tributos", "comissao", "taxas", "margem")) >= 100:
                raise ValidationError("A soma de tributos, comissão, taxas e margem deve ser menor que 100%.")
            if self.margem_minima > self.margem:
                raise ValidationError("Margem mínima maior que a margem desejada.")

    def __str__(self):
        return self.nome


class SimulacaoPreco(Validado):
    operacao = referencia("custos.OperacaoEconomica", "Operação")
    produto = referencia("comercial.ProdutoServico", "Produto / serviço")
    politica = models.ForeignKey(PoliticaPreco, on_delete=models.PROTECT)
    descricao = models.CharField("Descrição", max_length=200)
    custo_base = monetario("Custo integral (R$)",
        help_text="Inclua custos diretos, comerciais e indiretos. Não repita percentuais sobre venda.")
    desconto = models.DecimalField("Desconto comercial previsto (%)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(99)])
    resultado = models.JSONField(default=dict, blank=True, editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Simulação de preço"
        verbose_name_plural = "Formação de preços"

    def save(self, *args, **kwargs):
        from .services import calcular_preco
        if not self._state.adding:
            raise ValidationError("Simulação preservada. Crie outra para comparar cenários.")
        self.full_clean()
        self.resultado = calcular_preco(self.custo_base, self.politica, self.desconto)
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.descricao


from .operational import (  # noqa: E402,F401
    CategoriaCusto, EquipeCusto, ComponenteTarifa, EventoEconomico,
    Atividade, ParticipanteAtividade, IntervaloAtividade,
    Deslocamento, DestinoDeslocamento, ConsumoMaterial,
    FechamentoEconomico, VinculoOrdemServico,
    PerfilApontamento,
)

