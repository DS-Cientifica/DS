/* Exibe somente campos pertinentes ao tipo sem limpar valores gravados. */
(function () {
    "use strict";
    const grupos = {
        fita: ["forca_tracao", "apoio_fita", "inspecao_fita", "inspecao_escala", "inspecao_gancho", "inspecao_trava", "inspecao_recolhimento"],
        digital: ["inspecao_display", "inspecao_bateria"],
        laser: ["iluminacao_alvo", "inspecao_emissor_receptor"]
    };
    function iniciar() {
        const tipo = document.getElementById("id_tipo");
        if (!tipo) return;
        function atualizar() {
            const valor = tipo.value;
            const conhecido = ["fita_analogica", "fita_digital", "laser"].includes(valor);
            for (const [grupo, nomes] of Object.entries(grupos)) {
                const mostrar = !conhecido || (grupo === "fita" && valor !== "laser") || (grupo === "digital" && valor !== "fita_analogica") || (grupo === "laser" && valor === "laser");
                for (const nome of nomes) {
                    const campo = document.getElementById("id_" + nome);
                    const linha = campo && campo.closest(".form-row");
                    if (linha) linha.style.display = mostrar ? "" : "none";
                }
            }
        }
        tipo.addEventListener("change", atualizar);
        atualizar();
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
    else iniciar();
})();
