"""Pruebas de integración de la etapa 3 (requieren AgentPy instalado)."""
import pytest
from src.model import run_episode
from pathlib import Path
from src.qlearning import load_policies

@pytest.mark.parametrize('density', [0.0, 0.05, 0.10])
def test_improved_safety(density):
    model, result = run_episode('improved', density, 8)
    assert result['colisiones'] == 0
    assert result['resiembras'] == 0
    assert result['acciones_rechazadas'] == 0
    assert len(set(t.pos for t in model.world.tractors)) == 3

@pytest.mark.parametrize('seed', [1, 8, 42])
def test_improved_coverage(seed):
    _, result = run_episode('improved', 0.05, seed)
    assert result['completo'], f"bloqueo: seed={seed}, cobertura={result['cobertura_pct']}"


def test_improved_regression_seed_4_density_10():
    _, result = run_episode('improved', 0.10, 4)
    assert result['completo'], result
    assert result['cobertura_pct'] == 100
    assert result['colisiones'] == 0
    assert result['resiembras'] == 0
    assert result['acciones_rechazadas'] == 0

@pytest.mark.parametrize('density,seed', [(0.05,16), (0.10,4), (0.10,6), (0.10,12)])
def test_regresion_reserva_combustible(density, seed):
    _, result = run_episode('improved', density, seed)
    assert result['completo'], result
    assert result['colisiones'] == 0
    assert result['resiembras'] == 0
    assert result['acciones_rechazadas'] == 0

@pytest.mark.parametrize('density,seed', [(0.05,3), (0.05,16), (0.10,10)])
def test_regresion_bloqueo_estacion(density, seed):
    _, result = run_episode('improved', density, seed)
    assert result['completo'], result
    assert result['acciones_rechazadas'] == 0
    assert result['colisiones'] == 0
    assert result['resiembras'] == 0

POLICY_PATH = (
    Path(__file__).resolve().parents[1]
    / "config"
    / "qlearning_demo_policies.json"
)

@pytest.mark.parametrize(
    "density,seed,q_enabled",
    [
        (0.00, 50013, False),
        (0.05, 50002, False),
        (0.05, 50016, False),
        (0.10, 50012, False),
        (0.10, 50017, False),
        (0.00, 50002, True),
        (0.00, 50013, True),
        (0.10, 50017, True),
        (0.05, 50009, True),
        (0.05, 50015, False),
        (0.05, 50015, True),
        (0.10, 50016, False),
        (0.10, 50016, True),
        (0.10, 50019, False),
    ],
)
def test_regresion_inicios_aleatorios(
    density, seed, q_enabled
):
    extra = {
        "start_mode": "random",
        "q_enabled": q_enabled,
        "q_training": False,
    }

    if q_enabled:
        extra["q_policies"] = load_policies(POLICY_PATH)

    model, result = run_episode(
        "improved", density, seed, **extra
    )

    assert result["colisiones"] == 0, result
    assert result["resiembras"] == 0, result
    assert result["acciones_rechazadas"] == 0, result

    assert len({
        t.pos for t in model.world.tractors
    }) == 3

    assert result["completo"], (
        f"Bloqueo: density={density}, "
        f"seed={seed}, "
        f"q_learning={q_enabled}, "
        f"coverage={result['cobertura_pct']}, "
        f"ticks={result['ticks']}"
    )

    assert result["cobertura_pct"] == 100
    assert result["ticks"] <= model.cfg["sim"]["max_ticks"]
