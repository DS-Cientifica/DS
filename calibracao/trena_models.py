from datetime import date, datetime
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


class CalibracaoTrena(models.Model):
    DESCRICAO_METODO_MDS_0013 = (
        "A calibração foi realizada conforme método citado comparando-se o instrumento "
        "com o padrão listado no item 7.\n"
        "A série de medições (números de leituras e pontos na escala) está definida "
        "nas tabelas de valores encontrados."
    )
    ORIGENS_CERTIFICADO = (("emitido_ds", "Emitido pela DS Científica"), ("terceiro", "Emitido por terceiro"))
    RESULTADO_FINAL_CHOICES = (
        ("", "---------"),
        ("conforme", "Equipamento conforme, dentro do critério de aceitação informado"),
        ("nao_conforme", "Equipamento não conforme, fora do critério de aceitação informado"),
    )
    class Status(models.TextChoices):
        RASCUNHO = "rascunho", "Rascunho"
        EM_REVISAO = "em_revisao", "Em revisão"
        APROVADA = "aprovada", "Aprovada"
        REJEITADA = "rejeitada", "Rejeitada"
    TIPOS = (("fita_analogica", "Fita analógica"), ("fita_digital", "Fita digital"), ("laser", "Medidor a laser"), ("outro", "Outro"))
    UNIDADES = (("mm", "mm"), ("cm", "cm"), ("m", "m"), ("in", "pol"))
    instrumento = models.ForeignKey("calibracao.Instrumento", on_delete=models.PROTECT, related_name="calibracoes_trena")
    data_calibracao = models.DateField()
    tipo = models.CharField(max_length=20, choices=TIPOS)
    tipo_descricao = models.CharField(
        "Descrição do tipo (quando Outro)",
        max_length=100,
        blank=True,
        help_text="Preencha somente quando o tipo selecionado for Outro.",
    )
    unidade = models.CharField(max_length=2, choices=UNIDADES, default="m")
    capacidade = models.DecimalField(max_digits=20, decimal_places=6)
    faixa_inicial = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    faixa_final = models.DecimalField(max_digits=20, decimal_places=6)
    resolucao = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)
    casas_decimais_padrao = models.PositiveSmallIntegerField(
        "Casas decimais do padrão",
        default=3,
        choices=tuple((i, str(i)) for i in range(0, 7)),
        help_text="Precisão de apresentação das leituras e da referência do padrão.",
    )
    procedimento = models.ForeignKey("qualidade.Documento", on_delete=models.PROTECT, null=True, blank=True)
    metodo_descricao = models.TextField(blank=True)
    modelo_calculo = models.CharField(
        max_length=32, blank=True,
        choices=(
            ("comparacao_leituras_padrao", "Comparação: indicação da trena menos média corrigida do padrão"),
            ("indicacao_referencia", "Indicação média menos referência"),
            ("fita_analogica_v1", "Trena analógica — fita materializada"),
            ("fita_digital_v1", "Trena digital — fita e indicação"),
            ("laser_v1", "Medidor de distância a laser"),
        ),
        help_text="Selecione somente quando compatível com o procedimento. Em branco não calcula erro.",
    )
    modelo_calculo_versao = models.CharField(max_length=20, default="1.1", editable=False)
    modelo_calculo_snapshot = models.JSONField(default=dict, blank=True, editable=False)
    REGRA_DECISAO = (
        ("sem_avaliacao", "Sem avaliação de conformidade"),
        ("erro", "Aceitação pelo erro"),
        ("intervalo", "Aceitação considerando a incerteza"),
        ("banda", "Banda de guarda"),
    )
    regra_decisao = models.CharField(max_length=20, choices=REGRA_DECISAO, default="sem_avaliacao")
    limite_inferior = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)
    limite_superior = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)
    banda_guarda = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)
    regra_decisao_aprovada = models.BooleanField(default=False)
    criterio_origem = models.CharField(max_length=255, blank=True)
    criterio_revisao = models.CharField(max_length=80, blank=True)
    criterio_aceite_cliente = models.BooleanField(default=False)
    condicoes_ambientais = models.JSONField(default=dict, blank=True)
    inspecao = models.JSONField(default=dict, blank=True)
    observacoes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RASCUNHO, db_index=True)
    revisor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="calibracoes_trena_revisadas")
    revisado_em = models.DateTimeField(null=True, blank=True)
    aprovado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="calibracoes_trena_aprovadas")
    aprovado_em = models.DateTimeField(null=True, blank=True)
    motivo_rejeicao = models.TextField(blank=True)
    certificado_numero = models.CharField(max_length=100, blank=True, editable=False)
    certificado_pdf = models.FileField(upload_to="calibracoes/trenas/", null=True, blank=True, editable=False)
    revisao = models.CharField(max_length=20, default="00", blank=True)
    revisao_de = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True,
        related_name="revisoes", editable=False,
        verbose_name="Revisão do certificado",
    )
    motivo_revisao = models.TextField(
        blank=True,
        verbose_name="Motivo da revisão",
        help_text="Descreva a alteração e seu impacto. Obrigatório para criar uma nova revisão.",
    )
    data_emissao = models.DateField(null=True, blank=True)
    ordem_servico = models.CharField(max_length=100, blank=True)
    local_calibracao = models.CharField(max_length=255, blank=True)
    origem_certificado = models.CharField(max_length=20, choices=ORIGENS_CERTIFICADO, default="emitido_ds")
    configuracao_padrao = models.ForeignKey(
        "calibracao.TrenaConfiguracaoPadrao",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="calibracoes",
        verbose_name="Configuração aprovada do padrão",
    )
    etiqueta_qr = models.ForeignKey("certificados.EtiquetaCalibracaoQR", on_delete=models.PROTECT, null=True, blank=True, related_name="calibracoes_trena_reservadas")
    validacao_metrologica_aprovada = models.BooleanField(default=False, help_text="Somente responsável técnico após validação formal do método, orçamento e regra de decisão.")
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="calibracoes_trena_criadas")
    responsavel_tecnico_ref = models.ForeignKey("calibracao.ResponsavelCertificado", on_delete=models.PROTECT, null=True, blank=True, related_name="calibracoes_trena_responsavel", verbose_name="Responsável técnico")
    tecnico_executante_ref = models.ForeignKey("calibracao.ResponsavelCertificado", on_delete=models.PROTECT, null=True, blank=True, related_name="calibracoes_trena_executante", verbose_name="Técnico executante")
    funcao_signatario = models.CharField(max_length=255, blank=True, default="RESPONSÁVEL / SIGNATÁRIO AUTORIZADO", verbose_name="Função do signatário")
    resultado_final_status = models.CharField(max_length=30, choices=RESULTADO_FINAL_CHOICES, blank=True, verbose_name="Resultado final — status")
    resultado_final = models.TextField(blank=True, verbose_name="Resultado final")
    observacoes_certificado = models.TextField(blank=True, verbose_name="Observações do certificado")
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Calibração de trena"
        verbose_name_plural = "Calibrações de trenas"
        permissions = [("aprovar_calibracaotrena", "Pode aprovar tecnicamente certificados de trena")]
        constraints = [models.CheckConstraint(condition=Q(capacidade__gt=0), name="trena_capacidade_positiva"), models.CheckConstraint(condition=Q(faixa_inicial__gte=0, faixa_final__gte=F("faixa_inicial"), faixa_final__lte=F("capacidade")), name="trena_faixa_valida")]

    def clean(self):
        super().clean()
        erros = {}
        if self.tipo == "outro" and not (self.tipo_descricao or "").strip():
            erros["tipo_descricao"] = "Descreva o tipo de trena quando selecionar Outro."
        if self.resolucao is not None and self.resolucao <= 0:
            erros["resolucao"] = "A resolução deve ser positiva."
        if self.limite_inferior is not None and self.limite_superior is not None and self.limite_inferior > self.limite_superior:
            erros["limite_superior"] = "O limite superior não pode ser menor que o limite inferior."
        if self.banda_guarda is not None and self.banda_guarda < 0:
            erros["banda_guarda"] = "A banda de guarda não pode ser negativa."
        if self.regra_decisao == "banda" and self.banda_guarda is None:
            erros["banda_guarda"] = "Informe a banda de guarda para esta regra."
        if self.regra_decisao != "sem_avaliacao" and (self.limite_inferior is None or self.limite_superior is None):
            erros["limite_inferior"] = "Informe os dois limites da regra de decisão."
        if self.regra_decisao_aprovada and not self.criterio_origem.strip():
            erros["criterio_origem"] = "Informe a origem documentada do critério antes de aprová-lo."
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values(
                "unidade", "instrumento_id", "data_calibracao", "tipo", "modelo_calculo", "status"
            ).first()
            if anterior:
                possui_pontos = self.pontos.exists()
                possui_padroes = self.padroes_utilizados.exists()
                # Enquanto o registro estiver em rascunho, os pontos podem ser
                # corrigidos junto com a unidade/tipo/modelo. Depois de enviado
                # para revisão, esses parâmetros ficam imutáveis para preservar
                # a rastreabilidade do certificado.
                parametros_bloqueados = self.status != self.Status.RASCUNHO
                if possui_pontos and self.unidade != anterior["unidade"] and parametros_bloqueados:
                    erros["unidade"] = "Não altere a unidade após registrar pontos; crie um novo rascunho."
                if (possui_pontos or possui_padroes) and self.instrumento_id != anterior["instrumento_id"]:
                    erros["instrumento"] = "Não altere o instrumento depois de registrar pontos ou padrões."
                if possui_pontos and self.tipo != anterior["tipo"] and parametros_bloqueados:
                    erros["tipo"] = "Não altere o tipo depois de registrar pontos; crie um novo rascunho."
                if possui_pontos and self.modelo_calculo != anterior["modelo_calculo"] and parametros_bloqueados:
                    erros["modelo_calculo"] = "Não altere o modelo após registrar pontos; crie um novo rascunho."
                if possui_padroes and self.data_calibracao != anterior["data_calibracao"]:
                    erros["data_calibracao"] = "Não altere a data depois de registrar padrões; crie um novo rascunho."
                if self.faixa_inicial is not None and self.faixa_final is not None:
                    if self.pontos.filter(Q(nominal__lt=self.faixa_inicial) | Q(nominal__gt=self.faixa_final)).exists():
                        erros["faixa_final"] = "A faixa proposta exclui pontos já registrados."
        if erros:
            raise ValidationError(erros)

    def __str__(self):
        return f"{self.instrumento} — {self.data_calibracao} ({self.get_status_display()})"

    @property
    def descricao_metodo_certificado(self):
        """Texto controlado para o MDS-0013; outros métodos usam a descrição registrada."""
        if self.procedimento_id and getattr(self.procedimento, "codigo", "") == "MDS-0013":
            return self.DESCRICAO_METODO_MDS_0013
        return self.metodo_descricao or "Não informada"


