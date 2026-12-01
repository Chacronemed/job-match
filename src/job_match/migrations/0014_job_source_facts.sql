-- What the source states in its own structured fields, mapped by the adapter to neutral
-- columns: the experience line as worded ("8 An(s)", "Débutant accepté"), the occupation
-- classification code (France Travail: ROME) and the minimum yearly gross salary in euros.
-- NULL = the source has no such field or left it empty. Rows stored before this migration
-- are filled by `job-match reprocess` from their raw payload.
ALTER TABLE jobs ADD COLUMN declared_experience TEXT;
ALTER TABLE jobs ADD COLUMN occupation_code TEXT;
ALTER TABLE jobs ADD COLUMN salary_min REAL;
