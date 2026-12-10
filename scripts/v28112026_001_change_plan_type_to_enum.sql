DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'plan_type_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.plan_type_enum AS ENUM ('FREE', 'MASKED', 'PREMIUM');
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_attribute
        WHERE attrelid = 'public.plans'::regclass
          AND attname = 'plan_type'
          AND NOT attisdropped
          AND atttypid = 'public.plan_type_enum'::regtype
    ) THEN
        ALTER TABLE public.plans
            ALTER COLUMN plan_type TYPE public.plan_type_enum
            USING plan_type::text::public.plan_type_enum;
    END IF;
END;
$$;
