-- Automatic sending (pipeline.autosend): which saved filter put a row into the outbox. NULL = the owner sent it by hand.
-- Do not put BEGIN/COMMIT in migration files: the runner wraps each file in one transaction.

ALTER TABLE zytheq_outbox ADD COLUMN preset_id INTEGER;
CREATE INDEX idx_zytheq_outbox_preset ON zytheq_outbox(preset_id, created_at) WHERE preset_id IS NOT NULL;
