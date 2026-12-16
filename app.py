from __future__ import annotations

import hashlib
import math
from pathlib import Path

import streamlit as st

from documentos import (
    buscar_trechos,
    carregar_caderno,
    excluir_caderno,
    extrair_texto,
    limpar_texto,
    limitar_contexto,
    listar_cadernos,
    salvar_caderno,
)
from flashcards import exportar_anki_csv, gerar_flashcards
from gerarresumo import gerar_resumo
from gerarquiz import gerar_quiz
from servidor import ResultadoGeracao, gerar_resposta, testar_conexao


LIMITE_TOKENS_DOCUMENTO = 6000


def _preparar_documento(texto: str) -> tuple[str, bool, int]:
    texto_limitado, foi_truncado = limitar_contexto(
        texto,
        max_tokens=LIMITE_TOKENS_DOCUMENTO,
    )
    tokens_estimados = math.ceil(len(texto_limitado.split()) * 1.3)
    return texto_limitado, foi_truncado, tokens_estimados


def _chamar_modelo(prompt: str) -> dict[str, str]:
    documento, separador, instrucao = prompt.partition("\n\nTarefa:")
    if not separador:
        documento = prompt
        instrucao = "Siga exatamente a tarefa especificada no conteúdo acima."
    else:
        instrucao = instrucao.strip()

    resultado = gerar_resposta(documento, instrucao)
    st.session_state["ultima_geracao"] = resultado
    return {"resposta": resultado.resposta}


def _limpar_metricas() -> None:
    st.session_state["ultima_geracao"] = None


def _mostrar_metricas() -> None:
    resultado: ResultadoGeracao | None = st.session_state.get("ultima_geracao")
    if resultado is None:
        return

    col_tempo, col_velocidade, col_modelo = st.columns(3)
    col_tempo.metric("Tempo", resultado.tempo_formatado)
    sufixo = " (estimados)" if resultado.tokens_saida_estimados else ""
    col_velocidade.metric(
        "Velocidade",
        f"{resultado.tok_s:.2f} tok/s{sufixo}",
    )
    col_modelo.metric("Modelo", resultado.modelo)


def _carregar_upload(upload) -> None:
    dados = upload.getvalue()
    assinatura = hashlib.sha256(dados).hexdigest()
    if assinatura == st.session_state.get("assinatura_upload"):
        return

    st.session_state["assinatura_upload"] = assinatura
    st.session_state["documento_upload"] = None
    st.session_state["erro_upload"] = None
    try:
        texto = limpar_texto(extrair_texto(upload))
        st.session_state["documento_upload"] = {
            "nome": Path(upload.name).stem,
            "texto": texto,
        }
        st.session_state["documento_selecionado"] = "upload"
    except ValueError as erro:
        st.session_state["erro_upload"] = str(erro)


