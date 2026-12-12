"""Isolated, non-production comparison of the received and reproduced solvers."""
from pathlib import Path
import argparse
import contextlib
import io
import json
import random
import sys
import time
from collections import Counter

HERE = Path(__file__).resolve().parent
REPRO = HERE.parent.parent
PEER = REPRO / 'RL_ALNS_整理版' / 'RL_ALNS_整理版'


def save(name, payload):
    HERE.mkdir(parents=True, exist_ok=True)
    (HERE / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(json.dumps({k:v for k,v in payload.items() if k not in {'routes','orders','nodes','profile','breakdown','vans','sorties','stdout'}}, ensure_ascii=False, default=str), flush=True)


def prepare():
    sys.path.insert(0, str(REPRO))
    from config import build_config
    from dataset_loader import generate_toy_data
    for n, containers in ((10, 1), (20, 2)):
        cfg = build_config(num_customers=n, num_orders=n, num_containers=containers, iterations=20, seed=42)
        data = generate_toy_data(cfg)
        def vehicle(speed, capacity, fixed, distance, **kw):
            return dict(speed=speed / 60, load_capacity=capacity, **{'fixed fee': fixed},
                        unit_transportation_cost=distance, maximum_driving_distance=1e6, **kw)
        raw = dict(description='Reproduction toy geometry/orders/costs; structural constraints are NOT equivalent',
                   units=dict(distance='km', speed='km/min', max_distance='km'),
                   coordinate_system='cartesian', depot_id=[data.tractor_depot_node],
                   trailer_depot_id=[data.trailer_depot_node], ports_id=[data.port_node],
                   hub_id=data.transshipment_nodes, customers_id=data.customers,
                   nodes={str(k): v for k, v in data.coordinates.items()},
                   max_drones_per_truck=cfg.fleet.max_drones_carried_per_van,
                   parameters=dict(Tractor=vehicle(cfg.fleet.tractor_speed_kmph, 1e6, cfg.cost.tractor_fixed_cost, cfg.cost.tractor_cost_per_km),
                                   Trailer={'fixed fee': cfg.cost.trailer_fixed_cost, 'load_capacity': 1e6},
                                   Truck=vehicle(cfg.fleet.van_speed_kmph, cfg.fleet.van_capacity_kg, cfg.cost.van_fixed_cost, cfg.cost.van_cost_per_km),
                                   Drone=vehicle(cfg.fleet.drone_speed_kmph, cfg.fleet.drone_capacity_kg, cfg.cost.drone_fixed_cost, cfg.cost.drone_cost_per_km,
                                                 battery_capacity=cfg.fleet.drone_battery_capacity_kwh)),
                   orders=dict(delivery={}, pickup={}), containers={})
        raw['parameters']['Drone']['maximum_driving_distance'] = cfg.fleet.drone_endurance_km
        for order in data.orders:
            node = order['customer_id']
            oid = str(order['order_id'])
            common = dict(time_window=data.time_windows[node], service_time=data.service_times[node], floor=int(data.is_high_floor[node]))
            raw['orders']['delivery'][oid] = dict(destination=node, origin=data.port_node, weight=data.demands[node], **common)
            raw['orders']['pickup']['P'+oid] = dict(origin=node, destination=data.transshipment_nodes[0], weight=data.pickup_demands[node], **common)
        for cid, c in data.container_assignment.items():
            raw['containers'][str(cid)] = dict(origin=c['origin'], orders=list(map(str, c['orders'])),
                                              weight=sum(data.demands[x] for x in c['customers']), service_time=0)
        save(f'bridge_n{n}_seed42.json', raw)
        # At fixed speed, the reproduction's kW * flight-hours expression
        # becomes these exact affine coefficients per km (including self weight).
        raw['parameters']['Drone']['energy_load_coefficient'] = cfg.fleet.drone_payload_energy_coeff / cfg.fleet.drone_speed_kmph
        raw['parameters']['Drone']['energy_base_coefficient'] = (cfg.fleet.drone_payload_energy_coeff * cfg.fleet.drone_self_weight_kg + cfg.fleet.drone_base_energy_coeff) / cfg.fleet.drone_speed_kmph
        raw['description'] += '; affine flight energy coefficients mapped to reproduction'
        save(f'bridge_n{n}_seed42_energyaligned.json', raw)


def peer(args):
    sys.path.insert(0, str(PEER))
    from rl_alns.problem import PDPTWInstance
    from rl_alns.state import PDPTWState
    from rl_alns import operators as ops
    from rl_alns.search import solve, SearchConfig
    counts, seconds, kinds, sizes = Counter(), Counter(), Counter(), []
    originals = {name: getattr(ops, name) for name in ('_candidate_cost', 'insertion_options')}
    evaluate = PDPTWState.evaluate
    def measured_evaluate(state):
        t = time.perf_counter()
        try:
            return evaluate(state)
        finally:
            counts['evaluate'] += 1
            seconds['evaluate_inclusive'] += time.perf_counter()-t
    def measured_cost(state, action):
        counts['candidate'] += 1
        kinds[action.kind] += 1
        return originals['_candidate_cost'](state, action)
    def measured_options(*a, **kw):
        result = originals['insertion_options'](*a, **kw)
        sizes.append(len(result))
        return result
    if not args.no_profile:
        PDPTWState.evaluate = measured_evaluate
        ops._candidate_cost, ops.insertion_options = measured_cost, measured_options
    path = Path(args.instance)
    data = PDPTWInstance(path, distance_unit=args.distance_unit, speed_unit=args.speed_unit, range_unit=args.range_unit)
    start = time.perf_counter()
    result = solve(data, args.algorithm, SearchConfig(max_iter=args.iterations, seed=args.seed, max_no_improve=0))
    elapsed = time.perf_counter()-start
    e = result.best.evaluate()
    evals = [result.best.evaluate().to_dict() for _ in range(3)]
    save(args.name+'.json', dict(mode='peer_reorganized', algorithm=args.algorithm, instance=str(path),
         data=data.summary(), seed=args.seed, instrumented=not args.no_profile, iterations=result.iterations, elapsed_seconds=elapsed,
         objective=e.objective, transport_cost=e.transport_cost, waiting_cost=e.waiting_cost,
         penalty=e.penalty, feasible=e.feasible, violations=e.violations,
         counts=counts, seconds=seconds, candidate_kinds=kinds,
         option_groups=len(sizes), options_max=max(sizes, default=0), options_mean=sum(sizes)/max(1,len(sizes)),
         regret_calls=sum(h['action'].endswith('+regret2') for h in result.history),
         repeated_evaluation_equal=all(x == evals[0] for x in evals),
         routes=result.best.routes, operator_counts=result.operator_counts))


def original(args):
    sys.path.insert(0, str(PEER / 'archive' / 'original_code'))
    from problem_def import PDPTWInstance
    from pdptw_state import PDPTWState
    from alns import run_alns
    data = PDPTWInstance(args.instance)
    counts = Counter()
    objective = PDPTWState.objective
    def measured(state):
        counts['objective'] += 1
        return objective(state)
    PDPTWState.objective = measured
    captured = io.StringIO()
    t = time.perf_counter()
    with contextlib.redirect_stdout(captured):
        state, cost = run_alns(data, max_iter=args.iterations, seed=args.seed, max_no_improve=1000000,
                              use_saved_weights=False, weight_file=str(HERE/(args.name+'_weights.json')))
    elapsed = time.perf_counter()-t
    reeval = [state.objective() for _ in range(3)]
    feasible, penalty, detail = state.check_feasibility_full()
    # Independent order/floor audit using actual route visits, not the old checker.
    visits = Counter(n for r in state.routes if r['type'] in ('truck','drone') for n in r['path'][1:-1])
    customers = {int(o['destination']) for o in data.orders['delivery'].values()} | {int(o['origin']) for o in data.orders['pickup'].values()}
    missing = [n for n in customers if visits[n] == 0]
    duplicate = {n:v for n,v in visits.items() if v > 1 and n in customers}
    floor_bad = []
    malformed = []
    for r in state.routes:
        if r['type'] == 'drone' and (len(r['path']) < 3 or r['path'][0] != r.get('launch_node') or r['path'][-1] != r.get('recover_node')):
            malformed.append(dict(drone_id=r['id'], path=r['path'], launch=r.get('launch_node'), recovery=r.get('recover_node')))
        if r['type'] == 'truck':
            for n in r['path'][1:-1]:
                if any(int(o.get('floor',0)) == 1 and int(o.get('destination', o.get('origin',-1))) == n
                       for category in data.orders.values() for o in category.values()):
                    floor_bad.append(n)
    save(args.name+'.json',dict(mode='peer_original', instance=args.instance, seed=args.seed,
         iterations_requested=args.iterations, elapsed_seconds=elapsed, reported_best=cost,
         reevaluated_objectives=reeval, feasible_old_checker=feasible, penalty_old_checker=penalty,
         violations_old_checker=detail, independent_missing=missing, independent_duplicates=duplicate,
         independent_floor_bad=floor_bad, independent_malformed_sorties=malformed,
         counts=counts, stdout=captured.getvalue(), routes=state.routes))


def invariants(args):
    sys.path.insert(0, str(PEER))
    sys.path.insert(0, str(PEER / 'archive' / 'original_code'))
    from problem_def import PDPTWInstance as OldInstance
    from pdptw_state import PDPTWState as OldState
    from rl_alns.problem import PDPTWInstance as NewInstance
    from rl_alns.state import PDPTWState as NewState
    import copy
    raw = json.loads((PEER / 'data' / 'demo.json').read_text(encoding='utf-8'))
    raw['orders'] = {'delivery': {'A': dict(destination=4, origin=2, weight=1,
                        service_time=0, time_window=[0,100000], floor=1)}, 'pickup': {}}
    raw['containers'] = {}
    raw['customers_id'] = [4]
    path = HERE / 'invariant_single_order.json'
    path.write_text(json.dumps(raw,ensure_ascii=False,indent=2),encoding='utf-8')
    results = {}
    for tag, instance_cls, state_cls in [('original',OldInstance,OldState),('reorganized',NewInstance,NewState)]:
        data = instance_cls(str(path))
        state = state_cls(data)
        state.new_vehicle('truck')['path'] = [3,4,3]
        if tag == 'original':
            state.objective()
            floor_check = state.check_feasibility_full()
        else:
            floor_check = state.evaluate().to_dict()
        state.new_vehicle('truck')['path'] = [3,4,3]
        if tag == 'original':
            state.objective()
            duplicate_check = state.check_feasibility_full()
        else:
            duplicate_check = state.evaluate().to_dict()
        results[tag] = dict(floor_only_by_truck=floor_check, duplicate_service=duplicate_check)
    save('invariant_checks.json',results)


def repro(args):
    sys.path.insert(0, str(REPRO))
    from config import build_config
    from dataset_loader import generate_toy_data
    from alns_solver import run_c_alns
    from objective import objective
    from feasibility import check_solution_feasible
    cfg = build_config(num_customers=args.customers, num_orders=args.customers,
                       num_containers=1 if args.customers == 10 else 2, seed=args.seed,
                       iterations=args.iterations, early_stop_enabled=False)
    data = generate_toy_data(cfg)
    start = time.perf_counter()
    result = run_c_alns(data, cfg)
    elapsed = time.perf_counter()-start
    value, breakdown = objective(result.best_state, data, cfg)
    feasible, violations = check_solution_feasible(result.best_state, data, cfg)
    save(args.name+'.json', dict(mode='reproduction', seed=args.seed, customers=args.customers,
         iterations=result.actual_iterations, elapsed_seconds=elapsed, objective=value,
         breakdown=breakdown, feasible=feasible, violations=violations, profile=result.profile,
         phase_timings=result.phase_timings,
         vans=result.best_state.van_routes, sorties=result.best_state.drone_sorties))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['prepare','peer','original','repro','invariants'])
    parser.add_argument('--instance')
    parser.add_argument('--algorithm', default='alns')
    parser.add_argument('--iterations', type=int, default=100)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--customers', type=int, default=20)
    parser.add_argument('--name', default='run')
    parser.add_argument('--no-profile', action='store_true')
    parser.add_argument('--distance-unit', default='auto')
    parser.add_argument('--speed-unit', default='auto')
    parser.add_argument('--range-unit', default='auto')
    args = parser.parse_args()
    globals()[args.mode](args) if args.mode != 'prepare' else prepare()
