"""Testes da verificação de atualização (sem rede)."""

from __future__ import annotations

import json

import pytest

from pet_desktop.atualizacao import URL_RELEASES, VERSAO, comparar_versoes, interpretar_release


@pytest.mark.parametrize("a,b,esperado", [
    ("1.0.0", "1.0.0", 0),
    ("v1.0.0", "1.0.0", 0),
    ("1.0.0", "1.1.0", -1),
    ("v1.10.0", "v1.9.3", 1),
    ("2.0", "1.9.9", 1),
    ("v1.2.0-beta", "1.1.9", 1),
])
def test_comparar_versoes(a, b, esperado):
    assert comparar_versoes(a, b) == esperado


def test_comparar_versao_invalida():
    with pytest.raises(ValueError):
        comparar_versoes("abc", "1.0.0")


def _release(tag):
    return json.dumps({"tag_name": tag, "html_url": f"https://github.com/x/y/releases/tag/{tag}"})


def test_release_mais_novo_e_atualizacao():
    r = interpretar_release(_release("v9.0.0"), "1.0.0")
    assert r.status == "nova" and r.versao_remota == "9.0.0"
    assert r.url.endswith("/v9.0.0")


def test_release_igual_ou_mais_antigo_esta_atual():
    assert interpretar_release(_release("v1.0.0"), "1.0.0").status == "atual"
    assert interpretar_release(_release("v0.9.0"), "1.0.0").status == "atual"


def test_resposta_estranha_vira_erro():
    for dados in ("não é json", "{}", json.dumps({"tag_name": "sem-numero"})):
        r = interpretar_release(dados, "1.0.0")
        assert r.status == "erro" and r.url == URL_RELEASES


def test_versao_do_app_e_valida():
    assert comparar_versoes(VERSAO, "1.0.0") >= 0