class TrenaEvento(models.Model):
    calibracao = models.ForeignKey(CalibracaoTrena, on_delete=models.CASCADE, related_name="eventos")
    acao = models.CharField(max_length=40)
    de_status = models.CharField(max_length=20, blank=True)
    para_status = models.CharField(max_length=20, blank=True)
    justificativa = models.TextField(blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("criado_em", "pk")
        verbose_name = "Evento do fluxo de trena"
        verbose_name_plural = "Eventos do fluxo de trenas"


class TrenaPadrao(models.Model):
    calibracao = models.ForeignKey(CalibracaoTrena, on_delete=models.CASCADE, related_name="padroes_utilizados")
    padrao = models.ForeignKey("calibracao.Padrao", on_delete=models.PROTECT)
    funcao = models.CharField(max_length=120)
    identificacao_historica = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = "Padrão utilizado na trena"
        constraints = [models.UniqueConstraint(fields=("calibracao", "padrao", "funcao"), name="trena_padrao_funcao_unica")]

    def clean(self):
        super().clean()
        if self.padrao_id and self.calibracao_id:
            self.padrao.validar_utilizacao_em(self.calibracao.data_calibracao)

    @property
    def validade_formatada(self):
        valor = (self.identificacao_historica or {}).get("vencimento")
        if not valor:
            return "—"
        if isinstance(valor, datetime):
            return valor.strftime("%d/%m/%Y")
        if isinstance(valor, date):
            return valor.strftime("%d/%m/%Y")
        try:
            return date.fromisoformat(str(valor)[:10]).strftime("%d/%m/%Y")
        except (TypeError, ValueError):
            return str(valor)


class TrenaPonto(models.Model):
    calibracao = models.ForeignKey(CalibracaoTrena, on_delete=models.CASCADE, related_name="pontos")
    ordem = models.PositiveIntegerField()
    nominal = models.DecimalField(max_digits=20, decimal_places=6)
    referencia = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)
    correcao_padrao = models.DecimalField(
        max_digits=20,
        decimal_places=9,
        null=True,
        blank=True,
        help_text="Correção do padrão no ponto, na unidade da calibração. Em branco quando não informada no certificado.",
    )
    incerteza_padrao_expandida = models.DecimalField(
        max_digits=20,
        decimal_places=12,
        null=True,
        blank=True,
        help_text="U expandida do certificado do padrão, convertida para a unidade da calibração.",
    )
    fator_k_padrao = models.DecimalField(
        max_digits=12,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Fator k usado para obter a incerteza padrão U/k.",
    )
    criterio_incerteza_padrao = models.CharField(max_length=40, blank=True, editable=False)
    fator_abrangencia = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    graus_liberdade_efetivos = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True, editable=False)
    media_indicacao = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True, editable=False)
    erro_indicacao = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True, editable=False)
    correcao = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True, editable=False)
    desvio_padrao = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True, editable=False)
    incerteza_combinada = models.DecimalField(max_digits=20, decimal_places=12, null=True, blank=True, editable=False)
    incerteza_expandida = models.DecimalField(max_digits=20, decimal_places=12, null=True, blank=True, editable=False)
    resultado_conformidade = models.CharField(max_length=20, blank=True, editable=False)
    observacoes = models.TextField(blank=True)

    class Meta:
        ordering = ("ordem", "pk")
        verbose_name = "Ponto de calibração de trena"
        constraints = [models.UniqueConstraint(fields=("calibracao", "ordem"), name="trena_ponto_ordem_unica")]

    def clean(self):
        super().clean()
        erros = {}
        if self.calibracao_id and self.nominal is not None and not (self.calibracao.faixa_inicial <= self.nominal <= self.calibracao.faixa_final):
            erros["nominal"] = "Ponto fora da faixa calibrada."
        if self.fator_abrangencia is not None and self.fator_abrangencia <= 0:
            erros["fator_abrangencia"] = "O fator deve ser positivo."
        if self.incerteza_padrao_expandida is not None and self.incerteza_padrao_expandida < 0:
            erros["incerteza_padrao_expandida"] = "A incerteza expandida do padrão não pode ser negativa."
        if self.fator_k_padrao is not None and self.fator_k_padrao <= 0:
            erros["fator_k_padrao"] = "O fator k do padrão deve ser positivo."
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values("calibracao_id", "nominal", "referencia").first()
            if anterior and (self.leituras.exists() or self.fontes_incerteza.exists()):
                if self.calibracao_id != anterior["calibracao_id"]:
                    erros["calibracao"] = "Não transfira um ponto que possui leituras ou fontes de incerteza."
                if self.nominal != anterior["nominal"]:
                    erros["nominal"] = "Não altere o ponto nominal após registrar leituras ou fontes de incerteza."
                if anterior["referencia"] is not None and self.referencia != anterior["referencia"]:
                    erros["referencia"] = "A referência já registrada não pode ser substituída após incluir leituras ou fontes."
        if erros:
            raise ValidationError(erros)


