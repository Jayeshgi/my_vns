DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'alert_type_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.alert_type_enum AS ENUM ('ACCIDENT', 'ILLEGAL_PARKING');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'alert_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.alert_status_enum AS ENUM ('RESOLVED', 'PENDING', 'REJECTED');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'alert_severity_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.alert_severity_enum AS ENUM ('MINOR', 'MODERATE', 'SEVERE');
    END IF;
END;
$$;

CREATE TABLE IF NOT EXISTS public.alerts (
    alert_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    vehicle_id UUID NOT NULL,
    alert_type public.alert_type_enum NOT NULL,
    message VARCHAR,
    status public.alert_status_enum NOT NULL DEFAULT 'PENDING',
    severity public.alert_severity_enum NOT NULL,
    created_by VARCHAR(45) NOT NULL,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_alerts_vehicle_id ON public.alerts (vehicle_id);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'alerts_vehicle_id_fkey'
          AND conrelid = 'public.alerts'::regclass
    ) THEN
        ALTER TABLE public.alerts
            ADD CONSTRAINT alerts_vehicle_id_fkey
            FOREIGN KEY (vehicle_id) REFERENCES public.vehicles (vehicle_id);
    END IF;
END;
$$;
