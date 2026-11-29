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

    def pending(self):
        w = self.model.world
        return set(w.field.sowable) - {tuple(x) for x in zip(*w.M.nonzero())}

    def auction(self):
        """Asignación estable por franja; un tractor libre puede recibir trabajo pendiente."""
        w = self.model.world
        remaining = self.pending()
        self.claims = {c: owner for c, owner in self.claims.items() if c in remaining}
        if not self.claims and remaining:
            for a in self.model.agents:
                for cell in a.order:
                    if cell in remaining:
                        self.claims[cell] = a.tid
                        self.auctions += 1
        # Solo reasignar cuando un tractor realmente agotó su trabajo.
        idle = [a for a in self.model.agents if not any(v == a.tid for v in self.claims.values())]
        for a in idle:
            donors = [(sum(v == b.tid for v in self.claims.values()), b)
                      for b in self.model.agents if b.tid != a.tid]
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
        choices = [c for c, owner in self.claims.items() if owner == tid and not w.M[c]]
        if not choices:
            return None
        costs = w.p['costs']
        def score(cell):
            route = astar(w.field, tr.pos, tr.direction, cell, costs['move'], costs['turn'])
            return route[2] if route else float('inf')
        return min(choices, key=lambda c: (score(c), c))

    def release(self, tid):
        for c in [c for c, owner in self.claims.items() if owner == tid]:
            del self.claims[c]
  
    def _fuel_safe(self, tid, direction, dest, margin=None):
        w = self.model.world
        tr = w.tractors[tid - 1]
        agent = self.model.agents[tid - 1]
        c = w.p['costs']

        step_cost = c['move'] + (
            c['turn'] if direction != tr.direction else 0.0
        )

        return_cost = w.field.min_cost(
            dest,
            direction,
            w.field.gas,
            c['move'],
            c['turn'],
        )

        if margin is None:
            margin = (
                0.0 if agent.goal == 'G'
                else w.p['refuel']['margin'] + 2.0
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
        stations = {
            'G': w.field.gas,
            'S': w.field.seed_station
        }
        for name, pos in stations.items():
            owner = w.O[name]
            if dest == pos:
                if name == 'G' and agent.goal != 'G':
                    approaching = any(
                        a.tid != tid and a.goal == 'G'
                        for a in self.model.agents
                    )
                    if approaching:
                        return False
                    if yielding:
                        return False
            if owner is None or owner == tid:
                continue
            if dest == pos:
                return False
            if dest in self.station_access(name):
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
            if tr.fuel < cost + w.field.min_cost(nxt, direction, w.field.gas,
                                                   c['move'], c['turn']) + 2:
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
        # No permitir que un tractor que NO está reabasteciéndose entre en G
        # cuando otro tractor necesita la estación. Evita ocupar el recurso
        # compartido como simple atajo de navegación.
        approaching = [tid for tid, a in enumerate(self.model.agents, 1)
                       if a.goal == 'G' and tractors[tid].pos != w.field.gas]
        if approaching:
            for tid, dest in list(destinations.items()):
                if dest == w.field.gas and tid not in approaching:
                    actions[tid] = 'esperar'
            destinations = {tid: cell for tid, cell in destinations.items()
                            if actions[tid] in DIRS}
            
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
                continue  # movimiento de seguimiento válido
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
            urgent = lambda k: (self.model.agents[k-1].goal == 'G', -tractors[k].fuel)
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
               
        for tid, action in list(actions.items()):
            if action not in DIRS:
                continue

            dest = step_cell(
                tractors[tid].pos,
                action
            )

            if dest != w.field.gas:
                continue

            access = self.station_access('G')

            for other_tid, other_action in list(actions.items()):
                if other_tid == tid:
                    continue

                if other_action not in DIRS:
                    continue

                other_dest = step_cell(
                    tractors[other_tid].pos,
                    other_action
                )

                if other_dest in access:
                    actions[other_tid] = 'esperar'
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
        return actions
