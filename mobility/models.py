"""Simulation-only position models; positions are never exposed to routing nodes."""
from __future__ import annotations

import math
import random
from typing import Protocol


class MobilityModel(Protocol):
    name: str
    def move(self, device_id: str, position: tuple[float, float], dt: float, rng: random.Random) -> tuple[float, float]: ...


class Stationary:
    name = "stationary"
    def move(self, device_id, position, dt, rng):
        return position


class RandomWalk:
    name = "random"
    def __init__(self, width: float = 100.0, height: float = 100.0, speed_mps: float = 2.0):
        self.width, self.height, self.speed_mps = width, height, speed_mps
        self._heading: dict[str, float] = {}

    def move(self, device_id, position, dt, rng):
        heading = self._heading.get(device_id, rng.uniform(0, 2 * math.pi)) + rng.uniform(-math.pi / 2, math.pi / 2)
        x = (position[0] + math.cos(heading) * self.speed_mps * dt) % self.width
        y = (position[1] + math.sin(heading) * self.speed_mps * dt) % self.height
        self._heading[device_id] = heading
        return x, y


class RegularMobility:
    name = "regular"
    def __init__(self, width: float = 100.0, speed_mps: float = 2.0):
        self.width, self.speed_mps = width, speed_mps
        self._direction: dict[str, int] = {}

    def move(self, device_id, position, dt, rng):
        default_direction = 1 if sum(ord(character) for character in device_id) % 2 == 0 else -1
        direction = self._direction.get(device_id, default_direction)
        x = position[0] + direction * self.speed_mps * dt
        if x < 0 or x > self.width:
            direction *= -1
            x = max(0.0, min(self.width, position[0] + direction * self.speed_mps * dt))
        self._direction[device_id] = direction
        return x, position[1]


class MixedMobility:
    name = "mixed"
    def __init__(self, stationary_fraction: float = 0.4):
        self.stationary_fraction = stationary_fraction
        self.models: dict[str, MobilityModel] = {}

    def move(self, device_id, position, dt, rng):
        if device_id not in self.models:
            self.models[device_id] = Stationary() if rng.random() < self.stationary_fraction else RandomWalk()
        return self.models[device_id].move(device_id, position, dt, rng)
