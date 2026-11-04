"""Bind a modeled risk event to a supplied geographic planning site."""
import math
from shapely.geometry import Point, shape
from shapely.errors import GEOSException
from backend.app.intervention_planner import SpatialSiteInput, plan_spatial_interventions
from backend.app.verification_contract import digest


def plan_from_risk(event_id: str, spatial: SpatialSiteInput):
    from backend.app.routes.analyze import HISTORICAL_EVENTS
    event = HISTORICAL_EVENTS.get(event_id)
    if event is None:
        raise ValueError('UNKNOWN_RISK_EVENT: run the risk analysis again; arbitrary client snapshots are not accepted')
    snapshot = event.model_dump(mode='json')
    if spatial.coordinate_system != 'EPSG:4326':
        raise ValueError('Risk-event binding requires geographic EPSG:4326 planning geometry')
    try:
        boundary = shape(spatial.aoi_polygon)
    except (ValueError, TypeError, KeyError, GEOSException) as exc:
        raise ValueError('Invalid planning geometry for risk-event binding') from exc
    if not boundary.is_valid or not boundary.covers(Point(snapshot['lon'], snapshot['lat'])):
        raise ValueError('Risk event location must lie inside the planning site')
    depth = (snapshot.get('agent2') or {}).get('waterlogging_depth_cm')
    if depth is None or not math.isfinite(depth) or depth < 0:
        raise ValueError('Risk event has no usable modeled flood depth; no depth is fabricated')
    bound = spatial.model_copy(update={'waterlogging_depth_cm':depth})
    result = plan_spatial_interventions(bound).model_dump(mode='json')
    result['risk_input_mode'] = 'modeled_server_event'
    result['assumptions']['risk_event_id'] = event_id
    result['assumptions']['risk_event_digest'] = digest(snapshot)
    source = {'event_id':event_id, 'data_mode':'modeled', 'digest':digest(snapshot), 'snapshot':snapshot,
              'limitation':'Server-generated risk is a model result, not observed flood depth or calibrated probability.'}
    return result, source
