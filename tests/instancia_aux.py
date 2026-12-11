"""Processo auxiliar dos testes de instância única (outro processo, como um segundo clique no .exe).

    python -m tests.instancia_aux <nome> <pasta_trava> <reinicio 0|1> <segurar_s>

Imprime "primeira" (virou a instância que roda; segura a trava por `segurar_s` s) ou "saiu" (já havia outra).
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtCore import QCoreApplication  # noqa: E402

from app.gui.instancia_unica import InstanciaUnica, garantir_unica  # noqa: E402


def main() -> int:
    nome, pasta, reinicio, segurar = sys.argv[1], sys.argv[2], sys.argv[3] == "1", float(sys.argv[4])
    app = QCoreApplication([])  # noqa: F841
    inst = InstanciaUnica(nome, pasta)
    t0 = time.monotonic()
    if not garantir_unica(inst, reinicio=reinicio):
        print("saiu", flush=True)
        return 0
    print(f"primeira {time.monotonic() - t0:.1f}", flush=True)
    time.sleep(segurar)
    inst.liberar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
