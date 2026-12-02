"""Modelo AgentPy: campo + 3 tractores. Parámetros del modelo (self.p):
    architecture     'baseline' | 'improved'
    obstacle_density fracción de rocas (sobrescribe el YAML)
    seed             semilla (AgentPy la usa para self.nprandom)
    config_path      ruta del YAML (opcional)
"""
from pathlib import Path
import copy
import agentpy as ap
from .agents import TractorAgent
from .improved import ImprovedTractor
from .blackboard import Blackboard
from .planner import strips, zigzag_order
from .rules import WorldState, objective
from .world import build_field, choose_start_positions, load_params, validate_params
from .qlearning import SeedPolicy

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "params.yaml"
AGENT_CLASSES = {"baseline": TractorAgent, "improved": ImprovedTractor}          # 'improved' llega en la etapa 3


class FarmModel(ap.Model):
    def setup(self):
        arch = self.p.get("architecture", "baseline")
        if arch not in AGENT_CLASSES:
            raise NotImplementedError(f"arquitectura '{arch}' aún no implementada")
        cfg = copy.deepcopy(load_params(self.p.get("config_path", DEFAULT_CONFIG)))
        cfg["coordination"].update(cfg["architectures"][arch])
        if "obstacle_density" in self.p:
            cfg["field"]["obstacle_density"] = float(self.p["obstacle_density"])
        start_mode = self.p.get("start_mode", "fixed")
        if start_mode not in ("fixed", "random"):
            raise ValueError("start_mode debe ser 'fixed' o 'random'")
        validate_params(cfg)
        self.cfg, self.arch = cfg, arch
        self.start_mode = start_mode
        if self.p.get('q_enabled', False) and arch != 'improved':
            raise ValueError('Q-learning requiere la arquitectura improved')
        if self.p.get('q_enabled', False):
            self.q_policies = self.p.get('q_policies') or [SeedPolicy(seed=i) for i in range(cfg['tractors']['count'])]
            if len(self.q_policies) != cfg['tractors']['count']:
                raise ValueError('Se requiere una política por tractor')
        protected_starts = cfg["tractors"]["starts"] if start_mode == "fixed" else ()
        field = build_field(cfg, rng=self.nprandom, protected_starts=protected_starts)
        n = cfg["tractors"]["count"]
        starts = choose_start_positions(field, cfg["tractors"]["starts"], n,
                                        self.nprandom, start_mode)
        cfg["tractors"]["starts"] = [list(cell) for cell in starts]
        self.start_positions = starts
        self.world = WorldState(field, cfg, rng=self.nprandom)
        self.agents = ap.AgentList(self, n, AGENT_CLASSES[arch])
        for i, (agent, cols) in enumerate(zip(self.agents, strips(field.size, n)), start=1):
            agent.tid = i
            agent.order = zigzag_order(cols, field)
        if arch == "improved":
            self.blackboard = Blackboard(self)
            self.blackboard.auction()

    def step(self):
        actions = {a.tid: a.decide() for a in self.agents}
        if self.arch == "improved":
            from .planner import step_cell
            from .world import DIRS
            intents = {tid: (action, step_cell(self.world.tractors[tid-1].pos, action) if action in DIRS else None) for tid, action in actions.items()}
            requested_actions = actions.copy()
            actions = self.blackboard.plan_moves(intents)            
            if (
                self.p.get("debug_fuel", False)
                #and 0 <= self.world.t <= 220
            ):
                w = self.world
                c = w.p["costs"]
                print( f"\n[TRACE] tick={w.t + 1} " f"G={w.O['G']} S={w.O['S']}" )
                for agent in self.agents:
                    tr = agent.tractor
                    tid = agent.tid

                    cost_to_g = w.field.min_cost(
                        tr.pos,
                        tr.direction,
                        w.field.gas,
                        c["move"],
                        c["turn"],
                    )
                    print(
                        f"[TRACE] {tr.name} "
                        f"pos={tr.pos} "
                        f"dir={tr.direction} "
                        f"fuel={tr.fuel:.2f} "
                        f"reserve={tr.fuel - cost_to_g:.2f} "
                        f"goal={agent.goal} "
                        f"requested={intents[tid]} "
                        f"approved={actions[tid]}"
                    )
        outcomes = self.world.step(actions)
        if self.arch == "improved":
            from .world import DIRS
            for agent in self.agents:
                tid = agent.tid
                wants_to_move = requested_actions[tid] in DIRS
                is_traveling = (
                    agent.goal in ("G", "S")
                    or agent.current_target is not None
                )
                was_blocked = (
                    actions[tid] == "esperar"
                    or outcomes[tid].status == "bloqueada"
                )
                if wants_to_move and is_traveling and was_blocked:
                    agent.blocked_moves += 1
                    self.blackboard.stalled_moves += 1
                else:
                    agent.blocked_moves = 0
        
        if self.p.get("debug_fuel", False):
            w = self.world
            c = w.p["costs"]

            for agent in self.agents:
                tr = agent.tractor

                cost_to_g = w.field.min_cost(
                    tr.pos,
                    tr.direction,
                    w.field.gas,
                    c["move"],
                    c["turn"],
                )

                reserve = tr.fuel - cost_to_g

                if reserve < -1e-8:
                    print(
                        f"[FUEL WARNING] "
                        f"tick={w.t} "
                        f"tractor={tr.name} "
                        f"pos={tr.pos} "
                        f"fuel={tr.fuel:.2f} "
                        f"cost_to_g={cost_to_g:.2f} "
                        f"reserve={reserve:.2f} "
                        f"goal={agent.goal} "
                        f"action={actions[agent.tid]}"
                    )

        if self.arch == "improved":
            self.blackboard.auction()
        if self.world.is_done() or self.world.t >= self.cfg["sim"]["max_ticks"]:
            self.stop()

    def update(self):
        w = self.world
        self.record("cobertura", 100.0 * float(w.M.sum()) / len(w.field.sowable))
        self.record("colisiones", w.collisions)

    def end(self):
        if self.p.get('q_enabled', False):
            for agent in self.agents:
                agent._q_observe(terminal=True)
        w, s = self.world, self.world.summary()
        for k, v in s.items():
            if isinstance(v, list):
                for i, x in enumerate(v, start=1):
                    self.report(f"{k}_T{i}", x)
            else:
                self.report(k, v)
        self.report("J", objective(s, self.cfg["objective_weights"]))
        self.report("completo", bool(w.is_done()))
        self.report("celdas_sembrables", len(w.field.sowable))
        self.report("obstaculos", len(w.field.obstacles))
        self.report("modo_inicio", self.start_mode)
        for i, (row, col) in enumerate(self.start_positions, start=1):
            self.report(f"inicio_T{i}_fila", row)
            self.report(f"inicio_T{i}_columna", col)
        if self.arch == "improved":
            self.report("subastas", self.blackboard.auctions)


def run_episode(architecture="baseline", density=0.0, seed=0, **extra):
    """Corre una simulación y devuelve (modelo, reporters como dict)."""
    m = FarmModel({"architecture": architecture, "obstacle_density": density, "seed": seed, **extra})
    res = m.run(display=False)
    return m, res.reporters.iloc[0].to_dict()
