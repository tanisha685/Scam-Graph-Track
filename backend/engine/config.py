"""Tunable scoring and traversal parameters for the ScamScope pivot engine."""

from __future__ import annotations

# 1. Relationship type priors
TYPE_PRIORS: dict[str, float] = {
    "collects_payment_to": 0.90,
    "displays_phone": 0.85,
    "uses_kit": 0.85,
    "uses_tracking_id": 0.80,
    "uses_cert": 0.75,
    "registered_with_email": 0.70,
    "resolves_to": 0.30,
    "similar_name": 0.10,
    "hosted_on_same_asn": 0.05,
    "same_registrar": 0.05,
}

# 2. Fanout decay rates (lambda): large for infrastructure, small for attribution
FANOUT_LAMBDAS: dict[str, float] = {
    "ip": 0.040,
    "cert_fingerprint": 0.030,
    "email": 0.018,
    "tracking_id": 0.008,
    "kit_id": 0.008,
    "phone": 0.006,
    "upi": 0.005,
}

# Map indicator type -> primary relationship type when computing fingerprint strength
INDICATOR_PRIMARY_REL: dict[str, str] = {
    "upi": "collects_payment_to",
    "phone": "displays_phone",
    "kit_id": "uses_kit",
    "tracking_id": "uses_tracking_id",
    "cert_fingerprint": "uses_cert",
    "email": "registered_with_email",
    "ip": "resolves_to",
}

# 3. Bridge test parameters
BRIDGE_MIN_FANOUT: int = 10
BRIDGE_STRONG_PRIOR_THRESHOLD: float = 0.70
BRIDGE_SUBSTANTIAL_COMPONENT_SIZE: int = 3
BRIDGE_PENALTY_MULTIPLIER: float = 0.40
ISOLATED_DOMAIN_PENALTY_MULTIPLIER: float = 0.20

# 4. Corroboration parameters
SINGLE_HIGH_FANOUT_THRESHOLD: int = 12
SINGLE_HIGH_FANOUT_CAP: float = 0.30

# 5. Traversal & filtering parameters
MIN_EDGE_STRENGTH: float = 0.15
DEFAULT_DEPTH: int = 4
DEFAULT_MIN_CONF: float = 0.35

# 6. Campaign recovery parameters
CAMPAIGN_ATTR_MIN_STRENGTH: float = 0.50
CAMPAIGN_MIN_DOMAIN_CLUSTER_SIZE: int = 3
CAMPAIGN_ATTACH_MIN_STRENGTH: float = 0.15
