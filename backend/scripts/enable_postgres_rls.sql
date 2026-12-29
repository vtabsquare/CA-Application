-- VTAB CA360 AI — Optional PostgreSQL Row-Level Security (RLS) Policy Script
-- Run once on PostgreSQL as database owner after `alembic upgrade head`.
-- Application sets `SET LOCAL app.tenant_id = '<tenant-uuid>'` per request transaction.
-- Safe and idempotent: existing policies are dropped and recreated cleanly.

DO $$
DECLARE
    tbl RECORD;
BEGIN
    FOR tbl IN
        SELECT table_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND column_name = 'tenant_id'
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl.table_name);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON public.%I;', tbl.table_name);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON public.%I '
            'USING (tenant_id::text = current_setting(''app.tenant_id'', true)) '
            'WITH CHECK (tenant_id::text = current_setting(''app.tenant_id'', true));',
            tbl.table_name
        );
    END LOOP;
END $$;
