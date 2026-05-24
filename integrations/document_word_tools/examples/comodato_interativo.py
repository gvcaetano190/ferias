from __future__ import annotations

from document_word_tools import executar_tool_documento


COMODANTE_PADRAO = {
    "comodante_nome": "FM IMPRESSOS PERSONALIZADOS LTDA.",
    "comodante_endereco": "Rua Joao Ferreira de Camargo, 714, Tambore, Barueri/SP, CEP: 06460-060",
    "comodante_cnpj": "13.555.994/0001-54",
}


def main() -> None:
    print("Gerador de Comodato de Equipamentos")
    print("")

    dados = {
        **COMODANTE_PADRAO,
        "nome_colaborador_arquivo": perguntar_obrigatorio("Nome do colaborador para o nome do arquivo"),
    }

    ativos = []
    while True:
        print("")
        print(f"Ativo {len(ativos) + 1}")
        modelo = perguntar_obrigatorio("Modelo do ativo")
        hostname = perguntar_obrigatorio("Hostname do ativo")
        st = perguntar_obrigatorio("Qual e o ST / Service Tag")
        acessorios = perguntar_opcional("Acessorios, se tiver")

        ativos.append(
            {
                "modelo": modelo,
                "hostname": hostname,
                "st": st,
                "acessorios": acessorios,
            }
        )

        if not perguntar_sim_nao("Tem mais algum ativo?"):
            break

    resultado = executar_tool_documento(
        "criar_termo_comodato",
        {
            "nome_colaborador": dados["nome_colaborador_arquivo"],
            "ativos": ativos,
        },
    )

    print("")
    print("Resultado:")
    for chave, valor in resultado.items():
        print(f"{chave}: {valor}")


def perguntar_obrigatorio(label: str) -> str:
    while True:
        valor = input(f"{label}: ").strip()
        if valor:
            return valor
        print("Esse campo e obrigatorio.")


def perguntar_opcional(label: str) -> str:
    return input(f"{label} (opcional): ").strip()


def perguntar_com_padrao(label: str, padrao: str) -> str:
    valor = input(f"{label} [{padrao}]: ").strip()
    return valor or padrao


def perguntar_sim_nao(label: str) -> bool:
    while True:
        valor = input(f"{label} [s/n]: ").strip().lower()
        if valor in {"s", "sim"}:
            return True
        if valor in {"n", "nao", "não"}:
            return False
        print("Responda com s ou n.")


if __name__ == "__main__":
    main()
