"""Command-line solving, policy training, comparisons and batch experiments."""

import argparse
import glob
import json
import random
from pathlib import Path

from .io import export_result, write_csv, write_json
from .problem import PDPTWInstance
from .rl import QLearningAgent, RLConfig
from .search import SearchConfig, solve

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "data" / "demo.json"
if not DEMO.exists():
    DEMO = Path(__file__).resolve().parent / "examples" / "demo.json"


def _common(parser):
    parser.add_argument("--iterations", type=int, default=500, help="Search iterations per run")
    parser.add_argument("--patience", type=int, default=100, help="Stop after unimproved iterations; 0 disables")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--remove-ratio", type=float, default=0.2)
    parser.add_argument("--temperature", type=float, default=1000)
    parser.add_argument("--cooling", type=float, default=0.995)
    parser.add_argument("--time-limit", type=float, default=0, help="Soft seconds limit including initial solution; 0 disables")
    parser.add_argument("--segment-length", type=int, default=50)
    parser.add_argument("--reaction-factor", type=float, default=0.2)
    parser.add_argument("--distance-unit", choices=("auto", "legacy", "km", "m"), default="auto")
    parser.add_argument("--speed-unit", choices=("auto", "legacy", "km/h", "km/min"), default="auto")
    parser.add_argument("--range-unit", choices=("auto", "legacy", "km", "m"), default="auto")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs")


def parser():
    app = argparse.ArgumentParser(description="整理版：两阶段卡车/无人机 LNS、ALNS、RL-ALNS")
    commands = app.add_subparsers(dest="command", required=True)
    run = commands.add_parser("solve", help="Solve one instance")
    _common(run)
    run.add_argument("--instance", type=Path, default=DEMO)
    run.add_argument("--algorithm", choices=("lns", "alns", "rl-alns"), default="rl-alns")
    run.add_argument("--model", type=Path, help="Load policy, frozen unless --learn is specified")
    run.add_argument("--learn", action="store_true", help="Continue learning from a loaded policy")
    run.add_argument("--model-out", type=Path, help="Save the resulting RL policy")
    train = commands.add_parser("train", help="Train on instances and save a Q-table")
    _common(train)
    train.add_argument("--instances", nargs="+", default=[str(DEMO)], help="Files, folders or glob patterns")
    train.add_argument("--episodes", type=int, default=10, help="Total search episodes, cycling over shuffled instances")
    train.add_argument("--model", type=Path, default=ROOT / "models" / "q_policy.json")
    train.add_argument("--resume", action="store_true", help="Require and resume --model checkpoint")
    train.add_argument("--alpha", type=float, default=0.2)
    train.add_argument("--gamma", type=float, default=0.9)
    train.add_argument("--epsilon", type=float, default=0.3)
    train.add_argument("--epsilon-min", type=float, default=0.05)
    train.add_argument("--epsilon-decay", type=float, default=0.995)
    compare = commands.add_parser("compare", help="Same instance and seeds for three algorithms")
    _common(compare)
    compare.add_argument("--instance", type=Path, default=DEMO)
    compare.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    compare.add_argument("--model", type=Path, help="Frozen pretrained RL policy; absent means online RL")
    batch = commands.add_parser("batch", help="Batch solve, recording per-instance failures")
    _common(batch)
    batch.add_argument("--instances", nargs="+", required=True)
    batch.add_argument("--algorithm", choices=("lns", "alns", "rl-alns"), default="rl-alns")
    batch.add_argument("--model", type=Path, help="Frozen policy; absent means independent online RL per instance")
    batch.add_argument("--limit", type=int, default=0, help="Maximum number of instances, 0=all")
    check = commands.add_parser("inspect", help="Validate schema and display units without solving")
    check.add_argument("--instances", nargs="+", required=True)
    _common(check)
    return app


def _config(args, seed=None):
    return SearchConfig(max_iter=args.iterations, remove_ratio=args.remove_ratio, init_temp=args.temperature,
                        cooling=args.cooling, seed=args.seed if seed is None else seed,
                        max_no_improve=args.patience, time_limit=args.time_limit,
                        segment_length=args.segment_length, reaction_factor=args.reaction_factor)


def _load(path, args):
    return PDPTWInstance(path, distance_unit=args.distance_unit, speed_unit=args.speed_unit, range_unit=args.range_unit)


def _paths(items):
    paths = set()
    for item in items:
        path = Path(item)
        if path.is_dir():
            paths.update(p.resolve() for p in path.rglob("*.json"))
        elif path.is_file():
            paths.add(path.resolve())
        else:
            paths.update(Path(p).resolve() for p in glob.glob(item, recursive=True) if Path(p).is_file())
    if not paths:
        raise ValueError("No instances found")
    return sorted(paths)


def _name(path):
    import hashlib
    # Parent + path digest avoids collisions among original duplicated names.
    digest = hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest()[:8]
    return f"{Path(path).stem}_{digest}"


def _print(summary):
    print(f"{summary['algorithm']}: objective={summary['objective']:.4f}, feasible={summary['feasible']}, "
          f"penalty={summary['penalty']:.4f}, iterations={summary['iterations']}, "
          f"seconds={summary['elapsed_seconds']:.2f}", flush=True)


