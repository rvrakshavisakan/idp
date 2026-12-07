"""Reproducible example topologies and contact workloads."""
from __future__ import annotations

from config import DAARSConfig
from mobility.models import MixedMobility, MobilityModel, RandomWalk, RegularMobility, Stationary
from simulation.network_simulator import NetworkSimulator


def make_chain(*, node_count: int = 6, spacing_m: float = 15.0, seed: int = 7,
               config: DAARSConfig | None = None, strategy: str = "daars00",
               mobility: MobilityModel | None = None) -> tuple[NetworkSimulator, list[str]]:
    if node_count < 2:
        raise ValueError("a chain requires at least two nodes")
    from forwarding.engine import ForwardingEngine
    from simulation.baselines import StrategySelector
    engine = ForwardingEngine(StrategySelector(strategy))
    sim = NetworkSimulator(config=config, seed=seed, start_time=1_800_000_000.0, forwarding=engine, mobility=mobility)
    labels: list[str] = []
    for index in range(node_count):
        # Readable, fixed UUIDs make simulation logs easy to follow.
        device_id = f"00000000-0000-4000-8000-{index + 1:012d}"
        sim.add_node(device_id, (index * spacing_m, 0.0))
        labels.append(device_id)
    return sim, labels


def make_scenario(name: str, *, node_count: int = 7, seed: int = 7,
                  config: DAARSConfig | None = None, strategy: str = "daars00") -> tuple[NetworkSimulator, list[str]]:
    """Create reproducible static, regular, random, mixed, sparse, dense, or intermittent layouts."""
    if name in {"stationary", "static"}:
        return make_chain(node_count=node_count, spacing_m=16.0, seed=seed, config=config, strategy=strategy, mobility=Stationary())
    if name == "regular":
        return make_chain(node_count=node_count, spacing_m=16.0, seed=seed, config=config, strategy=strategy,
                          mobility=RegularMobility(width=120.0, speed_mps=1.0))
    if name == "random":
        return make_chain(node_count=node_count, spacing_m=12.0, seed=seed, config=config, strategy=strategy,
                          mobility=RandomWalk(width=100.0, height=36.0, speed_mps=1.2))
    if name == "mixed":
        return make_chain(node_count=node_count, spacing_m=14.0, seed=seed, config=config, strategy=strategy,
                          mobility=MixedMobility(stationary_fraction=0.4))
    if name == "sparse":
        return make_chain(node_count=node_count, spacing_m=35.0, seed=seed, config=config, strategy=strategy, mobility=Stationary())
    if name == "dense":
        from forwarding.engine import ForwardingEngine
        from simulation.baselines import StrategySelector
        engine = ForwardingEngine(StrategySelector(strategy))
        sim = NetworkSimulator(config=config, seed=seed, start_time=1_800_000_000.0,
                               forwarding=engine, mobility=Stationary())
        ids = []
        for index in range(node_count):
            device_id = f"00000000-0000-4000-8000-{index + 1:012d}"
            sim.add_node(device_id, ((index % 4) * 5.0, (index // 4) * 5.0))
            ids.append(device_id)
        return sim, ids
    if name == "intermittent":
        return make_chain(node_count=node_count, spacing_m=21.0, seed=seed, config=config, strategy=strategy,
                          mobility=RegularMobility(width=140.0, speed_mps=2.0))
    raise ValueError(f"unknown simulation scenario: {name}")
