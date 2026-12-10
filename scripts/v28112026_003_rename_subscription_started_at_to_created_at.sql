DO $$
BEGIN
    IF to_regclass('public.subscriptions') IS NOT NULL
       AND EXISTS (
            SELECT 1
            FROM pg_attribute
            WHERE attrelid = 'public.subscriptions'::regclass
              AND attname = 'started_at'
              AND NOT attisdropped
       )
       AND NOT EXISTS (
            SELECT 1
            FROM pg_attribute
            WHERE attrelid = 'public.subscriptions'::regclass
              AND attname = 'created_at'
              AND NOT attisdropped
       )
    THEN
        ALTER TABLE public.subscriptions
            RENAME COLUMN started_at TO created_at;
    END IF;
END;
$$;
