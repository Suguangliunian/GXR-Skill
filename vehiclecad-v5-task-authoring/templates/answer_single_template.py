"""Structural example for V5_T1/T2/T4; not a validated engineering answer.

Copy this interface into a task-owned witness or answer, replace the demonstration
geometry with genuinely parameterized native build123d 0.13.0 features, and run
all nominal/single/joint states in the real Harness. No file I/O or STEP import.
"""

from dataclasses import dataclass

from build123d import Solid


@dataclass
class Params:
    """Only engineering ECO scalars and a small, justified set of design scalars."""

    slot_a_delta_mm: float = 0.0
    port_b_delta_mm: float = 0.0
    wall_mm: float = 6.0


def build(params: Params = Params()) -> Solid:
    """Return one watertight solid; replace this demo with the task design."""

    # Build from named features rather than serialized point/coordinate tables.
    envelope = Solid.make_box(
        60.0 + params.slot_a_delta_mm,
        40.0 + params.port_b_delta_mm,
        params.wall_mm,
    )
    service_opening = Solid.make_cylinder(5.1, params.wall_mm)
    return envelope - service_opening
