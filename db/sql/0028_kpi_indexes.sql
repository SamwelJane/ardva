-- 0028_kpi_indexes.sql
-- Indexes for the KPI engine and the dashboards, from the performance run at volume (docs/performance.md):
-- each month's figures read records by their dates, and repeat deviations look back a year for the same
-- place and category. Every index leads with tenant_id, as row-level security filters on it first.
-- Run as ardva_owner.

CREATE INDEX deviation_reported ON quality.deviation (tenant_id, reported_at);
CREATE INDEX deviation_closed ON quality.deviation (tenant_id, closed_at) WHERE closed_at IS NOT NULL;
CREATE INDEX deviation_repeat ON quality.deviation (tenant_id, category, (lower(btrim(location))), reported_at) WHERE status <> 'cancelled';
CREATE INDEX capa_due ON quality.capa (tenant_id, due_date);
CREATE INDEX capa_effectiveness_due ON quality.capa (tenant_id, effectiveness_due);
CREATE INDEX capa_deviation ON quality.capa (tenant_id, deviation_id);
CREATE INDEX batch_released ON prod.batch (tenant_id, released_at) WHERE released_at IS NOT NULL;
CREATE INDEX batch_completed ON prod.batch (tenant_id, completed_at) WHERE completed_at IS NOT NULL;
CREATE INDEX work_order_failed ON eng.work_order (tenant_id, asset_id, failed_at) WHERE kind = 'breakdown';
CREATE INDEX work_order_requested ON eng.work_order (tenant_id, requested_at);
CREATE INDEX work_order_completed ON eng.work_order (tenant_id, completed_at) WHERE completed_at IS NOT NULL;
CREATE INDEX calibration_asset ON eng.calibration (tenant_id, asset_id, performed_on);
CREATE INDEX monitoring_result_time ON eng.monitoring_result (tenant_id, sampled_at);
CREATE INDEX change_request_proposed ON quality.change_request (tenant_id, proposed_at);