def _renderizar_sidebar() -> dict[str, str] | None:
    st.sidebar.header("Documento")
    upload = st.sidebar.file_uploader(
        "Enviar PDF, TXT ou Markdown",
        type=["pdf", "txt", "md"],
    )
    if upload is not None:
        _carregar_upload(upload)

    erro_upload = st.session_state.get("erro_upload")
    if erro_upload:
        st.sidebar.error(erro_upload)

    cadernos = listar_cadernos()
    opcoes: dict[str, tuple[str, str]] = {}
    documento_upload = st.session_state.get("documento_upload")
    if documento_upload:
        opcoes["upload"] = (
            f"Arquivo enviado: {documento_upload['nome']}",
            "upload",
        )
    for caminho in cadernos:
        chave = f"caderno:{caminho.resolve()}"
        opcoes[chave] = (f"Caderno: {caminho.stem}", str(caminho))

    if not opcoes:
        st.sidebar.info("Envie um documento para começar.")
        return None

    valores = list(opcoes)
    selecionado = st.session_state.get("documento_selecionado")
    if selecionado not in opcoes:
        selecionado = valores[0]
        st.session_state["documento_selecionado"] = selecionado

    chave_documento = st.sidebar.selectbox(
        "Documento ativo",
        options=valores,
        index=valores.index(selecionado),
        format_func=lambda chave: opcoes[chave][0],
        key="documento_selecionado",
    )

    if chave_documento == "upload":
        documento = documento_upload
    else:
        caminho = Path(opcoes[chave_documento][1])
        try:
            documento = {"nome": caminho.stem, "texto": carregar_caderno(caminho)}
        except OSError as erro:
            st.sidebar.error(f"Não foi possível abrir o caderno: {erro}")
            return None

    texto = documento["texto"]
    contexto, truncado, tokens = _preparar_documento(texto)
    st.sidebar.caption(
        f"Contexto usado: {tokens:,} / {LIMITE_TOKENS_DOCUMENTO:,} tokens estimados"
    )
    st.sidebar.progress(min(tokens / LIMITE_TOKENS_DOCUMENTO, 1.0))
    if truncado:
        st.sidebar.warning(
            "O texto excede o limite e será reduzido para preservar espaço para a resposta."
        )

    st.sidebar.divider()
    nome_caderno = st.sidebar.text_input(
        "Nome para salvar no caderno",
        value=documento["nome"],
        key=f"nome_caderno_{chave_documento}",
    )
    if st.sidebar.button("Salvar documento em cadernos", use_container_width=True):
        try:
            caminho_salvo = salvar_caderno(nome_caderno, texto)
            st.sidebar.success(f"Salvo em {caminho_salvo}")
            st.rerun()
        except OSError as erro:
            st.sidebar.error(f"Não foi possível salvar o documento: {erro}")

    if chave_documento != "upload" and st.sidebar.button(
        "Excluir caderno",
        use_container_width=True,
        type="secondary",
    ):
        try:
            excluir_caderno(caminho)
            for chave in (
                "documento_selecionado", "identificador_documento", "flashcards",
                "flashcard_indice", "flashcard_virado", "quiz", "quiz_corrigido",
                "resumo", "ultima_geracao", "pergunta_resposta", "pergunta_atual",
            ):
                st.session_state.pop(chave, None)
            for chave in list(st.session_state):
                if chave.startswith(("resposta_quiz_", "nome_caderno_")):
                    st.session_state.pop(chave, None)
            st.sidebar.success("Caderno excluído.")
            st.rerun()
        except OSError as erro:
            st.sidebar.error(f"Não foi possível excluir o caderno: {erro}")

    if st.sidebar.button("Testar conexão com LM Studio", use_container_width=True):
        conectado, mensagem = testar_conexao()
        if conectado:
            st.sidebar.success(mensagem)
        else:
            st.sidebar.error(mensagem)

    return {
        "nome": documento["nome"],
        "texto": contexto,
        "texto_completo": texto,
        "identificador": hashlib.sha256(texto.encode("utf-8")).hexdigest(),
    }


def _renderizar_flashcards(contexto: str) -> None:
    st.subheader("Flashcards")
    if st.button("Gerar flashcards", key="gerar_flashcards"):
        _limpar_metricas()
        st.session_state["flashcards"] = gerar_flashcards(contexto, _chamar_modelo)
        st.session_state["flashcard_indice"] = 0
        st.session_state["flashcard_virado"] = False

    flashcards = st.session_state.get("flashcards", [])
    if not flashcards:
        st.caption("Gere flashcards com base no documento ativo.")
        return

    primeiro = flashcards[0].get("frente", "")
    if primeiro.startswith(("Erro ao gerar", "Não foi possível gerar")):
        st.error(f"{primeiro}\n\n{flashcards[0].get('verso', '')}")
        _mostrar_metricas()
        return

    indice = st.session_state.get("flashcard_indice", 0)
    indice = min(indice, len(flashcards) - 1)
    cartao = flashcards[indice]
    st.caption(f"Cartão {indice + 1} de {len(flashcards)}")
    st.markdown(f"### {'Verso' if st.session_state.get('flashcard_virado') else 'Frente'}")
    texto = cartao["verso"] if st.session_state.get("flashcard_virado") else cartao["frente"]
    st.info(texto)

    col_anterior, col_virar, col_proximo = st.columns(3)
    if col_anterior.button("Anterior", disabled=indice == 0):
        st.session_state["flashcard_indice"] = indice - 1
        st.session_state["flashcard_virado"] = False
        st.rerun()
    if col_virar.button("Virar cartão"):
        st.session_state["flashcard_virado"] = not st.session_state.get(
            "flashcard_virado",
            False,
        )
        st.rerun()
    if col_proximo.button("Próximo", disabled=indice >= len(flashcards) - 1):
        st.session_state["flashcard_indice"] = indice + 1
        st.session_state["flashcard_virado"] = False
        st.rerun()

    st.download_button(
        "Exportar para Anki (CSV)",
        data=exportar_anki_csv(flashcards),
        file_name="flashcards.csv",
        mime="text/csv",
    )
    _mostrar_metricas()


