"""Testes unitários da camada servidor.py, sem exigir LM Studio ativo."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import servidor


class TestMontarMensagens(unittest.TestCase):
    def test_documento_vem_antes_da_instrucao(self):
        mensagens = servidor.montar_mensagens(
            "# Aula 1\\nConteúdo de exemplo.",
            "Faça um resumo.",
        )

        self.assertEqual(mensagens[0]["role"], "system")
        self.assertEqual(mensagens[1]["role"], "user")
        texto = mensagens[1]["content"]
        self.assertLess(
            texto.index("CONTEÚDO DO DOCUMENTO:"),
            texto.index("# Aula 1"),
        )
        self.assertLess(
            texto.index("# Aula 1"),
            texto.index("INSTRUÇÃO DA TAREFA:"),
        )
        self.assertTrue(texto.endswith("Faça um resumo."))
        self.assertNotIn("/no_think", texto)

    def test_rejeita_documento_vazio(self):
        with self.assertRaises(ValueError):
            servidor.montar_mensagens("  ", "Faça um resumo.")

    def test_rejeita_instrucao_vazia(self):
        with self.assertRaises(ValueError):
            servidor.montar_mensagens("Documento válido", " ")


class TestGerarResposta(unittest.TestCase):
    def test_retorna_resposta_e_metricas(self):
        completion = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Resumo de teste.")
                )
            ],
            usage=SimpleNamespace(prompt_tokens=120, completion_tokens=12),
        )
        cliente_fake = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kwargs: completion
                )
            )
        )

        with (
            patch.object(servidor, "_cliente", return_value=cliente_fake),
            patch.object(servidor.time, "perf_counter", side_effect=[10.0, 12.0]),
        ):
            resultado = servidor.gerar_resposta(
                "Conteúdo do caderno.",
                "Resuma.",
                modelo="modelo-falso",
            )

        self.assertEqual(resultado.resposta, "Resumo de teste.")
        self.assertEqual(resultado.tempo_total, 2.0)
        self.assertEqual(resultado.tokens_entrada, 120)
        self.assertEqual(resultado.tokens_saida, 12)
        self.assertEqual(resultado.tok_s, 6.0)
        self.assertEqual(resultado.modelo, "modelo-falso")
        self.assertFalse(resultado.tokens_saida_estimados)

    def test_rejeita_limite_de_saida_invalido(self):
        with self.assertRaises(ValueError):
            servidor.gerar_resposta("Documento", "Tarefa", max_tokens=0)


if __name__ == "__main__":
    unittest.main()
