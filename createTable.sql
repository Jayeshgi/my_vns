-- Keep this full schema current and add one forward-only script in scripts/
-- for every schema change; update both files together.

CREATE TABLE IF NOT EXISTS public.users (
    user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    phone VARCHAR(20),
    name VARCHAR(100),
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    email VARCHAR(255),
    email_verified BOOLEAN NOT NULL DEFAULT FALSE,
    password_hash VARCHAR(255),
    session_version INTEGER NOT NULL DEFAULT 0,
    address VARCHAR(255),
    city VARCHAR(100),
    pincode VARCHAR(6),
    is_profile_complete BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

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
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'plan_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.plan_status_enum AS ENUM ('ACTIVE', 'INACTIVE', 'DELETED');
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'subscription_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.subscription_status_enum AS ENUM ('ACTIVE', 'PENDING', 'CANCELLED');
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'payment_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.payment_status_enum AS ENUM ('CREATED', 'PAID', 'FAILED', 'EXPIRED', 'CANCELLED');
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'payment_provider_name_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.payment_provider_name_enum AS ENUM ('MOCK', 'RAZORPAY');
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'verification_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.verification_status_enum AS ENUM ('PENDING', 'VERIFIED', 'REJECTED');
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'lookup_result_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.lookup_result_enum AS ENUM ('FOUND', 'NOT_FOUND');
    END IF;
END;
$$;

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
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'alert_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.alert_status_enum AS ENUM ('RESOLVED', 'PENDING', 'REJECTED');
    END IF;
END;
$$;

DO $$
BEGIN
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

CREATE TABLE IF NOT EXISTS public.plans (
    plan_id VARCHAR PRIMARY KEY,
    plan_name VARCHAR(100) NOT NULL,
    plan_type public.plan_type_enum NOT NULL,
    price NUMERIC(10, 2) NOT NULL,
    status public.plan_status_enum NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.vehicles (
    vehicle_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL,
    plate_number VARCHAR(15) NOT NULL,
    brand_name VARCHAR(80) NOT NULL,
    model_name VARCHAR(80) NOT NULL,
    catalog_source VARCHAR(10) NOT NULL DEFAULT 'custom' CHECK (catalog_source IN ('legacy','catalog','custom')),
    verification_status public.verification_status_enum NOT NULL DEFAULT 'PENDING',
    share_contact BOOLEAN NOT NULL DEFAULT FALSE,
    alert_cooldown_minutes INTEGER NOT NULL DEFAULT 60,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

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

CREATE TABLE IF NOT EXISTS public.subscriptions (
    subscription_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL,
    vehicle_id UUID,
    plan_id VARCHAR NOT NULL,
    status public.subscription_status_enum NOT NULL DEFAULT 'ACTIVE',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    agreed_price NUMERIC(10,2) CHECK (agreed_price >= 0),
    expires_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.lookups (
    lookup_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    plate_number VARCHAR(15) NOT NULL,
    result public.lookup_result_enum NOT NULL,
    ip VARCHAR(45),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    subscription_id UUID NOT NULL,
    provider public.payment_provider_name_enum NOT NULL,
    provider_link_id VARCHAR NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'INR',
    amount NUMERIC(10, 2) NOT NULL,
    status public.payment_status_enum NOT NULL DEFAULT 'CREATED',
    payment_url TEXT NOT NULL,
    expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_users_phone ON public.users (phone);
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON public.users (email);
CREATE INDEX IF NOT EXISTS ix_vehicles_owner_id ON public.vehicles (owner_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_vehicles_plate_number ON public.vehicles (plate_number);
CREATE INDEX IF NOT EXISTS ix_alerts_vehicle_id ON public.alerts (vehicle_id);
CREATE INDEX IF NOT EXISTS ix_subscriptions_user_id ON public.subscriptions (user_id);
CREATE INDEX IF NOT EXISTS ix_subscriptions_vehicle_id ON public.subscriptions (vehicle_id);
CREATE INDEX IF NOT EXISTS ix_subscriptions_plan_id ON public.subscriptions (plan_id);
CREATE INDEX IF NOT EXISTS ix_lookups_plate_number ON public.lookups (plate_number);
CREATE INDEX IF NOT EXISTS ix_payments_subscription_id ON public.payments (subscription_id);
CREATE INDEX IF NOT EXISTS ix_payments_provider_link_id ON public.payments (provider_link_id);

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

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'plans_plan_name_key'
          AND conrelid = 'public.plans'::regclass
    ) THEN
        ALTER TABLE public.plans
            ADD CONSTRAINT plans_plan_name_key UNIQUE (plan_name);
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'vehicles_owner_id_fkey'
          AND conrelid = 'public.vehicles'::regclass
    ) THEN
        ALTER TABLE public.vehicles
            ADD CONSTRAINT vehicles_owner_id_fkey
            FOREIGN KEY (owner_id) REFERENCES public.users (user_id);
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'subscriptions_user_id_fkey'
          AND conrelid = 'public.subscriptions'::regclass
    ) THEN
        ALTER TABLE public.subscriptions
            ADD CONSTRAINT subscriptions_user_id_fkey
            FOREIGN KEY (user_id) REFERENCES public.users (user_id);
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_subscriptions_vehicle_id_vehicles'
          AND conrelid = 'public.subscriptions'::regclass
    ) THEN
        ALTER TABLE public.subscriptions
            ADD CONSTRAINT fk_subscriptions_vehicle_id_vehicles
            FOREIGN KEY (vehicle_id) REFERENCES public.vehicles (vehicle_id)
            ON DELETE SET NULL;
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_subscriptions_plan_id_plans'
          AND conrelid = 'public.subscriptions'::regclass
    ) THEN
        ALTER TABLE public.subscriptions
            ADD CONSTRAINT fk_subscriptions_plan_id_plans
            FOREIGN KEY (plan_id) REFERENCES public.plans (plan_id);
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'payments_subscription_id_fkey'
          AND conrelid = 'public.payments'::regclass
    ) THEN
        ALTER TABLE public.payments
            ADD CONSTRAINT payments_subscription_id_fkey
            FOREIGN KEY (subscription_id) REFERENCES public.subscriptions (subscription_id);
    END IF;
END;
$$;
