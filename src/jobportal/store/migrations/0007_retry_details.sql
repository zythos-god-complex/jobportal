-- Descriptions that could not be read are tried again: the Phenom reader now finds a job's page by Phenom's own number,
-- which is what the sites that never gave a description wanted. The count starts over for every open job.
-- Do not put BEGIN/COMMIT in migration files: the runner wraps each file in one transaction.

UPDATE jobs SET detail_failures = 0 WHERE detail_failures > 0;
