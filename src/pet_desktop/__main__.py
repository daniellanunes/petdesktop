"""Ponto de entrada do pacote: ``python -m pet_desktop [--dev]``.

Sem ``--dev``, delega direto para ``pet_desktop.main.main()``.
Com ``--dev``, liga as ferramentas de ``pet_desktop.dev`` *antes* de importar
``main``, para que a instrumentação já esteja valendo quando a aplicação montar
o comportamento e consultar a barra de tarefas.
"""

from __future__ import annotations

import argparse
import logging
import sys


def _analisar_argumentos(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(
        prog="python -m pet_desktop",
        description="Pet que anda pela área de trabalho usando a barra de tarefas como chão.",
    )
    parser.add_argument(
        "--dev",
        action="store_true",
        help=(
            "modo de desenvolvimento: log DEBUG no console e em logs/dev.log, log de estados "
            "e da barra de tarefas, Ctrl+Alt+Q encerra, instância única."
        ),
    )
    # parse_known_args: argumentos desconhecidos seguem para main(), caso ele leia sys.argv.
    return parser.parse_known_args(argv)


def _codigo_saida(valor: object) -> int:
    return valor if isinstance(valor, int) else 0


def executar(argv: list[str] | None = None) -> int:
    args, restantes = _analisar_argumentos(sys.argv[1:] if argv is None else argv)
    sys.argv = [sys.argv[0], *restantes]

    if not args.dev:
        from pet_desktop.main import main

        return _codigo_saida(main())

    from pet_desktop import dev

    log = logging.getLogger("pet_desktop")
    try:
        sessao = dev.ativar()
    except dev.JaEmExecucaoError as erro:
        log.error("%s", erro)
        return 1

    try:
        from pet_desktop.main import main

        return _codigo_saida(main())
    except Exception:
        log.exception("pet_desktop terminou com erro não tratado.")
        return 1
    finally:
        sessao.encerrar()


if __name__ == "__main__":
    raise SystemExit(executar())
