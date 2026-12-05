"""The PhaseProduct leaf declaration (`submittedPhaseLeaf : Shor.PhaseLeaf`): how every PhaseProduct leaf phase of a run is
realised. One parser (`parse_leaf`) that every binder and pricer imports, so no two of them read the compiled document
differently.

THE DECLARATION (ForShor) AND WHAT IT PRINTS
--------------------------------------------
  .rotations m        synthesised rotations by the method m (`Shor.RotationBackend`); `.rotations .rossSelinger` is the
                      default and prints nothing, the same as omission
  .uniform            catalyticB2's rule (automatic b, worst-case carry); prints the legacy `submitted_primitive` object
                      and no leaf key, so it is the legacy primitive path, byte for byte
  .cma c k r          the CMA leaf with the error ceiling c, leaves wider than k (`maxLeafBits`) kept as rotations by the
                      method r (`rest`); `rest` needs `maxLeafBits`

The compiled key `LEAF_KEY` is printed only for `.rotations m` with m other than Ross-Selinger and for `.cma`:

  {"schema": "forshor.phase-leaf/v1", "form": "rotations", "method": "fallback"}
  {"schema": "forshor.phase-leaf/v1", "form": "cma", "max_error": "25e-5", "max_leaf_bits": 24, "rest": "mixed_fallback"}

`max_leaf_bits` and `rest` are omitted when absent or the default. Anything else is refused by name (`LeafRefused`,
a `ValueError` whose message starts with its class), never read as the default.

The working name of the declaration is held in one constant per repository (`LEAN_NAME` here and in
`scripts/ci/policy_source.py`), so a rename is mechanical.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re
from typing import Any, Dict, Optional

from .canon import sha256_hex

LEAN_NAME = "submittedPhaseLeaf"
LEAN_TYPE = "PhaseLeaf"
LEAF_KEY = "submitted_phase_leaf"
SCHEMA = "forshor.phase-leaf/v1"
#: The schema of a priced leaf block (`panel["leaf"]`, `fullRun["leaf"]`).
PRICE_SCHEMA = "forshor.phase-leaf-price/v1"
FORMS = ("rotations", "uniform", "cma")
#: The forms the compiled document prints under `LEAF_KEY` (`.uniform` prints the legacy primitive object instead).
PRINTED_FORMS = ("rotations", "cma")
DEFAULT_METHOD = "ross_selinger"
#: `Shor.RotationBackend`'s labels, as the full-run design prints them (`fallback_overlay.METHODS`).
METHODS = ("ross_selinger", "fallback", "mixed_fallback", "direct")
#: The methods a printed `rotations` leaf may name: the default prints nothing.
PRINTED_METHODS = ("fallback", "mixed_fallback", "direct")
#: The two KLMPP channels, whose T is an expectation (one measured ancilla while a rotation is in flight).
CHANNELS = ("fallback", "mixed_fallback")
PRIMITIVE_KEY = "submitted_primitive"
#: The compiled selector `.uniform` prints (the legacy `submittedPrimitive := .catalyticB2` selector, byte for byte).
UNIFORM_SELECTION = {"schema": "forshor.primitive-selection/v1", "scope": "pp", "backend": "catalytic-b2"}
MAX_ERROR_RE = re.compile(r"([0-9]+)e-([0-9]+)")
#: Every refusal class this module and the leaf pricers raise (the CMA rule's own `R:cma-*` classes,
#: `pp_cma.REFUSAL_CLASSES`, pass through `pp_leaf_overlay` unchanged).
REFUSAL_CLASSES = ("R:leaf-malformed", "R:leaf-twice", "R:leaf-ptp", "R:leaf-rest", "R:leaf-aqft", "R:leaf-route",
                   "R:leaf-full-pending", "R:leaf-max-leaf-bits", "R:leaf-design")


def canonical_ceiling(max_error: str) -> str:
    """A ceiling `<units>e-<scale>` in lowest terms (ForShor's `ErrorCeiling.canon`): while the scale is positive and the
    units a nonzero multiple of ten, drop a zero, so `250e-6` is `25e-5`. Two spellings of one ceiling are one
    declaration in every identity: the label, the archive's leaf axis and the variant key."""
    units, scale = (int(x) for x in MAX_ERROR_RE.fullmatch(max_error).groups())
    while scale > 0 and units != 0 and units % 10 == 0:
        units, scale = units // 10, scale - 1
    return f"{units}e-{scale}"


class LeafRefused(ValueError):
    """A leaf declaration or document this repository will not bind or price; `cls` is its refusal class."""

    @property
    def cls(self) -> str:
        return str(self).split(": ", 1)[0]


def refuse(cls: str, why: str):
    raise LeafRefused(f"{cls}: {why}")


def need(condition, cls: str, why: str) -> None:
    if not condition:
        refuse(cls, why)


@dataclass(frozen=True)
class Leaf:
    """One declared leaf. `method` is the rotations form's method; `max_error`, `max_leaf_bits` and `rest` are the CMA
    form's ceiling (as printed), cutoff and wide-leaf method."""

    form: str
    method: Optional[str] = None
    max_error: Optional[str] = None
    max_leaf_bits: Optional[int] = None
    rest: str = DEFAULT_METHOD

    @property
    def printed(self) -> bool:
        """Whether the compiled document carries this leaf under `LEAF_KEY` (every form but `uniform`)."""
        return self.form in PRINTED_FORMS

    @property
    def allowance(self) -> Fraction:
        """The CMA ceiling as an exact fraction in (0, 1)."""
        need(self.form == "cma", "R:leaf-malformed", f"a {self.form} leaf has no error ceiling")
        units, scale = MAX_ERROR_RE.fullmatch(self.max_error).groups()
        return Fraction(int(units), 10 ** int(scale))

    def selection(self) -> Optional[Dict[str, Any]]:
        """The compiled object this leaf prints under `LEAF_KEY` (None for `uniform`, which prints the legacy selector)."""
        if self.form == "rotations":
            return {"schema": SCHEMA, "form": "rotations", "method": self.method}
        if self.form == "cma":
            out: Dict[str, Any] = {"schema": SCHEMA, "form": "cma", "max_error": self.max_error}
            if self.max_leaf_bits is not None:
                out["max_leaf_bits"] = self.max_leaf_bits
            if self.rest != DEFAULT_METHOD:
                out["rest"] = self.rest
            return out
        return None

    def canonical(self) -> "Leaf":
        """This declaration with its ceiling in lowest terms (`canonical_ceiling`): what the archive records."""
        if self.form != "cma":
            return self
        return Leaf("cma", max_error=canonical_ceiling(self.max_error), max_leaf_bits=self.max_leaf_bits, rest=self.rest)

    def label(self) -> Optional[Dict[str, Any]]:
        """The declaration as the results contract names it on a stored row (`leafLabelSchema`): the form and method, or
        for a cma leaf maxError (in lowest terms, `canonical_ceiling`), maxLeafBits and rest when declared. None for
        `uniform`, which publishes the primitive blocks."""
        if self.form == "rotations":
            return {"form": "rotations", "method": self.method}
        if self.form == "cma":
            return {"form": "cma", "maxError": canonical_ceiling(self.max_error),
                    **({"maxLeafBits": self.max_leaf_bits} if self.max_leaf_bits is not None else {}),
                    **({"rest": self.rest} if self.rest != DEFAULT_METHOD else {})}
        return None

    def declared(self) -> Dict[str, Any]:
        """The declared parameters in canonical form (the ceiling in lowest terms), the part of the variant key that is
        not the form: two spellings of one ceiling (`25e-5`, `250e-6`) are one result."""
        if self.form == "rotations":
            return {"method": self.method}
        if self.form == "cma":
            a = self.allowance
            return {"maxError": f"{a.numerator}/{a.denominator}", "maxLeafBits": self.max_leaf_bits, "rest": self.rest}
        return {}

    def params_sha256(self) -> str:
        return sha256_hex({"form": self.form, **self.declared()})

    def declared_kind(self) -> str:
        """The declaration's own kind of T, the floor on both boards: a rotations leaf is expected (`direct` too, priced
        from the pinned table's mean with its margin); a cma leaf is expected exactly when it keeps its wider leaves as
        rotations by a method (`max_leaf_bits` with a `rest`)."""
        if self.form == "rotations":
            return "expected"
        if self.form == "cma":
            return "expected" if self.max_leaf_bits is not None and self.rest != DEFAULT_METHOD else "deterministic"
        return "deterministic"


def _int(value) -> bool:
    return type(value) is int


def leaf_of_selection(value: Any) -> Leaf:
    """The `Leaf` a compiled `LEAF_KEY` object declares. Refuses by name everything that is not exactly one of the two
    printed shapes: the schema, the form, the exact key set, the method labels, the ceiling's compiled form, a positive
    integer cutoff, and `rest` only beside `max_leaf_bits` (`R:leaf-rest`)."""
    need(isinstance(value, dict), "R:leaf-malformed", f"the compiled {LEAF_KEY} is {type(value).__name__}, not an object")
    need(value.get("schema") == SCHEMA, "R:leaf-malformed",
         f"the compiled {LEAF_KEY} names the schema {value.get('schema')!r}, not {SCHEMA!r}")
    form = value.get("form")
    need(form in PRINTED_FORMS, "R:leaf-malformed",
         f"the compiled {LEAF_KEY} names the form {form!r}; only {list(PRINTED_FORMS)} are printed under it "
         "(`.uniform` prints the legacy primitive selector, and `.rotations .rossSelinger` prints nothing)")
    if form == "rotations":
        need(set(value) == {"schema", "form", "method"}, "R:leaf-malformed",
             f"a rotations leaf carries exactly schema, form and method, not {sorted(value)}")
        need(value["method"] in PRINTED_METHODS, "R:leaf-malformed",
             f"a rotations leaf names the method {value['method']!r}; the printed methods are {list(PRINTED_METHODS)} "
             "(the default Ross-Selinger leaf prints nothing)")
        return Leaf("rotations", method=value["method"])
    extra = sorted(set(value) - {"schema", "form", "max_error", "max_leaf_bits", "rest"})
    need(not extra, "R:leaf-malformed", f"a cma leaf carries unexpected keys {extra}")
    max_error = value.get("max_error")
    need(isinstance(max_error, str) and MAX_ERROR_RE.fullmatch(max_error) is not None, "R:leaf-malformed",
         f"a cma leaf's max_error {max_error!r} is not the compiled form '<units>e-<scale>'")
    units, scale = (int(x) for x in MAX_ERROR_RE.fullmatch(max_error).groups())
    need(0 < units < 10 ** scale, "R:leaf-malformed", f"a cma leaf's max_error {max_error!r} is not an error in (0, 1)")
    bits = value.get("max_leaf_bits")
    if "max_leaf_bits" in value:
        need(_int(bits), "R:leaf-malformed", f"a cma leaf's max_leaf_bits {bits!r} is not an integer leaf width")
        need(bits >= 1, "R:leaf-max-leaf-bits",
             f"a cma leaf's max_leaf_bits {bits!r} must be at least 1 (Lean's leafMaxLeafBits)")
    rest = value.get("rest", DEFAULT_METHOD)
    if "rest" in value:
        need("max_leaf_bits" in value, "R:leaf-rest",
             "a cma leaf names `rest` without `max_leaf_bits`: `rest` is the method of the leaves wider than "
             "max_leaf_bits, so it needs the cutoff")
        need(rest in PRINTED_METHODS, "R:leaf-malformed",
             f"a cma leaf's rest {rest!r} is not a printed method {list(PRINTED_METHODS)} (the default is omitted)")
    return Leaf("cma", max_error=max_error, max_leaf_bits=bits, rest=rest)


def parse_leaf(document: Any) -> Optional[Leaf]:
    """The leaf a compiled document declares, or None (no leaf: the default `.rotations .rossSelinger`).

    `.uniform` is the legacy `submitted_primitive` catalyticB2 selector with no `LEAF_KEY`: a document carrying exactly
    that selector is the uniform leaf. A document with both keys is refused (`R:leaf-twice`), a leaf on a
    PhaseTripleProduct document by name (`R:leaf-ptp`), and a malformed leaf by `leaf_of_selection`'s classes. A
    document that is not an object declares no leaf (the export gates refuse it)."""
    if not isinstance(document, dict):
        return None
    if LEAF_KEY in document:
        need(PRIMITIVE_KEY not in document, "R:leaf-twice",
             f"the document carries both {PRIMITIVE_KEY} and {LEAF_KEY}: `submittedPrimitive := .catalyticB2` is the "
             "uniform leaf, and a run has one leaf; declare one of them")
        need(not str(document.get("schema", "")).startswith("forshor.ptp-"), "R:leaf-ptp",
             "a PhaseProduct leaf on a PhaseTripleProduct document: the leaf is not offered on that board")
        return leaf_of_selection(document[LEAF_KEY])
    if document.get(PRIMITIVE_KEY) == UNIFORM_SELECTION:
        return Leaf("uniform")
    return None


def printed_leaf(document: Any) -> Optional[Leaf]:
    """`parse_leaf`, for the forms the document prints under `LEAF_KEY`: None for no leaf and for `uniform` (which the
    legacy primitive route binds and prices, byte for byte)."""
    leaf = parse_leaf(document)
    return leaf if leaf is not None and leaf.printed else None


def without_leaf(document: Any) -> Any:
    """The compiled document without `LEAF_KEY`: what the readout, comparator and record gates rule on once the leaf is
    bound. A document without it is returned as the very object, so every other route is unchanged."""
    if not isinstance(document, dict) or LEAF_KEY not in document:
        return document
    return {k: v for k, v in document.items() if k != LEAF_KEY}


def variant_key(login: str, policy_digest: str, leaf: Optional[Leaf]) -> Dict[str, Any]:
    """A result's publication identity: the participant (case-folded), the policy digest and the leaf's form with the
    digest of its declared parameters. The plain result (no leaf) has form None. The same tables with a leaf are a
    variant of the plain row; the same tables with the same leaf twice are a repeat."""
    return {"participant": login.lower(), "policyDigest": policy_digest,
            "leafForm": None if leaf is None else leaf.form,
            "leafParamsSha256": None if leaf is None else leaf.params_sha256()}
