import re
from pathlib import Path
from typing import Any

import pymupdf


def extrair_texto(arquivo: str | Path | Any) -> str:
    """Extrai o texto de um arquivo .pdf, .txt ou .md (caminho local ou upload do Streamlit)."""
    if isinstance(arquivo, (str, Path)):
        caminho = Path(arquivo)
        extensao = caminho.suffix.lower()

        if extensao == ".pdf":
            with pymupdf.open(caminho) as doc:
                texto = "\n".join(pagina.get_text() for pagina in doc)
        elif extensao in {".txt", ".md"}:
            texto = caminho.read_text(encoding="utf-8", errors="replace")
        else:
            raise ValueError(f"Formato não suportado: {extensao}")
    else:
        extensao = Path(arquivo.name).suffix.lower()
        dados = arquivo.getvalue()

        if extensao == ".pdf":
            with pymupdf.open(stream=dados, filetype="pdf") as doc:
                texto = "\n".join(pagina.get_text() for pagina in doc)
        elif extensao in {".txt", ".md"}:
            texto = dados.decode("utf-8", errors="replace")
        else:
            raise ValueError(f"Formato não suportado: {extensao}")

    if not texto.strip():
        raise ValueError("Não foi possível extrair texto do arquivo.")

    return texto


def limpar_texto(texto: str) -> str:
    """Corrige quebras de palavras com hífen e limpa espaços/linhas extras."""
    texto = texto.replace("\r\n", "\n")
    texto = re.sub(r"(\w)-\s*\n(\w)", r"\1\2", texto)
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def limitar_contexto(texto: str, max_tokens: int = 6000) -> tuple[str, bool]:
    """Estima tokens (palavras * 1.3) e trunca preservando as quebras de linha."""
    palavras = texto.split()
    if int(len(palavras) * 1.3) <= max_tokens:
        return texto, False

    limite_palavras = int(max_tokens / 1.3)
    linhas_finais = []
    total_palavras = 0

    for linha in texto.splitlines():
        palavras_linha = linha.split()
        if total_palavras + len(palavras_linha) > limite_palavras:
            restantes = limite_palavras - total_palavras
            if restantes > 0:
                linhas_finais.append(" ".join(palavras_linha[:restantes]))
            break
        linhas_finais.append(linha)
        total_palavras += len(palavras_linha)

    return "\n".join(linhas_finais).strip(), True


def buscar_trechos(
    texto: str,
    pergunta: str,
    max_trechos: int = 5,
    palavras_por_trecho: int = 400,
) -> str:
    """Seleciona os trechos mais relevantes do texto com base nos termos da pergunta."""
    if len(texto.split()) <= max_trechos * palavras_por_trecho:
        return texto

    blocos: list[str] = []
    bloco_atual: list[str] = []
    palavras_no_bloco = 0

    for linha in texto.splitlines():
        palavras_linha = linha.split()
        if not palavras_linha:
            continue
        if bloco_atual and palavras_no_bloco + len(palavras_linha) > palavras_por_trecho:
            blocos.append("\n".join(bloco_atual))
            bloco_atual = [linha]
            palavras_no_bloco = len(palavras_linha)
        else:
            bloco_atual.append(linha)
            palavras_no_bloco += len(palavras_linha)

    if bloco_atual:
        blocos.append("\n".join(bloco_atual))

    termos = {p for p in re.findall(r"\w+", pergunta.lower()) if len(p) > 3}
    pontuados = [
        (sum(1 for termo in termos if termo in bloco.lower()), i)
        for i, bloco in enumerate(blocos)
    ]

    if not termos or max(p for p, _ in pontuados) == 0:
        selecionados = blocos[:max_trechos]
    else:
        top = sorted(pontuados, key=lambda x: (-x[0], x[1]))[:max_trechos]
        indices = sorted(i for _, i in top)
        selecionados = [blocos[i] for i in indices]

    return "\n\n---\n\n".join(selecionados)


def salvar_caderno(nome: str, conteudo: str, pasta: str = "cadernos") -> Path:
    """Salva o conteúdo em um arquivo .md dentro da pasta informada."""
    diretorio = Path(pasta)
    diretorio.mkdir(parents=True, exist_ok=True)

    nome_base = nome.removesuffix(".md").strip()
    nome_limpo = re.sub(r"[^\w\s-]", "", nome_base)
    nome_limpo = re.sub(r"\s+", "_", nome_limpo).strip("_") or "caderno"

    caminho = diretorio / f"{nome_limpo}.md"
    caminho.write_text(conteudo, encoding="utf-8")
    return caminho


def listar_cadernos(pasta: str = "cadernos") -> list[Path]:
    """Lista todos os arquivos .md salvos na pasta de cadernos."""
    diretorio = Path(pasta)
    if not diretorio.exists():
        return []
    return sorted(diretorio.glob("*.md"))


def carregar_caderno(caminho: str | Path) -> str:
    """Lê e retorna o conteúdo de um caderno em UTF-8."""
    return Path(caminho).read_text(encoding="utf-8")


def excluir_caderno(caminho: str | Path) -> None:
    """Remove um arquivo de caderno, se ele existir."""
    Path(caminho).unlink(missing_ok=True)


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Uso: python documentos.py <arquivo> [pergunta]")
        sys.exit(1)

    caminho_arquivo = Path(sys.argv[1])
    texto_bruto = extrair_texto(caminho_arquivo)
    texto_limpo = limpar_texto(texto_bruto)

    destino = salvar_caderno(caminho_arquivo.stem, texto_limpo)
    print(f"Caderno salvo em: {destino} ({len(texto_limpo.split())} palavras)")

    if len(sys.argv) >= 3:
        pergunta = sys.argv[2]
        trechos = buscar_trechos(texto_limpo, pergunta)
        print(f"Trechos selecionados: {len(trechos)} caracteres, {len(trechos.split())} palavras")