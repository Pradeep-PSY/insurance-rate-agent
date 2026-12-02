from .go_digit import GoDigitAdapter
from .hdfc_ergo import HdfcErgoAdapter
from .reliance import RelianceAdapter
from .tata_aig import TataAigAdapter

ADAPTERS = {
    "go_digit": GoDigitAdapter,
    "tata_aig": TataAigAdapter,
    "reliance": RelianceAdapter,
    "hdfc_ergo": HdfcErgoAdapter,
}
