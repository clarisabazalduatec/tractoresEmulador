
"""Diagnóstico reproducible de estancamientos; usa AgentPy real."""

import argparse
from collections import Counter
from pathlib import Path

from src.model import run_episode
from src.qlearning import load_policies
from src.planner import astar


def print_field(model):
    w = model.world
    f = w.field

    tractors = {
        t.pos: str(t.id)
        for t in w.tractors
    }

    print("\nMAPA FINAL:")
    print("    " + " ".join(f"{i:2}" for i in range(f.size)))

    for row in range(f.size):
        cells = []

        for col in range(f.size):
            pos = (row, col)

            if pos in tractors:
                symbol = tractors[pos]
            elif pos == f.gas:
                symbol = "G"
            elif pos == f.seed_station:
                symbol = "S"
            elif pos in f.obstacles:
                symbol = "#"
            elif w.M[pos]:
                symbol = "."
            else:
                symbol = "?"

            cells.append(f"{symbol:>2}")

        print(f"{row:2}  " + " ".join(cells))

    print("\n1/2/3 = Tractor")
    print("G/S   = Estaciones")
    print("#     = Obstáculo")
    print(".     = Sembrado")
    print("?     = Sin sembrar")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--density", type=float, default=0.10)
    parser.add_argument("--seed", type=int, default=4)

    parser.add_argument(
        "--start-mode",
        choices=("fixed", "random"),
        default="fixed",
    )

    parser.add_argument(
        "--q-learning",
        action="store_true",
    )

    parser.add_argument(
        "--policy",
        type=Path,
        default=Path("config/qlearning_demo_policies.json"),
    )

    parser.add_argument(
        "--log-size",
        type=int,
        default=30,
    )

    args = parser.parse_args()

    extra = {
        "start_mode": args.start_mode,
        "q_enabled": args.q_learning,
        "q_training": False,
        "debug_fuel": True,
    }

    if args.q_learning:
        extra["q_policies"] = load_policies(args.policy)

    model, result = run_episode(
        "improved",
        args.density,
        args.seed,
        **extra,
    )

    w = model.world
    f = w.field
    costs = w.p["costs"]

    print("\nESCENARIO:")
    print("Densidad:", args.density)
    print("Semilla:", args.seed)
    print("Modo de inicio:", args.start_mode)
    print("Q-learning:", args.q_learning)
    print("Posiciones iniciales:", model.start_positions)

    print("\nRESULTADO:")
    for key, value in result.items():
        print(f"{key}: {value}")

    print("\nESTACIONES:")
    print("G:", f.gas, "ocupante:", w.O["G"])
    print("S:", f.seed_station, "ocupante:", w.O["S"])

    print("\nTRACTORES:")

    for a in model.agents:
        t = a.tractor

        occupied = {
            other.pos
            for other in w.tractors
            if other.id != t.id
        }

        cost_to_g = f.min_cost(
            t.pos,
            t.direction,
            f.gas,
            costs["move"],
            costs["turn"],
        )

        target = model.blackboard.target(a.tid)

        if a.goal == "G":
            destination = f.gas
        elif a.goal == "S":
            destination = f.seed_station
        elif target is not None:
            destination = target
        else:
            destination = tuple(
                model.cfg["tractors"]["starts"][a.tid - 1]
            )

        route = astar(
            f,
            t.pos,
            t.direction,
            destination,
            costs["move"],
            costs["turn"],
            occupied,
        )

        unrestricted_route = astar(
            f,
            t.pos,
            t.direction,
            destination,
            costs["move"],
            costs["turn"],
        )

        print(f"\n--- {t.name} ---")
        print("Posición:", t.pos)
        print("Dirección:", t.direction)
        print("Modo:", t.mode)
        print("Combustible:", round(t.fuel, 2))
        print("Semillas:", t.seeds)
        print("Objetivo:", a.goal)
        print("Destino:", destination)
        print("Target:", target)
        print("Ticks inmóvil:", a.stalled)
        print("Costo para regresar a G:", round(cost_to_g, 2))
        print("Reserva energética:", round(t.fuel - cost_to_g, 2))
        print("Ruta evitando tractores:", route)
        print("Ruta ignorando tractores:", unrestricted_route)

        print(
            "Tareas asignadas:",
            sum(
                owner == a.tid
                for owner in model.blackboard.claims.values()
            ),
        )

    pending = model.blackboard.pending()

    print("\nPENDIENTES:", len(pending), sorted(pending))

    print(
        "PROPIETARIOS:",
        Counter(
            model.blackboard.claims.get(c)
            for c in pending
        ),
    )

    print("CESIONES:", model.blackboard.yields)
    print("RESERVAS:", model.blackboard.reservations)

    print_field(model)

    print("\nÚLTIMAS ACCIONES:")
    for item in w.log[-args.log_size:]:
        print(item)


if __name__ == "__main__":
    main()
