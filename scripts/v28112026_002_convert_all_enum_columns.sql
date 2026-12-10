DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'plan_type_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.plan_type_enum AS ENUM ('FREE', 'MASKED', 'PREMIUM');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'plan_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.plan_status_enum AS ENUM ('ACTIVE', 'INACTIVE', 'DELETED');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'subscription_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.subscription_status_enum AS ENUM ('ACTIVE', 'PENDING', 'CANCELLED');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'payment_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.payment_status_enum AS ENUM ('CREATED', 'PAID', 'FAILED', 'EXPIRED', 'CANCELLED');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'payment_provider_name_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.payment_provider_name_enum AS ENUM ('MOCK', 'RAZORPAY');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'verification_status_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.verification_status_enum AS ENUM ('PENDING', 'VERIFIED', 'REJECTED');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'brand_name_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.brand_name_enum AS ENUM ('TATA', 'MARUTI', 'HYUNDAI', 'HONDA');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_type
        JOIN pg_namespace ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_type.typname = 'model_name_enum'
          AND pg_namespace.nspname = 'public'
    ) THEN
        CREATE TYPE public.model_name_enum AS ENUM ('NEXON', 'PUNCH', 'SWIFT', 'CRETA', 'CITY');
    END IF;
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
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.plans'::regclass
          AND attname = 'plan_type'
          AND NOT attisdropped
          AND atttypid = 'public.plan_type_enum'::regtype
    ) THEN
        ALTER TABLE public.plans ALTER COLUMN plan_type TYPE public.plan_type_enum
            USING plan_type::text::public.plan_type_enum;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.plans'::regclass
          AND attname = 'status'
          AND NOT attisdropped
          AND atttypid = 'public.plan_status_enum'::regtype
    ) THEN
        ALTER TABLE public.plans ALTER COLUMN status TYPE public.plan_status_enum
            USING status::text::public.plan_status_enum;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.vehicles'::regclass
          AND attname = 'brand_name'
          AND NOT attisdropped
          AND atttypid = 'public.brand_name_enum'::regtype
    ) THEN
        ALTER TABLE public.vehicles ALTER COLUMN brand_name TYPE public.brand_name_enum
            USING brand_name::text::public.brand_name_enum;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.vehicles'::regclass
          AND attname = 'model_name'
          AND NOT attisdropped
          AND atttypid = 'public.model_name_enum'::regtype
    ) THEN
        ALTER TABLE public.vehicles ALTER COLUMN model_name TYPE public.model_name_enum
            USING model_name::text::public.model_name_enum;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.vehicles'::regclass
          AND attname = 'verification_status'
          AND NOT attisdropped
          AND atttypid = 'public.verification_status_enum'::regtype
    ) THEN
        ALTER TABLE public.vehicles ALTER COLUMN verification_status DROP DEFAULT;
        ALTER TABLE public.vehicles ALTER COLUMN verification_status TYPE public.verification_status_enum
            USING verification_status::text::public.verification_status_enum;
        ALTER TABLE public.vehicles ALTER COLUMN verification_status
            SET DEFAULT 'PENDING'::public.verification_status_enum;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.subscriptions'::regclass
          AND attname = 'status'
          AND NOT attisdropped
          AND atttypid = 'public.subscription_status_enum'::regtype
    ) THEN
        ALTER TABLE public.subscriptions ALTER COLUMN status DROP DEFAULT;
        ALTER TABLE public.subscriptions ALTER COLUMN status TYPE public.subscription_status_enum
            USING status::text::public.subscription_status_enum;
        ALTER TABLE public.subscriptions ALTER COLUMN status
            SET DEFAULT 'ACTIVE'::public.subscription_status_enum;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.lookups'::regclass
          AND attname = 'result'
          AND NOT attisdropped
          AND atttypid = 'public.lookup_result_enum'::regtype
    ) THEN
        ALTER TABLE public.lookups ALTER COLUMN result TYPE public.lookup_result_enum
            USING result::text::public.lookup_result_enum;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.payments'::regclass
          AND attname = 'provider'
          AND NOT attisdropped
          AND atttypid = 'public.payment_provider_name_enum'::regtype
    ) THEN
        ALTER TABLE public.payments ALTER COLUMN provider TYPE public.payment_provider_name_enum
            USING provider::text::public.payment_provider_name_enum;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'public.payments'::regclass
          AND attname = 'status'
          AND NOT attisdropped
          AND atttypid = 'public.payment_status_enum'::regtype
    ) THEN
        ALTER TABLE public.payments ALTER COLUMN status DROP DEFAULT;
        ALTER TABLE public.payments ALTER COLUMN status TYPE public.payment_status_enum
            USING status::text::public.payment_status_enum;
        ALTER TABLE public.payments ALTER COLUMN status
            SET DEFAULT 'CREATED'::public.payment_status_enum;
    END IF;
END;
$$;
