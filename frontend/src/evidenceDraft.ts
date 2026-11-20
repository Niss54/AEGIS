export function mergeEvidenceDraft(current: Record<string, any>, incoming: Record<string, any>) {
  const asset = incoming.asset_id || current.asset_id;
  if (incoming.asset_id && current.asset_id && incoming.asset_id !== current.asset_id)
    throw new Error('Source asset differs from this draft. Start a new draft before changing assets.');
  if (asset && ((current.spatial_input && current.spatial_input.site_id !== asset) || (incoming.spatial_input && incoming.spatial_input.site_id !== asset)))
    throw new Error('Planning site does not match the source asset.');
  const next = {...current, ...incoming};
  if (incoming.water_report) { delete next.forest_job_id; delete next.forest_replay_job_id; }
  if (incoming.forest_job_id) { delete next.water_report; if (!incoming.forest_replay_job_id) delete next.forest_replay_job_id; }
  return next;
}
