CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

CREATE TABLE IF NOT EXISTS philco.embedding (
    passage_id bigint PRIMARY KEY REFERENCES philco.passage ON DELETE CASCADE,
    model_revision text NOT NULL,
    embedding public.vector(384) NOT NULL
);

ALTER TABLE philco.embedding ENABLE ROW LEVEL SECURITY;
DO $policy$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_policies WHERE schemaname='philco' AND tablename='embedding'
                    AND policyname='embedding_read') THEN
        CREATE POLICY embedding_read ON philco.embedding FOR SELECT USING (
            EXISTS (SELECT FROM philco.passage p WHERE p.id=embedding.passage_id)
        );
    END IF;
END
$policy$;
GRANT SELECT ON philco.embedding TO philco_manager,philco_hr,philco_intern;
