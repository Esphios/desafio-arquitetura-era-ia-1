"""O prazo da aplicação em F1 e F4 vale mesmo com o gateway travado, sem resposta alguma."""
from stack import UNAVAILABLE, call_features, compose, restart_gateway


def test_gateway_travado_vira_503_dentro_do_prazo():
    compose("pause", "gateway")
    try:
        results = call_features("classify", "extract")
    finally:
        compose("unpause", "gateway")
        # Reiniciar descarta o que ficou na fila, que cairia no /admin/calls do cenário seguinte.
        restart_gateway()
    for task, (response, elapsed) in results.items():
        assert response.status_code == 503, f"{task}: {response.status_code} em {elapsed:.1f} s"
        assert response.json() == UNAVAILABLE, task
        assert elapsed <= 15, f"{task}: {elapsed:.1f} s"
