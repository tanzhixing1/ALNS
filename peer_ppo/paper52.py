"""Section 5.2 PPO adapter. The routing operations and acceptance loop follow peer search.py."""
from run import PPO, np
from rl_alns.search import (SearchConfig, SearchResult, build_initial_solution, destroy, repair,
                            roulette, ACTION_NAMES, DESTROY_NAMES, REPAIR_NAMES)
import math, random, time
WINDOW=8
ALPHA=.2
DIM=4+1+4+16+WINDOW*16

class PaperPPO(PPO):
    def __init__(self, seed=42):
        super().__init__(seed)
        for key in ('actorW','criticW'):
            self.params[key]=self.rng.normal(0,.08,(DIM,32))
            self.m[key]=np.zeros_like(self.params[key])
            self.v[key]=np.zeros_like(self.params[key])
    def features(self,state):
        return np.asarray(state,dtype=float)

def feedback(current,candidate,best,accepted):
    improved=candidate<best-1e-9
    u=int(accepted)+2*int(improved)
    delta=(current-candidate)/max(abs(current),1e-12)
    sigma=5 if improved else 3 if candidate<current-1e-9 else int(accepted)
    return u,delta,sigma,ALPHA*sigma+delta

def observation(state,u,delta,recent):
    data=state.data
    tw=[]; loads=[]
    for r in state.routes:
        path=r['path']; kind=r['type']
        cap=data.vehicles[kind].capacity
        if kind=='tractor':
            loads.append(cap-r['load'])
            continue
        attached=[a for a in state.routes if kind=='truck' and a['type']=='drone' and a['carrier']==r['id'] and state.anchors(a,r)]
        load=sum(data.weights(n)[0] for n in path[1:-1])+sum(data.weights(n)[0] for a in attached for n in a['path'][1:-1])
        for i,node in enumerate(path):
            arrival=r['arrival_times'][i] if i<len(r['arrival_times']) else None
            for a in attached:
                if state.anchors(a,r)[1]==i:
                    load+=sum(data.weights(n)[1] for n in a['path'][1:-1])
                    if arrival is not None: arrival=max(arrival,a.get('recover_time') or 0.)
            loads.append(cap-load)
            if 0<i<len(path)-1 and arrival is not None:
                slacks=[]
                for order in data.node_orders.get(node,[]):
                    start=max(arrival,order.earliest)
                    slacks.append(order.latest-start)
                    arrival=start+order.service
                if slacks:tw.append(min(slacks))
                delivery,pickup=data.weights(node);load+=pickup-delivery
            for a in attached:
                if state.anchors(a,r)[0]==i:
                    load-=sum(data.weights(n)[0] for n in a['path'][1:-1])
            loads.append(cap-load)
    # Unbounded capacity is not a finite resource constraint.
    loads=[v for v in loads if math.isfinite(v)]
    # Signed log transform preserves sign/order while keeping minutes and kg well scaled.
    scale=lambda x:np.sign(x)*np.log1p(abs(x))
    freq=np.zeros(8);score=np.zeros(8);hist=np.zeros((WINDOW,16))
    for i,(action,sigma) in enumerate(recent[-WINDOW:]):
        ids=[action//4,4+action%4]
        freq[ids]+=1;score[ids]+=sigma
        hist[WINDOW-min(WINDOW,len(recent))+i,action]=1
    return np.r_[np.eye(4)[u],scale(delta),[scale(v) for v in (min(tw or [0]),np.mean(tw or [0]),min(loads or [0]),np.mean(loads or [0]))],freq/max(1,len(recent)),score/np.maximum(freq,1)/5,hist.ravel()]

def solve_paper(data, algorithm="rl-alns", config=None, agent=None, training=True):
    """Return the lowest-cost feasible solution if one was visited, else penalized best.

    Learning updates use the accepted next state, including rejected actions.
    Terminal transitions never bootstrap. Frozen inference never changes a policy.
    """
    if algorithm not in {"lns", "alns", "rl-alns"}:
        raise ValueError(f"Unknown algorithm {algorithm}")
    config = config or SearchConfig()
    assert agent is not None
    recent = []
    u, rel = 0, 0.0
    rng, start = random.Random(config.seed), time.perf_counter()
    cur = build_initial_solution(data)
    current = cur.evaluate()
    initial = current.objective
    best, best_cost = cur.clone(), initial
    feasible_best, feasible_cost = (cur.clone(), initial) if current.feasible else (None, math.inf)
    weights = [[1.0]*len(DESTROY_NAMES), [1.0]*len(REPAIR_NAMES)]
    scores, counts = [[0.0]*4, [0.0]*4], [[0]*4, [0]*4]
    history, action_counts = [], {name: 0 for name in ACTION_NAMES}
    no_improve, temp, stop = 0, config.init_temp, "max_iter"
    for it in range(config.max_iter):
        if config.time_limit and time.perf_counter()-start >= config.time_limit:
            stop = "time_limit"
            break
        old_cost, old_best = current.objective, best_cost
        state_key = observation(cur, u, rel, recent)
        if algorithm == "lns":
            action = 2*4  # worst destroy + greedy repair
        elif algorithm == "alns":
            action = roulette(weights[0], rng)*4 + roulette(weights[1], rng)
        else:
            action = agent.choose(state_key, rng, training=training)
        didx, ridx = divmod(action, 4)
        candidate = cur.clone()
        removed = destroy(candidate, didx, rng, config.remove_ratio)
        repair(candidate, removed, ridx, rng)
        evaluated = candidate.evaluate()
        if not math.isfinite(evaluated.objective):
            raise ValueError("Nonfinite objective; check input and vehicle parameters")
        delta = evaluated.objective-old_cost
        accepted = delta < -1e-9 if algorithm == "lns" else (delta <= 0 or (temp > 1e-12 and rng.random() < math.exp(-delta/temp)))
        if accepted:
            cur, current = candidate, evaluated
        improved = evaluated.objective < best_cost-1e-9
        if improved:
            best, best_cost, no_improve = candidate.clone(), evaluated.objective, 0
        else:
            no_improve += 1
        if evaluated.feasible and evaluated.objective < feasible_cost:
            feasible_best, feasible_cost = candidate.clone(), evaluated.objective
        stop_patience = bool(config.max_no_improve and no_improve >= config.max_no_improve)
        stop_time = bool(config.time_limit and time.perf_counter()-start >= config.time_limit)
        terminal = it+1 >= config.max_iter or stop_patience or stop_time
        u, rel, sigma, reward = feedback(old_cost, evaluated.objective, old_best, accepted)
        recent = (recent + [(action, sigma)])[-WINDOW:]
        next_key = observation(cur, u, rel, recent)
        if algorithm == "rl-alns" and training:
            agent.update(state_key, action, reward, next_key, terminal)
        if algorithm == "alns":
            score = 6.0 if improved else 3.0 if accepted and delta < -1e-9 else 1.0 if accepted else 0.0
            for k, idx in enumerate((didx, ridx)):
                scores[k][idx] += score
                counts[k][idx] += 1
            if (it+1) % config.segment_length == 0:
                for k in range(2):
                    for idx in range(4):
                        if counts[k][idx]:
                            weights[k][idx] = max(1e-6, (1-config.reaction_factor)*weights[k][idx]
                                                 + config.reaction_factor*scores[k][idx]/counts[k][idx])
                        scores[k][idx], counts[k][idx] = 0.0, 0
        temp *= config.cooling
        action_counts[ACTION_NAMES[action]] += 1
        history.append({"iteration": it+1, "action": ACTION_NAMES[action], "state": state_key.tolist(),
                        "removed": len(removed), "candidate_objective": evaluated.objective,
                        "current_objective": current.objective, "best_objective": best_cost,
                        "best_feasible_objective": feasible_cost if feasible_best is not None else None,
                        "candidate_feasible": evaluated.feasible, "accepted": accepted,
                        "reward": reward if algorithm == "rl-alns" else None,
                        "epsilon": agent.epsilon if algorithm == "rl-alns" and training else None,
                        "temperature": temp, "no_improve": no_improve})
        if stop_patience or stop_time:
            stop = "max_no_improve" if stop_patience else "time_limit"
            break
    if algorithm == "rl-alns" and training:
        agent.episodes += 1
    chosen = feasible_best if feasible_best is not None else best
    chosen.evaluate()
    return SearchResult(chosen, algorithm, initial, time.perf_counter()-start, len(history), stop,
                        history, action_counts,
                        {"destroy": weights[0], "repair": weights[1]} if algorithm == "alns" else {})
