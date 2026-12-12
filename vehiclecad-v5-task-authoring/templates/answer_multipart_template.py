"""Structural example for V5_T3; not a validated engineering answer.

Replace both demonstration solids with the two independently edited, thickened
parent parts. Their declared part IDs must match private/contract.json exactly;
locked datums are non-shared and each ECO must propagate in the real Harness.
"""

from dataclasses import dataclass

from build123d import Solid


@dataclass
class Params:
    """Public ECN input shared by the coupled build, not a smuggled point table."""

    slot_a_delta_mm: float = 0.0
    port_b_delta_mm: float = 0.0
    parent_a_thickness_mm: float = 0.7
    parent_b_thickness_mm: float = 1.0


def build(params: Params = Params()) -> dict[str, Solid]:
    """Return exactly the two watertight target solids declared by the task."""

    parent_a = Solid.make_box(
        60.0 + params.slot_a_delta_mm,
        40.0,
        params.parent_a_thickness_mm,
    )
    parent_b = Solid.make_box(
        40.0 + params.port_b_delta_mm,
        24.0,
        params.parent_b_thickness_mm,
    )
    return {"PARENT_A": parent_a, "PARENT_B": parent_b}