def _renderizar_quiz(contexto: str) -> None:
    st.subheader("Quiz")
    if st.button("Gerar quiz", key="gerar_quiz"):
        _limpar_metricas()
        for indice in range(len(st.session_state.get("quiz", []))):
            st.session_state.pop(f"resposta_quiz_{indice}", None)
        st.session_state["quiz"] = gerar_quiz(contexto, _chamar_modelo)
        st.session_state["quiz_corrigido"] = False

    questoes = st.session_state.get("quiz", [])
    if not questoes:
        st.caption("Gere um quiz com base no documento ativo.")
        return

    primeira = questoes[0].get("pergunta", "")
    if primeira.startswith(("Erro ao gerar", "Não foi possível interpretar")):
        st.error(primeira)
        _mostrar_metricas()
        return

    with st.form("responder_quiz"):
        for indice, questao in enumerate(questoes):
            st.markdown(f"**{indice + 1}. {questao['pergunta']}**")
            st.radio(
                f"Resposta da questão {indice + 1}",
                options=questao["alternativas"],
                key=f"resposta_quiz_{indice}",
                label_visibility="collapsed",
            )
        corrigir = st.form_submit_button("Corrigir respostas")

    if corrigir:
        st.session_state["quiz_corrigido"] = True

    if st.session_state.get("quiz_corrigido"):
        acertos = 0
        for indice, questao in enumerate(questoes):
            resposta = st.session_state.get(f"resposta_quiz_{indice}", "")
            letra_escolhida = resposta[:1].upper()
            correta = questao["correta"].upper()
            if letra_escolhida == correta:
                acertos += 1
                st.success(f"Questão {indice + 1}: correta.")
            else:
                st.error(f"Questão {indice + 1}: correta: {correta}.")
            if questao.get("explicacao"):
                st.caption(questao["explicacao"])
        st.metric("Resultado", f"{acertos} / {len(questoes)}")

    _mostrar_metricas()


def _renderizar_resumo(contexto: str) -> None:
    st.subheader("Resumo")
    if st.button("Gerar resumo", key="gerar_resumo"):
        _limpar_metricas()
        st.session_state["resumo"] = gerar_resumo(contexto, _chamar_modelo)

    resumo = st.session_state.get("resumo")
    if not resumo:
        st.caption("Gere um resumo com base no documento ativo.")
        return
    if resumo.startswith("Erro ao gerar resumo:"):
        st.error(resumo)
    else:
        st.markdown(resumo)
        st.code(resumo, language=None)
    _mostrar_metricas()



def _renderizar_perguntar(documento: dict[str, str]) -> None:
    st.subheader("Perguntar")
    pergunta = st.text_area(
        "Faça uma pergunta sobre o documento",
        key="pergunta_atual",
        placeholder="Digite sua pergunta...",
    )
    if st.button("Perguntar", key="enviar_pergunta", disabled=not pergunta.strip()):
        _limpar_metricas()
        try:
            trechos = buscar_trechos(documento["texto_completo"], pergunta)
            resultado = gerar_resposta(trechos, pergunta.strip())
            st.session_state["pergunta_resposta"] = resultado.resposta
            st.session_state["ultima_geracao"] = resultado
        except Exception as erro:
            st.session_state["pergunta_resposta"] = f"Erro ao responder: {erro}"

    resposta = st.session_state.get("pergunta_resposta")
    if resposta:
        st.markdown(resposta)
        _mostrar_metricas()


def main() -> None:
    st.set_page_config(page_title="NotebookLM Local", page_icon="📚", layout="wide")
    st.title("NotebookLM Local")
    st.caption("Estude seus documentos com o modelo configurado no LM Studio.")

    documento = _renderizar_sidebar()
    identificador_documento = documento["identificador"] if documento else None
    if identificador_documento != st.session_state.get("identificador_documento"):
        for chave in (
            "flashcards",
            "flashcard_indice",
            "flashcard_virado",
            "quiz",
            "quiz_corrigido",
            "resumo",
            "ultima_geracao",
        ):
            st.session_state.pop(chave, None)
        for chave in list(st.session_state):
            if chave.startswith("resposta_quiz_"):
                st.session_state.pop(chave, None)
        st.session_state["identificador_documento"] = identificador_documento

    aba_flashcards, aba_quiz, aba_resumo, aba_perguntar = st.tabs(
        ["Flashcards", "Quiz", "Resumo", "Perguntar"]
    )

    if documento is None:
        st.info("Envie um documento ou selecione um caderno salvo na barra lateral.")
        return

    with st.expander(f"Documento ativo: {documento['nome']}"):
        st.text(documento["texto"])

    with aba_flashcards:
        _renderizar_flashcards(documento["texto"])
    with aba_quiz:
        _renderizar_quiz(documento["texto"])
    with aba_resumo:
        _renderizar_resumo(documento["texto"])
    with aba_perguntar:
        _renderizar_perguntar(documento)


if __name__ == "__main__":
    main()
