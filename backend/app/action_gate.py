"""Legacy financial actions have no source-bound authorization adapter yet."""
from fastapi import HTTPException

def reject_legacy_action():
    raise HTTPException(409, 'ACTION_NOT_AUTHORIZED: legacy automatic anchoring, payout and retirement are disabled. Evidence review does not authorize settlement.')
