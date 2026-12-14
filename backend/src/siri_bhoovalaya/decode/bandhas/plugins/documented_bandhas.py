"""Documented Siri Bhoovalaya Bandha traversal plugins delegating to `siri_bhoovalaya.decoder.bandhas`.

Preserves backward-compatible class names (`ChakraBandhaPlugin`, `CakraBandhaPlugin`,
`ShreniBandhaPlugin`, `NavamankaBandhaPlugin`) backed by the single authoritative arrow-directed
implementations in `backend/src/siri_bhoovalaya/decoder/bandhas/`.
"""

from siri_bhoovalaya.decoder.bandhas.chakra_bandha import ChakraBandha
from siri_bhoovalaya.decoder.bandhas.navamanka_bandha import NavamankaBandha
from siri_bhoovalaya.decoder.bandhas.shreni_bandha import ShreniBandha

ChakraBandhaPlugin = ChakraBandha
CakraBandhaPlugin = ChakraBandha  # Backward-compatible alias
ShreniBandhaPlugin = ShreniBandha
NavamankaBandhaPlugin = NavamankaBandha

__all__ = [
    "ChakraBandhaPlugin",
    "CakraBandhaPlugin",
    "ShreniBandhaPlugin",
    "NavamankaBandhaPlugin",
]
