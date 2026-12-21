"""Every TMS path and field name in one place.

The TMS sandbox docs were not reachable while the first version was built,
so these follow what Karan described on the kick-off call. If the sandbox
uses other names, this is the only file that changes.
"""
import os

AUTH_HEADER = os.getenv("TMS_AUTH_HEADER", "X-API-Key")
PAGE_SIZE = 50
RATE_LIMIT_PER_MIN = int(os.getenv("TMS_RATE_LIMIT_PER_MIN", "30"))

PATHS = {
    "list_ndrs": "/v1/ndrs",                                 # GET ?page=N
    "get_shipment": "/v1/shipments/{awb}",                   # GET
    "get_ndr_by_awb": "/v1/shipments/{awb}/ndr",             # GET
    "check_pincode": "/v1/pincodes/{pincode}",               # GET -> {"serviceable": bool}
    "reattempt": "/v1/shipments/{awb}/reattempt",            # POST {"date","slot"}
    "address": "/v1/shipments/{awb}/address",                # POST {"line1","landmark","pincode"}
    "prepaid": "/v1/shipments/{awb}/convert-to-prepaid",     # POST {}
    "rto": "/v1/shipments/{awb}/rto",                        # POST {"reason"}
    "opt_out": "/v1/opt-outs",                               # POST {"awb"}
    "create_tenant": "/v1/sandbox/tenants",                  # POST (sandbox only)
}