class TrenaLeitura(models.Model):
    ponto = models.ForeignKey(TrenaPonto, on_delete=models.CASCADE, related_name="leituras")
    ordem = models.PositiveIntegerField()
    valor = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)

    class Meta:
        ordering = ("ordem", "pk")
        verbose_name = "Leitura de trena"
        constraints = [models.UniqueConstraint(fields=("ponto", "ordem"), name="trena_leitura_ordem_unica")]


class TrenaIncertezaFonte(models.Model):
    TIPOS = (("A", "Tipo A"), ("B", "Tipo B"))
    DISTRIBUICOES = (("normal", "Normal"), ("retangular", "Retangular"), ("triangular", "Triangular"), ("outra", "Outra informada"))
    ponto = models.ForeignKey(TrenaPonto, on_delete=models.CASCADE, related_name="fontes_incerteza")
    fonte = models.CharField(max_length=150)
    tipo = models.CharField(max_length=1, choices=TIPOS)
    unidade_entrada = models.CharField(max_length=40)
    distribuicao = models.CharField(max_length=20, choices=DISTRIBUICOES)
    valor_entrada = models.DecimalField(max_digits=24, decimal_places=12)
    divisor = models.DecimalField(max_digits=24, decimal_places=12)
    sensibilidade = models.DecimalField(max_digits=24, decimal_places=12)
    graus_liberdade = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True, help_text="Em branco quando considerado infinito; justificar no orçamento.")
    justificativa = models.TextField()
    fonte_documental = models.CharField(max_length=255, blank=True)
    aplicabilidade = models.CharField(max_length=255, blank=True)
    status_validacao = models.CharField(max_length=30, default="pendente", choices=(("pendente", "Pendente"), ("validada", "Validada"), ("rejeitada", "Rejeitada")))

    class Meta:
        verbose_name = "Fonte de incerteza de trena"
        constraints = [models.CheckConstraint(condition=Q(divisor__gt=0), name="trena_incerteza_divisor_positivo"), models.CheckConstraint(condition=Q(valor_entrada__gte=0), name="trena_incerteza_valor_nao_negativo"), models.CheckConstraint(condition=Q(graus_liberdade__isnull=True) | Q(graus_liberdade__gt=0), name="trena_incerteza_gl_positivo")]

    @property
    def contribuicao(self):
        return self.valor_entrada / self.divisor * self.sensibilidade


