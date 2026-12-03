-- Server-only hardening (not part of the client copy: a resync on the client may rewrite its tables).
-- change_log and revision are history: no UPDATE/DELETE of rows once written (batch_sha256 may be set once).
CREATE TRIGGER change_log_no_update BEFORE UPDATE ON change_log BEGIN SELECT RAISE(ABORT, 'change_log is append-only'); END;
CREATE TRIGGER change_log_no_delete BEFORE DELETE ON change_log BEGIN SELECT RAISE(ABORT, 'change_log is append-only'); END;
CREATE TRIGGER revision_no_delete BEFORE DELETE ON revision BEGIN SELECT RAISE(ABORT, 'revision is append-only'); END;
CREATE TRIGGER revision_no_rewrite BEFORE UPDATE ON revision
  WHEN OLD.rev_id IS NOT NEW.rev_id OR OLD.created_at IS NOT NEW.created_at OR OLD.actor IS NOT NEW.actor OR OLD.reason IS NOT NEW.reason
       OR (OLD.batch_sha256 IS NOT NULL AND OLD.batch_sha256 IS NOT NEW.batch_sha256)
  BEGIN SELECT RAISE(ABORT, 'revision is append-only'); END;
