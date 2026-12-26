"""Every TMS path and field name in one place.

Taken from the sandbox's own docs page (GET / on the sandbox host), read on
26 Dec. The first version followed the kick-off call and used guessed paths;
this file is the only one that changed when the real contract was read.

    Auth: Authorization: Bearer <key>. Get a key: POST /v1/sandbox/tenants {"name"}.
    Limits: 30 requests per minute per key (429 + Retry-After). Flaky; retry 5xx.
    GET  /v1/ndr?status=open|closed&page=1&per_page=50   paginated, next_page null at the end; ?awb= for one
    GET  /v1/shipments/{awb}                              shipment, status and timeline
    POST /v1/shipments/{awb}/reattempt     {"date":"YYYY-MM-DD","slot":"morning|afternoon|evening","note"}
    POST /v1/shipments/{awb}/address       {"line1","landmark","city","pincode"}
    POST /v1/shipments/{awb}/payment-mode  {"mode":"prepaid"}
    POST /v1/shipments/{awb}/rto           {"reason"}
    POST /v1/shipments/{awb}/opt-out       {}
    GET  /v1/pincodes/{pincode}            serviceability
    POST /v1/webhooks {"url"}              ndr.created events (they drop, so we poll)
    POST /v1/sandbox/ndr {"reason_code","language","customer_name"}   fresh NDR for testing
    Writes accept an Idempotency-Key header.
    Re-attempt dates: today to 3 days ahead (IST), not Sunday.
"""
import os

AUTH_HEADER = os.getenv("TMS_AUTH_HEADER", "Authorization")
AUTH_SCHEME = os.getenv("TMS_AUTH_SCHEME", "Bearer")      # empty -> the bare key in AUTH_HEADER
PAGE_SIZE = 50
RATE_LIMIT_PER_MIN = int(os.getenv("TMS_RATE_LIMIT_PER_MIN", "30"))


def auth_value(key: str) -> str:
    return f"{AUTH_SCHEME} {key}".strip() if AUTH_SCHEME else key


def key_from_header(value: str | None) -> str | None:
    """The inverse of auth_value, for the mock TMS."""
    if not value:
        return None
    if AUTH_SCHEME and value.startswith(AUTH_SCHEME + " "):
        return value[len(AUTH_SCHEME) + 1:].strip()
    return None if AUTH_SCHEME else value


PATHS = {
    "list_ndrs": "/v1/ndr",                                  # GET ?status=open&page=N&per_page=50 | ?awb=
    "get_shipment": "/v1/shipments/{awb}",                   # GET
    "check_pincode": "/v1/pincodes/{pincode}",               # GET -> {"pincode","valid","serviceable"}
    "reattempt": "/v1/shipments/{awb}/reattempt",            # POST {"date","slot","note"}
    "address": "/v1/shipments/{awb}/address",                # POST {"line1","landmark","city","pincode"}
    "prepaid": "/v1/shipments/{awb}/payment-mode",           # POST {"mode":"prepaid"}
    "rto": "/v1/shipments/{awb}/rto",                        # POST {"reason"}
    "opt_out": "/v1/shipments/{awb}/opt-out",                # POST {}
    "create_tenant": "/v1/sandbox/tenants",                  # POST {"name"} (sandbox only)
    "create_ndr": "/v1/sandbox/ndr",                         # POST {"reason_code","language","customer_name"}
}