class TrenaCorrelacao(models.Model):
    ponto = models.ForeignKey(TrenaPonto, on_delete=models.CASCADE, related_name="correlacoes")
    fonte_a = models.ForeignKey(TrenaIncertezaFonte, on_delete=models.CASCADE, related_name="correlacoes_a")
    fonte_b = models.ForeignKey(TrenaIncertezaFonte, on_delete=models.CASCADE, related_name="correlacoes_b")
    coeficiente = models.DecimalField(max_digits=13, decimal_places=12)
    justificativa = models.TextField()

    class Meta:
        verbose_name = "Correlação entre fontes de trena"
        constraints = [models.CheckConstraint(condition=Q(coeficiente__gte=-1, coeficiente__lte=1), name="trena_correlacao_limites"), models.CheckConstraint(condition=Q(fonte_a__lt=F("fonte_b")), name="trena_correlacao_ordem"), models.UniqueConstraint(fields=("ponto", "fonte_a", "fonte_b"), name="trena_correlacao_unica")]

    def clean(self):
        super().clean()
        if self.ponto_id and self.fonte_a_id and self.fonte_b_id:
            if self.fonte_a.ponto_id != self.ponto_id or self.fonte_b.ponto_id != self.ponto_id:
                raise ValidationError("As fontes devem pertencer ao mesmo ponto.")


