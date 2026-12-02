"""Pizarrón: propiedad de tareas, planificación de movimientos y cesión de paso."""
from .planner import astar, step_cell
from .world import DIRS


class Blackboard:
    def __init__(self, model):
        self.model = model
        self.claims = {}
        self.reservations = {}
        self.station_queue = {'G': [], 'S': []}
        self.auctions = 0
        self.yields = 0
        self.stalled_moves = 0
        self.global_wait_ticks = 0
        self.recovery_active = False
        self.recovery_attempts = 0

    def pending(self):
        w = self.model.world
        return set(w.field.sowable) - {tuple(x) for x in zip(*w.M.nonzero())}

    def auction(self):
        """Asignación estable por franja; un tractor libre puede recibir trabajo pendiente."""
        w = self.model.world
        remaining = self.pending()
        self.claims = {c: owner for c, owner in self.claims.items() if c in remaining}
        stranded = {
            a.tid for a in self.model.agents
            if self.incapacitated(a.tid)
        }
        if stranded:
            self.claims = {
                cell: owner for cell, owner in self.claims.items()
                if owner not in stranded
            }
        if not self.claims and remaining:
            for a in self.model.agents:
                if a.tid in stranded:
                    continue
                for cell in a.order:
                    if cell in remaining:
                        self.claims[cell] = a.tid
                        self.auctions += 1
        # Si un tractor quedó sin energía fuera de G, sus tareas vuelven
        # a la subasta y se asignan a agentes que todavía pueden trabajar.
        unassigned = sorted(remaining - self.claims.keys())
        if unassigned:
            costs = w.p['costs']
            occupied = {t.pos for t in w.tractors}
            workload = {
                a.tid: sum(owner == a.tid for owner in self.claims.values())
                for a in self.model.agents
                if a.tid not in stranded
            }
            for cell in unassigned:
                bids = []
                for agent in self.model.agents:
                    if agent.tid in stranded:
                        continue
                    tr = agent.tractor
                    avoid = occupied - {tr.pos}
                    route = astar(w.field, tr.pos, tr.direction, cell,
                                  costs['move'], costs['turn'], avoid)
                    if route is None:
                        continue
                    bids.append((route[2] + workload[agent.tid] * 0.35,
                                 agent.tid))
                if bids:
                    _, owner = min(bids)
                    self.claims[cell] = owner
                    workload[owner] += 1
                    self.auctions += 1
        # Solo reasignar cuando un tractor realmente agotó su trabajo.
        idle = [
            a for a in self.model.agents
            if a.tid not in stranded
            and not any(v == a.tid for v in self.claims.values())
        ]
        for a in idle:
            donors = [(sum(v == b.tid for v in self.claims.values()), b)
                      for b in self.model.agents
                      if b.tid != a.tid and b.tid not in stranded]
            if not donors:
                continue
            count, donor = max(donors, key=lambda x: x[0])
            if count < 2:
                continue
            candidates = [c for c, owner in self.claims.items() if owner == donor.tid]
            costs = w.p['costs']
            bids = []
            for cell in candidates:
                route = astar(w.field, a.tractor.pos, a.tractor.direction, cell,
                              costs['move'], costs['turn'])
                if route:
                    bids.append((route[2], cell))
            if bids:
                for _, cell in sorted(bids)[:max(1, count // 4)]:
                    self.claims[cell] = a.tid
                    self.auctions += 1

    def target(self, tid):
        w = self.model.world
        tr = w.tractors[tid - 1]
        agent = self.model.agents[tid - 1]
        occupied = {other.pos for other in w.tractors if other.id != tid}
        all_choices = [
            cell for cell, owner in self.claims.items()
            if owner == tid and not w.M[cell] and cell not in occupied
        ]
        choices = [
            cell for cell in all_choices
            if w.t >= agent.blocked_target_until.get(cell, 0)
        ]
        if agent.current_target in choices:
            return agent.current_target
        if not choices:
            # Si todas las tareas restantes están enfriándose, vuelve a
            # intentar la próxima alcanzable en vez de dejar al tractor ocioso.
            choices = all_choices
            if not choices:
                agent.current_target = None
                return None
        costs = w.p['costs']
        avoid = occupied
        bids = [
            (route[2], cell)
            for cell in choices
            if (route := astar(w.field, tr.pos, tr.direction, cell,
                               costs['move'], costs['turn'], avoid)) is not None
        ]
        if not bids:
            # Si los tractores ocupan temporalmente todos los pasos de una
            # ruta, conserva un objetivo estáticamente alcanzable para que
            # Improved pueda solicitar una cesión y activar su recuperación.
            bids = [
                (route[2], cell)
                for cell in choices
                if (route := astar(w.field, tr.pos, tr.direction, cell,
                                   costs['move'], costs['turn'])) is not None
            ]
            if not bids:
                agent.current_target = None
                return None
        agent.current_target = min(bids)[1]
        return agent.current_target

    def release(self, tid):
        for c in [c for c, owner in self.claims.items() if owner == tid]:
            del self.claims[c]

    def incapacitated(self, tid):
        """Indica que el tractor no tiene combustible para dar un paso seguro hacia G."""
        w = self.model.world
        tr = w.tractors[tid - 1]
        if tr.pos == w.field.gas or tr.mode == 'terminado':
            return tr.mode == 'terminado'
        costs = w.p['costs']
        for direction, nxt in w.field.neighbors(tr.pos):
            step_cost = costs['move'] + (
                costs['turn'] if direction != tr.direction else 0.0
            )
            return_cost = w.field.min_cost(
                nxt, direction, w.field.gas, costs['move'], costs['turn']
            )
            if tr.fuel + 1e-8 >= step_cost + return_cost:
                return False
        return True
  
    def _fuel_safe(self, tid, direction, dest, margin=None):
        w = self.model.world
        tr = w.tractors[tid - 1]
        agent = self.model.agents[tid - 1]
        c = w.p['costs']

        step_cost = c['move'] + (
            c['turn'] if direction != tr.direction else 0.0
        )

        occupied = {
            other.pos for other in w.tractors
            if other.id != tid
        }
        route_home = astar(
            w.field, dest, direction, w.field.gas,
            c['move'], c['turn'], occupied,
        )
        # Los obstáculos dinámicos pueden desaparecer; si hoy bloquean la
        # ruta, la distancia estática sirve como cota inferior y las esperas
        # protegidas evitan consumir esa reserva mientras se libera el paso.
        return_cost = (
            route_home[2] if route_home is not None
            else w.field.min_cost(
                dest, direction, w.field.gas, c['move'], c['turn']
            )
        )

        if margin is None:
            margin = (
                0.0 if agent.goal == 'G'
                else w.p['refuel']['margin']
            )

        return (
            tr.fuel + 1e-8
            >= step_cost + return_cost + margin
        )
        
    def station_access(self, station):
        w = self.model.world

        pos = (
            w.field.gas
            if station == 'G'
            else w.field.seed_station
        )

        return {
            nxt
            for _, nxt in w.field.neighbors(pos)
        }

    def _station_entry_allowed(self, tid, dest, yielding=False):
        w = self.model.world
        agent = self.model.agents[tid - 1]

        for name, pos in (("G", w.field.gas), ("S", w.field.seed_station)):
            if dest != pos:
                continue

            if name == "G" and agent.goal != "G":
                if yielding:
                    return False

                if not self.recovery_active and any(
                    a.tid != tid and a.goal == "G"
                    for a in self.model.agents
                ):
                    return False

            if w.O[name] is not None and w.O[name] != tid:
                return False

        return True

    def station_exit(self, tid):
        """Desocupa G de inmediato tras recargar, sin entrar en otra posición ocupada.

        Elige un vecino que permita volver a G y que no sea otra estación.
        El coste de combustible de la maniobra es comprobado de nuevo en plan_moves.
        """
        w = self.model.world
        tr = w.tractors[tid - 1]
        occupied = {t.pos for t in w.tractors if t.id != tid}
        c = w.p['costs']
        options = []
        for direction, nxt in w.field.neighbors(tr.pos):
            if nxt in occupied or nxt == w.field.seed_station:
                continue
            cost = c['move'] + (c['turn'] if direction != tr.direction else 0)
            return_route = astar(
                w.field, nxt, direction, w.field.gas,
                c['move'], c['turn'], occupied,
            )
            return_cost = (
                return_route[2] if return_route is not None
                else w.field.min_cost(nxt, direction, w.field.gas,
                                      c['move'], c['turn'])
            )
            if tr.fuel < cost + return_cost + w.p['refuel']['margin']:
                continue
            # Preferir alejarse de la cola de G y no bloquear sus accesos.
            clearance = sum(abs(nxt[0]-t.pos[0])+abs(nxt[1]-t.pos[1])
                            for t in w.tractors if t.id != tid and t.mode != 'terminado')
            options.append((-clearance, cost, nxt, direction))
        return min(options)[3] if options else None
    
    def _movement_priority(self, tid):
        w = self.model.world
        tr = w.tractors[tid - 1]
        agent = self.model.agents[tid - 1]
        costs = w.p['costs']

        return_cost = w.field.min_cost(
            tr.pos,
            tr.direction,
            w.field.gas,
            costs['move'],
            costs['turn']
        )

        reserve = tr.fuel - return_cost

        return (
            0 if getattr(agent, 'station_departure', False)
            and tr.pos == w.field.gas else 1,
            0 if agent.goal == 'G' else 1,
            reserve,
            tid
        )


    def plan_moves(self, intents):
        """Reserva simultánea. Un bloqueo circular se rompe haciendo ceder al ocupante.

        Solo se autorizan movimientos que el motor puede ejecutar sin conflictos;
        las maniobras de cesión se hacen sobre celdas libres y nunca intercambian posiciones.
        """
        w = self.model.world
        self.recovery_active = (
            self.global_wait_ticks >= 4
            and w.O["G"] is None
            and any(a.goal == "G" for a in self.model.agents)
        )

        if self.recovery_active:
            self.recovery_attempts += 1

            if self.model.p.get("debug_fuel", False):
                print(
                    f"[RECOVERY] tick={w.t + 1} "
                    f"wait={self.global_wait_ticks}"
                )

        tractors = {t.id: t for t in w.tractors}
        occupied = {t.pos: t.id for t in w.tractors}
        actions = {tid: action for tid, (action, _) in intents.items()}
        destinations = {tid: cell for tid, (action, cell) in intents.items()
                        if action in DIRS and cell is not None}
        # Seguridad de combustible: nunca aceptar un movimiento de trabajo que
        # deje al tractor sin ruta energética de regreso a G. Para viajes a G
        # se permite reducir la reserva, pero nunca gastar más que lo disponible.
        for tid, dest in list(destinations.items()):
            if not self._fuel_safe(tid, actions[tid], dest):
                actions[tid] = 'esperar'
                self.model.agents[tid - 1].goal = 'G'

        destinations = {
            tid: cell
            for tid, cell in destinations.items()
            if actions[tid] in DIRS
        }
        approaching = [
            tid for tid, a in enumerate(self.model.agents, 1)
            if a.goal == "G" and tractors[tid].pos != w.field.gas
        ]

        if approaching and not self.recovery_active:
            for tid, dest in list(destinations.items()):
                if dest == w.field.gas and tid not in approaching:
                    actions[tid] = "esperar"

            destinations = {
                tid: cell for tid, cell in destinations.items()
                if actions[tid] in DIRS
            }

        for tid, dest in list(destinations.items()):
            if not self._station_entry_allowed(tid, dest):
                actions[tid] = 'esperar'

        destinations = {
            tid: cell
            for tid, cell in destinations.items()
            if actions[tid] in DIRS
        }
        # Evitar objetivos duplicados y ciclos de intercambio.
        for cell in set(destinations.values()):
            contenders = [
                tid for tid, dest in destinations.items()
                if dest == cell and actions[tid] in DIRS
            ]

            if len(contenders) <= 1:
                continue

            winner = min(
                contenders,
                key=self._movement_priority
            )

            for tid in contenders:
                if tid != winner:
                    actions[tid] = 'esperar'

        destinations = {
            tid: cell
            for tid, cell in destinations.items()
            if actions[tid] in DIRS
        }
        # La maniobra solo se aplica si el tractor que ocupa el paso no puede salir.
        # Una celda libre contigua permite desplazarlo sin cruzarse de frente.
        for tid in sorted(destinations):
            if actions[tid] not in DIRS:
                continue
            cell = destinations[tid]
            blocker = occupied.get(cell)
            if blocker is None or blocker == tid:
                continue
            other_dest = destinations.get(blocker) if actions.get(blocker) in DIRS else None
            if other_dest is not None and other_dest != tractors[tid].pos:
                continue
            actions[tid] = 'esperar'
            if actions.get(blocker) in ('cargar_G', 'cargar_S'):
                continue
            if actions.get(blocker) in DIRS:
                continue
            if tractors[blocker].mode == 'terminado':
                continue
            reserved = {destinations[k] for k in destinations if actions.get(k) in DIRS}
            for direction, nxt in w.field.neighbors(tractors[blocker].pos):
                if nxt in occupied or nxt in reserved:
                    continue
                if not self._station_entry_allowed(blocker, nxt, yielding=True):
                    continue
                if not self._fuel_safe(blocker, direction, nxt):
                    continue
                actions[blocker] = direction
                destinations[blocker] = nxt
                self.yields += 1
                break
        # Intercambio frontal: el tractor con menos urgencia cede lateralmente.
        # La prioridad es alcanzar G con combustible suficiente.
        for tid in sorted(destinations):
            if actions.get(tid) not in DIRS:
                continue
            owner = occupied.get(step_cell(tractors[tid].pos, actions[tid]))
            if owner is None or owner == tid or actions.get(owner) not in DIRS:
                continue
            if step_cell(tractors[owner].pos, actions[owner]) != tractors[tid].pos:
                continue
            urgent = lambda k: (
                self.model.agents[k-1].goal == "G",
                -tractors[k].fuel
            )
            yielder = min((tid, owner), key=urgent)
            if tractors[yielder].mode == 'terminado':
                continue
            reserved = {step_cell(tractors[k].pos, a) for k, a in actions.items()
                        if a in DIRS and k not in (tid, owner)}
            for direction, nxt in w.field.neighbors(tractors[yielder].pos):
                if nxt in occupied or nxt in reserved:
                    continue
                if not self._station_entry_allowed(yielder, nxt, yielding=True):
                    continue
                if not self._fuel_safe(yielder, direction, nxt):
                    continue
                
                actions[yielder] = direction
                destinations[yielder] = nxt
                self.yields += 1
                break
        # Validación final de todos los movimientos,
        # incluidas las maniobras de cesión.
        for tid, action in list(actions.items()):
            if action not in DIRS:
                continue

            dest = step_cell(tractors[tid].pos, action)

            if not self._station_entry_allowed(tid, dest):
                actions[tid] = 'esperar'
                continue

            if not self._fuel_safe(tid, action, dest):
                actions[tid] = 'esperar'
                self.model.agents[tid - 1].goal = 'G'
               
        # Resolver dependencias hasta punto fijo (incluidos swaps y cadenas detenidas).
        while True:
            moving = {tid: step_cell(tractors[tid].pos, a)
                      for tid, a in actions.items() if a in DIRS and tractors[tid].mode != 'terminado'}
            blocked = set()
            for tid, dest in moving.items():
                owner = occupied.get(dest)
                if owner is not None and owner not in moving:
                    blocked.add(tid)
                elif owner is not None and moving.get(owner) == tractors[tid].pos:
                    blocked.add(max(tid, owner))
            for dest in set(moving.values()):
                contenders = [
                    tid for tid, cell in moving.items()
                    if cell == dest
                ]

                if len(contenders) <= 1:
                    continue

                winner = min(
                    contenders,
                    key=self._movement_priority
                )

                blocked.update(
                    tid for tid in contenders
                    if tid != winner
                )
            if not blocked:
                break
            for tid in blocked:
                actions[tid] = 'esperar'
        self.reservations = {tid: step_cell(tractors[tid].pos, a)
                             for tid, a in actions.items() if a in DIRS}
        if (
            actions
            and all(a == "esperar" for a in actions.values())
            and self.pending()
        ):
            self.global_wait_ticks += 1
        else:
            self.global_wait_ticks = 0

        return actions
