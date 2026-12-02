(function () {
    "use strict";

    function iniciar() {
        const select = document.getElementById("id_padroes_selecionados");
        if (!select || select.dataset.dropdownReady === "true") return;
        select.dataset.dropdownReady = "true";

        const wrapper = document.createElement("div");
        wrapper.className = "padroes-dropdown";
        const button = document.createElement("button");
        button.type = "button";
        button.className = "padroes-dropdown__button";
        button.setAttribute("aria-haspopup", "listbox");
        button.setAttribute("aria-expanded", "false");
        const label = document.createElement("span");
        const arrow = document.createElement("span");
        arrow.className = "padroes-dropdown__arrow";
        arrow.setAttribute("aria-hidden", "true");
        button.append(label, arrow);

        const panel = document.createElement("div");
        panel.className = "padroes-dropdown__panel";
        panel.hidden = true;
        const search = document.createElement("input");
        search.type = "search";
        search.className = "padroes-dropdown__search";
        search.placeholder = "Pesquisar padrões...";
        search.setAttribute("aria-label", "Pesquisar padrões");
        const list = document.createElement("div");
        list.className = "padroes-dropdown__options";
        panel.append(search, list);
        select.parentNode.insertBefore(wrapper, select);
        wrapper.append(button, panel, select);
        select.classList.add("padroes-dropdown__native");

        function atualizarLabel() {
            const escolhidos = Array.from(select.selectedOptions);
            label.textContent = escolhidos.length ? escolhidos.map(o => o.text).join(", ") : "Selecione os padrões";
            button.title = label.textContent;
        }
        function montarLista() {
            list.replaceChildren();
            Array.from(select.options).forEach(option => {
                if (!option.value) return;
                const linha = document.createElement("label");
                linha.className = "padroes-dropdown__option";
                linha.dataset.search = option.text.toLocaleLowerCase("pt-BR");
                const check = document.createElement("input");
                check.type = "checkbox";
                check.checked = option.selected;
                check.addEventListener("change", () => {
                    option.selected = check.checked;
                    select.dispatchEvent(new Event("change", { bubbles: true }));
                    atualizarLabel();
                });
                const texto = document.createElement("span");
                texto.textContent = option.text;
                linha.append(check, texto);
                list.append(linha);
            });
        }
        function fechar() {
            panel.hidden = true;
            button.setAttribute("aria-expanded", "false");
        }
        button.addEventListener("click", () => {
            panel.hidden = !panel.hidden;
            button.setAttribute("aria-expanded", String(!panel.hidden));
            if (!panel.hidden) { montarLista(); search.value = ""; search.focus(); }
        });
        search.addEventListener("input", () => {
            const termo = search.value.trim().toLocaleLowerCase("pt-BR");
            list.querySelectorAll(".padroes-dropdown__option").forEach(linha => {
                linha.hidden = !linha.dataset.search.includes(termo);
            });
        });
        document.addEventListener("click", event => { if (!wrapper.contains(event.target)) fechar(); });
        document.addEventListener("keydown", event => { if (event.key === "Escape") fechar(); });
        select.addEventListener("change", atualizarLabel);
        montarLista();
        atualizarLabel();
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
    else iniciar();
})();