class TrenaConfiguracaoPadrao(models.Model):
    """Versão aprovada da configuração metrológica usada por novas trenas.

    A configuração é imutável depois de aprovada. Uma recalibração do padrão
    deve gerar outro registro, preservando o vínculo histórico das calibrações.
    """
    STATUS = (
        ("rascunho", "Rascunho"),
        ("em_revisao", "Em revisão"),
        ("aprovada", "Aprovada"),
        ("inativa", "Inativa"),
    )
    tipo = models.CharField(max_length=20, choices=CalibracaoTrena.TIPOS)
    unidade = models.CharField(max_length=2, choices=CalibracaoTrena.UNIDADES)
    faixa_inicial = models.DecimalField(max_digits=20, decimal_places=6)
    faixa_final = models.DecimalField(max_digits=20, decimal_places=6)
    procedimento = models.ForeignKey("qualidade.Documento", on_delete=models.PROTECT, null=True, blank=True)
    padrao = models.ForeignKey("calibracao.Padrao", on_delete=models.PROTECT)
    versao = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=STATUS, default="rascunho", db_index=True)
    correcoes = models.JSONField(default=dict, blank=True, help_text="Correções documentadas por faixa/ponto.")
    incertezas = models.JSONField(default=dict, blank=True, help_text="U expandida e k por faixa, conforme o certificado do padrão.")
    regra_calculo = models.CharField(max_length=80, blank=True)
    probabilidade_abrangencia = models.CharField(max_length=80, blank=True)
    regra_decisao = models.CharField(max_length=20, choices=CalibracaoTrena.REGRA_DECISAO, default="sem_avaliacao")
    limite_inferior = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)
    limite_superior = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)
    banda_guarda = models.DecimalField(max_digits=20, decimal_places=9, null=True, blank=True)
    criterio_origem = models.CharField(max_length=255, blank=True)
    justificativa = models.TextField(blank=True)
    aprovado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="configuracoes_trena_aprovadas")
    aprovado_em = models.DateTimeField(null=True, blank=True)
    versao_anterior = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="versoes_posteriores")
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("tipo", "unidade", "faixa_inicial", "-versao")
        verbose_name = "Configuração aprovada de padrão de trena"
        verbose_name_plural = "Configurações aprovadas de padrões de trena"
        constraints = [
            models.CheckConstraint(condition=Q(faixa_final__gte=F("faixa_inicial")), name="trena_config_faixa_valida"),
        ]

    def clean(self):
        super().clean()
        erros = {}
        if self.faixa_inicial is not None and self.faixa_final is not None and self.faixa_final < self.faixa_inicial:
            erros["faixa_final"] = "A faixa final não pode ser menor que a inicial."
        if self.status == "aprovada":
            if not self.padrao_id:
                erros["padrao"] = "Uma configuração aprovada precisa de padrão vinculado."
            if not self.procedimento_id:
                erros["procedimento"] = "Uma configuração aprovada precisa de método controlado."
            if not self.incertezas:
                erros["incertezas"] = "Registre as incertezas por faixa antes de aprovar."
            if not self.regra_calculo:
                erros["regra_calculo"] = "Registre a regra de cálculo antes de aprovar."
        if erros:
            raise ValidationError(erros)

    def valida_em(self, data_calibracao):
        if self.status != "aprovada" or self.padrao.status != "valido" or not data_calibracao:
            return False
        if self.padrao.data_calibracao and self.padrao.data_calibracao > data_calibracao:
            return False
        return not self.padrao.vencimento or data_calibracao <= self.padrao.vencimento

    def __str__(self):
        return f"{self.padrao.codigo} · {self.get_tipo_display()} · v{self.versao}"