def _row(path, seed, summary, mode):
    return {"instance": str(path), "seed": seed, "rl_mode": mode,
            **{key: summary[key] for key in ("algorithm", "objective", "transport_cost", "waiting_cost", "penalty", "feasible", "iterations", "elapsed_seconds", "stop_reason")}}


def main(argv=None):
    app = parser()
    args = app.parse_args(argv)
    try:
        config = _config(args)
        args.output.mkdir(parents=True, exist_ok=True)
        if args.command == "solve":
            if args.algorithm != "rl-alns" and (args.model or args.learn or args.model_out):
                raise ValueError("RL model options require --algorithm rl-alns")
            data = _load(args.instance, args)
            agent = QLearningAgent.load(args.model) if args.model else QLearningAgent()
            learning = not args.model or args.learn
            mode = "online_learning" if learning else "frozen_policy"
            if args.algorithm != "rl-alns":
                mode = "not_applicable"
            result = solve(data, args.algorithm, config, agent, learning)
            summary = export_result(result, args.output / f"{_name(args.instance)}_{args.algorithm}_seed{args.seed}", config, mode)
            if args.algorithm == "rl-alns":
                out = args.model_out or (args.output / "online_q_policy.json" if learning else None)
                if out is not None:
                    agent.save(out)
            _print(summary)
            for warning in data.summary()["warnings"]:
                print(f"[units] {warning}")
            print(f"Results: {args.output.resolve()}")
        elif args.command == "train":
            if args.episodes < 1:
                raise ValueError("episodes must be positive")
            paths = _paths(args.instances)
            rng = random.Random(args.seed)
            rng.shuffle(paths)
            agent = QLearningAgent.load(args.model) if args.resume else QLearningAgent(RLConfig(args.alpha, args.gamma, args.epsilon, args.epsilon_min, args.epsilon_decay))
            rows = []
            start_episode = agent.episodes
            for episode in range(args.episodes):
                path = paths[(start_episode+episode) % len(paths)]
                config = _config(args, args.seed+start_episode+episode)
                result = solve(_load(path, args), "rl-alns", config, agent, True)
                summary = export_result(result, args.output / "training" / f"episode{start_episode+episode+1:04d}_{_name(path)}", config, "training")
                rows.append({"episode": start_episode+episode+1, **_row(path, config.seed, summary, "training"),
                             "epsilon": agent.epsilon, "q_states": len(agent.q), "updates": agent.updates})
                agent.save(args.model)
                write_csv(args.output / "training_summary.csv", rows)
                _print(summary)
            write_json(args.output / "training_manifest.json", {"instances": list(map(str, paths)), "episodes": args.episodes,
                       "search_config": vars(config), "rl_config": vars(agent.config), "model": str(args.model.resolve()),
                       "unit_overrides": {"distance": args.distance_unit, "speed": args.speed_unit, "range": args.range_unit},
                       "training_only": True, "note": "Training results are not held-out evaluation results."})
            print(f"Policy: {args.model.resolve()} ({agent.updates} updates, {len(agent.q)} states)")
        elif args.command in {"compare", "batch"}:
            model = QLearningAgent.load(args.model) if args.model else None
            paths = [args.instance.resolve()] if args.command == "compare" else _paths(args.instances)
            if args.command == "batch":
                if args.limit < 0:
                    raise ValueError("limit cannot be negative")
                paths = paths[:args.limit or None]
            rows, failures = [], []
            algorithms = ["lns", "alns", "rl-alns"] if args.command == "compare" else [args.algorithm]
            seeds = args.seeds if args.command == "compare" else [args.seed]
            for path in paths:
                for seed in seeds:
                    for algorithm in algorithms:
                        try:
                            # Reload the instance and reset untrained RL for every run.
                            config = _config(args, seed)
                            mode = "not_applicable" if algorithm != "rl-alns" else "frozen_policy" if model else "online_learning"
                            result = solve(_load(path, args), algorithm, config, model or QLearningAgent(), model is None)
                            summary = export_result(result, args.output / f"{_name(path)}_{algorithm}_seed{seed}", config, mode)
                            rows.append(_row(path, seed, summary, mode))
                            _print(summary)
                        except (ValueError, OSError, KeyError, TypeError) as exc:
                            if args.command == "compare":
                                raise
                            failures.append({"instance": str(path), "algorithm": algorithm, "error": str(exc)})
                write_csv(args.output / f"{args.command}_summary.csv", rows)
                write_json(args.output / f"{args.command}_failures.json", failures)
            print(f"Completed {len(rows)} runs; failures={len(failures)}; results={args.output.resolve()}")
            if failures:
                return 1
        elif args.command == "inspect":
            rows = []
            for path in _paths(args.instances):
                try:
                    data = _load(path, args)
                    rows.append({"instance": str(path), "valid": True, **data.summary()})
                except (ValueError, OSError, KeyError, TypeError) as exc:
                    rows.append({"instance": str(path), "valid": False, "error": str(exc)})
            write_json(args.output / "inspection.json", rows)
            print(f"Validated {sum(r['valid'] for r in rows)}/{len(rows)} instances; report={args.output / 'inspection.json'}")
            return int(any(not r["valid"] for r in rows))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        app.exit(2, f"Error: {exc}\n")
    return 0
