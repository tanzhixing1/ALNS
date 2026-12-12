"""Four destroy and four repair operators sharing one evaluation model."""

from dataclasses import dataclass

DESTROY_NAMES = ("random", "cascade", "worst", "related")
REPAIR_NAMES = ("greedy", "drone_first", "local_greedy", "regret2")
ACTION_NAMES = tuple(f"{d}+{r}" for d in DESTROY_NAMES for r in REPAIR_NAMES)


@dataclass(frozen=True)
class Insertion:
    kind: str
    node: int
    route_id: int = -1
    position: int = -1
    launch: int = -1
    recover: int = -1
    hub: int = -1


def apply_insertion(state, action):
    if action.kind == "truck":
        state.truck(action.route_id)["path"].insert(action.position, action.node)
    elif action.kind == "drone_existing":
        drone = next(r for r in state.routes if r["type"] == "drone" and r["id"] == action.route_id)
        drone["path"].insert(action.position, action.node)
    elif action.kind == "new_truck":
        truck = state.new_vehicle("truck", hub=action.hub)
        truck["path"] = [action.hub, action.node, action.hub]
    elif action.kind in {"drone", "new_carrier"}:
        truck = state.new_vehicle("truck", hub=action.hub) if action.kind == "new_carrier" else state.truck(action.route_id)
        drone = state.new_vehicle("drone", carrier=truck["id"], launch_node=action.launch, recover_node=action.recover)
        drone["path"] = [action.launch, action.node, action.recover]
    else:
        raise ValueError(action.kind)


def _candidate_cost(state, action):
    """Evaluate a temporary insertion; always restore paths and vehicle counters."""
    counters = state._next_id.copy()
    route = None
    if action.kind == "truck":
        route = state.truck(action.route_id)
    elif action.kind == "drone_existing":
        route = next(r for r in state.routes if r["type"] == "drone" and r["id"] == action.route_id)
    backup = route["path"][:] if route is not None else None
    size = len(state.routes)
    try:
        apply_insertion(state, action)
        return state.objective()
    finally:
        if route is not None:
            route["path"] = backup
        for added in list(state.routes[size:]):
            if added["type"] == "drone":
                state.remove_drone(added)
            elif added in state.routes:
                state.routes.remove(added)
        state._next_id = counters


def insertion_options(state, node, *, local_truck=None):
    data = state.data
    required = data.required_hubs(node)
    allowed = lambda truck: not required or required == {truck["path"][0]}
    trucks = [r for r in state.routes if r["type"] == "truck" and allowed(r)
              and (local_truck is None or r["id"] == local_truck)]
    options = []
    for truck in trucks:
        if not data.drone_only(node):
            for pos in range(1, len(truck["path"])):
                options.append(Insertion("truck", node, truck["id"], pos))
        attached = [r for r in state.routes if r["type"] == "drone" and r.get("carrier") == truck["id"]]
        # Each stored drone is one physical drone with one sortie. The upper
        # bound is deliberately conservative; no implicit reuse is assumed.
        if len(attached) < truck["max_drones"]:
            for a, b in zip(truck["path"], truck["path"][1:]):
                options.append(Insertion("drone", node, truck["id"], launch=a, recover=b))
        for drone in attached:
            if state.anchors(drone, truck) is not None:
                for pos in range(1, len(drone["path"])):
                    options.append(Insertion("drone_existing", node, drone["id"], pos))
    hub = data.preferred_hub(node)
    if not data.drone_only(node):
        options.append(Insertion("new_truck", node, hub=hub))
    if data.max_drones_per_truck > 0:
        options.append(Insertion("new_carrier", node, launch=hub, recover=hub, hub=hub))
    # If the input forbids every drone but demands drone-only delivery, retain
    # a penalized truck alternative so impossibility is visible in the report.
    if not options:
        options.append(Insertion("new_truck", node, hub=hub))
    return sorted(((_candidate_cost(state, a), a) for a in options), key=lambda item: item[0])


def destroy(state, index, rng, ratio):
    nodes = sorted(state.served_nodes())
    if not nodes:
        return []
    count = min(len(nodes), max(1, round(len(nodes)*ratio)))
    if index in {0, 1}:
        selected = rng.sample(nodes, count)
    elif index == 2:
        baseline = state.objective()
        scores = []
        for node in nodes:
            trial = state.clone()
            removed = trial.remove_customers([node])
            # Remove the obligatory missing-order penalty to measure savings.
            score = baseline-trial.objective() + sum(len(state.data.node_orders[n]) for n in removed)*state.penalty_missing
            scores.append((score, node))
        selected = [n for _, n in sorted(scores, reverse=True)[:count]]
    elif index == 3:
        seed = rng.choice(nodes)
        data = state.data
        def related(n):
            return (data.distance("truck", seed, n),
                    abs(sum(data.weights(seed))-sum(data.weights(n))), n)
        selected = sorted(nodes, key=related)[:count]
    else:
        raise ValueError("Unknown destroy operator")
    removed = state.remove_customers(selected, cascade=index == 1)
    state.prune_empty_trucks()
    return removed


def repair(state, removed, index, rng):
    remaining = sorted(set(removed)-state.served_nodes())
    if index not in range(len(REPAIR_NAMES)):
        raise ValueError("Unknown repair operator")
    if index == 1:
        remaining.sort(key=lambda n: (not state.data.drone_only(n), n))
    while remaining:
        if index == 3:
            # Regret-2 uses alternatives from the complete truck/drone pool.
            alternatives = [(node, insertion_options(state, node)) for node in remaining]
            node, options = max(alternatives, key=lambda item:
                                ((item[1][1][0]-item[1][0][0]) if len(item[1]) > 1 else 0, -item[0]))
        else:
            node = remaining[0]
            trucks = [r for r in state.routes if r["type"] == "truck"]
            local = rng.choice(trucks)["id"] if index == 2 and trucks else None
            options = insertion_options(state, node, local_truck=local)
        best_cost, action = options[0]
        if index == 1:
            drone_options = [(c, a) for c, a in options if a.kind in {"drone", "drone_existing", "new_carrier"}]
            if drone_options:
                cost, candidate = drone_options[0]
                # Prefer drones only when their added penalty is no worse than
                # the best alternative; do not blindly create invalid flights.
                trial_best, trial_drone = state.clone(), state.clone()
                apply_insertion(trial_best, action)
                apply_insertion(trial_drone, candidate)
                if trial_drone.evaluate().penalty <= trial_best.evaluate().penalty + 1e-9:
                    action = candidate
        apply_insertion(state, action)
        remaining.remove(node)
    state.prune_empty_trucks()


def build_initial_solution(data):
    """Fixed container transport followed by cheapest complete customer insertion."""
    from .state import PDPTWState
    import random
    state = PDPTWState(data)
    for cid, container in data.containers.items():
        tractor = state.new_vehicle("tractor", container=cid)
        tractor["path"] = [data.depot_id, data.trailer_depot_id, container["origin"],
                           container["assigned_hub"], data.trailer_depot_id, data.depot_id]
    # Tight windows and drone-only customers first, deterministic tie breaks.
    nodes = sorted(data.customers, key=lambda n: (not data.drone_only(n),
                   min(o.latest for o in data.node_orders[n]), n))
    for node in nodes:
        repair(state, [node], 0, random.Random(0))
    state.evaluate()
    return state
