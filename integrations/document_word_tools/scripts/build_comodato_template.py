from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "templates_docx" / "comodato_equipamentos.docx"


def main() -> None:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    h1 = styles["Heading 1"]
    h1.font.name = "Calibri"
    h1.font.size = Pt(16)
    h1.font.color.rgb = RGBColor(0x2E, 0x74, 0xB5)
    h1.paragraph_format.space_before = Pt(16)
    h1.paragraph_format.space_after = Pt(8)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("INSTRUMENTO DE COMODATO DE EQUIPAMENTOS")
    run.bold = True
    run.font.size = Pt(14)

    add_party_block(doc)
    add_intro(doc)
    add_clause(doc, "1 - DO OBJETO", [
        "1.1. O objeto do presente instrumento e a transferencia, pela COMODANTE ao(a) COMODATARIO(A), dos direitos de uso e gozo dos equipamentos descritos a seguir (\"Equipamentos\"):"
    ])
    add_equipment_block(doc)
    add_clause(doc, "2 - DO USO", [
        "2.1. Os equipamentos objeto deste Instrumento deverao ser utilizados somente pelo(a) COMODATARIO(A) no exercicio das atividades previstas no Contrato de Trabalho firmado entre a COMODANTE e o(a) COMODATARIO(A), nao devendo ser utilizados para fins pessoais."
    ])
    add_clause(doc, "3 - DAS OBRIGACOES DA COMODATARIA", [
        "3.1. O(A) COMODATARIO(A) se obriga a zelar pela guarda e manutencao dos Equipamentos, utilizando-os conforme as orientacoes da COMODANTE.",
        "3.2. E vedado ao(a) COMODATARIO(A) ceder, emprestar ou transferir os Equipamentos a terceiros.",
        "3.3. O(A) COMODATARIO(A) devera comunicar imediatamente a COMODANTE quaisquer defeitos que surgirem nos Equipamentos, para que esta providencie a manutencao adequada.",
    ])
    add_clause(doc, "4 - DA DEVOLUCAO", [
        "4.1. A COMODANTE podera, a qualquer tempo, solicitar a devolucao dos Equipamentos, sendo que o(a) COMODATARIO(A) se obriga a devolver imediatamente os Equipamentos a COMODANTE quando forem por esta requisitados, em pleno funcionamento e nas exatas condicoes em que estavam quando foram entregues, salvo o desgaste natural pelo uso correto do equipamento.",
        "4.1.1. Caso qualquer dos Equipamentos nao seja devolvido ou seja devolvido com avarias, o(a) COMODATARIO(A) fica obrigado(a) a ressarcir a COMODANTE o valor do referido equipamento, no prazo maximo de 5 (cinco) dias contados da data estabelecida para a devolucao do Equipamento.",
        "4.1.2. Em caso de perda ou deterioracao do(s) equipamento(s) ocasionado por motivos de caso fortuito ou forca maior (roubo, furto, extravio, entre outros), o(a) COMODATARIO(A) devera apresentar a COMODANTE copia do boletim de ocorrencia notificando o ocorrido, sob pena de responder pelo valor do equipamento, podendo a COMODANTE efetuar o referido desconto da folha de pagamento do(a) COMODATARIO(A).",
        "4.1.2.1. Para fins do disposto na clausula 4.1.2 acima, somente serao aceitos boletins de ocorrencia formalizados de maneira presencial nos orgaos da seguranca publica competentes, nao sendo valida a apresentacao de boletim de ocorrencia realizado de forma eletronica.",
    ])
    add_clause(doc, "5 - VIGENCIA E RESCISAO", [
        "5.1. O presente instrumento vigorara por prazo indeterminado, podendo ser rescindido mediante acordo entre as Partes, ou quando houver a resolucao do Contrato de Trabalho firmado entre a COMODANTE e o(a) COMODATARIO(A)."
    ])
    add_clause(doc, "6 - DO FORO", [
        "6.1. As partes elegem o foro da comarca de Sao Paulo/SP para dirimir qualquer controversia oriunda do presente instrumento."
    ])
    add_signature_block(doc)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


def add_party_block(doc: Document) -> None:
    p = doc.add_paragraph()
    p.add_run("COMODANTE: ").bold = True
    p.add_run("{{ comodante_nome }}, com sede em {{ comodante_endereco }}, inscrita no CNPJ sob o no {{ comodante_cnpj }}; e, de outro lado,")

    p = doc.add_paragraph()
    p.add_run("COMODATARIO(A): ").bold = True
    p.add_run("{{ comodatario_nome }}, portador(a) do RG no {{ comodatario_rg }} e inscrito(a) no CPF/MF sob o no {{ comodatario_cpf }}, residente e domiciliado(a) na {{ comodatario_endereco }}.")


def add_intro(doc: Document) -> None:
    doc.add_paragraph(
        "Resolvem as partes acima qualificadas firmar o presente Instrumento de Comodato de Equipamentos, que se regera pelas clausulas seguintes:"
    )


def add_clause(doc: Document, heading: str, paragraphs: list[str]) -> None:
    doc.add_heading(heading, level=1)
    for text in paragraphs:
        doc.add_paragraph(text)


def add_equipment_block(doc: Document) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(6)
    paragraph.paragraph_format.space_after = Pt(10)
    run = paragraph.add_run("{{ bloco_ativos }}")
    run.bold = True
    run.font.size = Pt(13)


def add_signature_block(doc: Document) -> None:
    doc.add_paragraph("Por estarem assim contratados, firmam o presente instrumento em duas vias de igual teor, juntamente com 2 (duas) testemunhas.")
    date = doc.add_paragraph()
    date.alignment = WD_ALIGN_PARAGRAPH.CENTER
    date.add_run("{{ cidade }}, {{ dia }} de {{ mes }} de {{ ano }}")

    doc.add_paragraph("")
    table = doc.add_table(rows=2, cols=2)
    table.autofit = True
    table.cell(0, 0).text = "__________________________________\nCOMODANTE\n{{ comodante_nome }}"
    table.cell(0, 1).text = "__________________________________\nCOMODATARIO(A)\n{{ comodatario_nome }}"
    table.cell(1, 0).text = "__________________________________\nTestemunha 1\nNome:\nCPF:"
    table.cell(1, 1).text = "__________________________________\nTestemunha 2\nNome:\nCPF:"

    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER


if __name__ == "__main__":
    main()
