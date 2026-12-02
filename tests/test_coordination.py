"""Pruebas de integración de la etapa 3 (requieren AgentPy instalado)."""
import pytest
import copy
from types import SimpleNamespace
import numpy as np
from src.model import run_episode
from pathlib import Path
from src.qlearning import load_policies
from src.blackboard import Blackboard
from src.rules import WorldState
from src.world import build_field, load_params


def make_blackboard():
    params = load_params(Path(__file__).resolve().parents[1] / "config" / "params.yaml")
    params["coordination"].update(params["architectures"]["improved"])
    field = build_field(params, rng=np.random.default_rng(1))
    world = WorldState(field, copy.deepcopy(params), np.random.default_rng(2))
    agents = [
        SimpleNamespace(tid=tractor.id, order=[], tractor=tractor, goal=None)
        for tractor in world.tractors
    ]
    model = SimpleNamespace(world=world, agents=agents)
    return model, Blackboard(model)


def test_tareas_de_tractor_incapacitado_se_reasignan():
    model, board = make_blackboard()
    world = model.world
    world.tractors[0].pos = (0, 0)
    world.tractors[0].fuel = 0
    board.claims = {cell: 1 for cell in world.field.sowable}

    board.auction()

    assert board.incapacitated(1)
    assert board.claims
    assert all(owner != 1 for owner in board.claims.values())
    unassigned = board.pending() - set(board.claims)
    assert unassigned <= {world.tractors[0].pos}


def test_estacion_ocupada_no_bloquea_sus_celdas_vecinas():
    model, board = make_blackboard()
    world = model.world
    world.O["G"] = 2
    adjacent = next(iter(board.station_access("G")))

    assert board._station_entry_allowed(1, adjacent)
    assert not board._station_entry_allowed(1, world.field.gas)


def test_reporte_bloqueo_26828_mantiene_progreso_y_reserva(tmp_path):
    import yaml

    config = load_params(Path(__file__).resolve().parents[1] / "config" / "params.yaml")
    config["sim"]["max_ticks"] = 790
    config_path = tmp_path / "params.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    policies = load_policies(POLICY_PATH)

    model, result = run_episode(
        "improved", 0.30, 26828,
        config_path=config_path,
        start_mode="random",
        q_enabled=True,
        q_training=False,
        q_policies=policies,
    )

    assert result["ticks"] == 790
    assert result["cobertura_pct"] > 77.4
    assert result["colisiones"] == 0
    assert result["acciones_rechazadas"] == 0
    assert all(
        not model.blackboard.incapacitated(tractor.id)
        for tractor in model.world.tractors
    )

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
